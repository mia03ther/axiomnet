"""Static anti-cheat checks, commit-reveal helpers and proof fingerprints.

Everything in this module is pure Python (no Lean needed), so every validator runs it
*before* the more expensive Lean kernel check:

* ``sanitize_lean_submission`` rejects escape hatches (``sorry``, custom axioms,
  ``#exit``, ``set_option``, macros/notation/instances, native evaluation, extra
  declarations hidden in the proof body, unterminated comments, ...).
* ``split_proof`` / ``canonical_proof_body`` define exactly which text is committed to
  and later compiled ("what you commit is what we compile").
* ``proof_fingerprint`` / ``structural_similarity`` detect duplicates that differ only by
  comments, whitespace, local variable names or no-op tactics such as ``skip``.

Everything here runs on miner-controlled input before any kernel check, so it is linear
time and never raises on hostile text (oversized, non-ASCII or unencodable strings).
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

# Hard caps on miner-controlled fields. Longer reveals are rejected before they are parsed.
MAX_PROOF_CHARS = 20_000
MAX_SALT_CHARS = 256
_COMMITMENT_RE = re.compile(r"[0-9a-fA-F]{64}")

# Keywords, tactics and global names that are kept verbatim during alpha-normalisation.
# Everything else that looks like a local name (binders, hypotheses, `intro h`, `have h0`)
# is renamed to v0, v1, ... in order of first appearance.
LEAN_RESERVED_TOKENS: Set[str] = {
    # declaration / term keywords
    "theorem", "lemma", "def", "example", "by", "let", "have", "show", "from", "fun", "λ",
    "match", "with", "if", "then", "else", "where", "in", "do", "return", "at", "only",
    "using", "case", "next", "calc", "this", "Type", "Sort", "Prop",
    # core types and logic
    "Nat", "Int", "Bool", "True", "False", "And", "Or", "Not", "Iff", "Eq", "Ne",
    "true", "false", "min", "max", "id", "not", "and", "or", "xor", "abs", "gcd", "lcm",
    # tactics
    "intro", "intros", "rintro", "omega", "simp", "simp_all", "simp_arith", "dsimp",
    "ring", "linarith", "nlinarith", "positivity", "norm_num", "decide", "rfl", "exact",
    "apply", "refine", "refine'", "rw", "rewrite", "rwa", "erw", "cases", "rcases",
    "obtain", "induction", "constructor", "left", "right", "exists", "use", "split",
    "aesop", "contradiction", "exfalso", "assumption", "trivial", "skip", "done", "try",
    "first", "repeat", "repeat'", "all_goals", "any_goals", "focus", "clear", "rename_i",
    "subst", "unfold", "change", "specialize", "generalize", "funext", "ext", "congr",
    "gcongr", "exact?", "apply?", "simp?", "show_term", "by_cases", "by_contra",
    "absurd", "nofun", "nomatch", "injection", "symm", "trans", "calc", "conv",
    "sorry", "admit", "stop",
}

# Static escape-hatch filter. Each entry: (regex, failure kind, human readable reason).
# The kernel check would catch several of these too; rejecting them statically gives
# clearer audit messages and protects the simulated (no-Lean) mode as well.
FORBIDDEN_PATTERNS: Tuple[Tuple[str, str, str], ...] = (
    (r"\bsorry\b|\bsorryAx\b", "placeholder", "Contains forbidden placeholder `sorry`"),
    (r"\badmit\b", "placeholder", "Contains forbidden placeholder `admit`"),
    (r"\bstop\b", "placeholder", "`stop` discards the remaining goals with `sorry`"),
    (r"\baxiom\b", "axiom", "Custom `axiom` declarations are forbidden"),
    (r"\bopaque\b", "axiom", "Custom `opaque` definitions are forbidden"),
    (r"\bunsafe\b", "unsafe", "Unsafe blocks are forbidden"),
    (r"\bpartial\b", "unsafe", "Partial definitions are forbidden"),
    (r"\bimplemented_by\b|\bextern\b|@\[\s*csimp", "unsafe", "Unsafe FFI/compiler attributes are forbidden"),
    (
        # `native` alone covers `decide +native` and `decide (config := { native := true })`.
        r"\bnative_decide\b|\bnative\b|\bofReduceBool\b|\bofReduceNat\b|\btrustCompiler\b|\breduceBool\b",
        "native",
        "Native evaluation trusts the compiler instead of the kernel and is forbidden",
    ),
    (
        # Runtime side effects could print text that imitates the axiom audit.
        r"\bdbg(?:Trace\w*|Sleep|StackTrace)\b|\bpanic!|\bunsafe\w+",
        "unsafe",
        "Runtime side effects (`dbgTrace`, `panic!`, `unsafe*` functions) are forbidden",
    ),
    (r"#[A-Za-z_]", "command", "Commands such as `#exit`, `#print` or `#eval` are forbidden in submissions"),
    (r"\bset_option\b", "command", "`set_option` is forbidden (e.g. `debug.skipKernelTC`)"),
    (
        r"\b(?:run_tac|run_cmd|run_elab|run_meta|by_elab|dbg_trace)\b",
        "metaprogramming",
        "Metaprogramming escape hatches are forbidden",
    ),
    (
        r"\b(?:macro|macro_rules|syntax|elab|elab_rules|notation|infix|infixl|infixr|prefix|postfix|declare_syntax_cat)\b",
        "metaprogramming",
        "Custom syntax / notation / macros are forbidden (they can change what a statement means)",
    ),
    (
        r"\b(?:instance|attribute|initialize|builtin_initialize)\b",
        "metaprogramming",
        "Instances and attributes are forbidden (they can change what a statement means)",
    ),
    (r"\bimport\b", "command", "Imports are fixed by the validator"),
)

# Keywords that start a new declaration or command. None of them can appear in a tactic
# proof, but Lean commands do not have to start in column 0: an indented
# `namespace X` / `theorem t ...` after the proof would otherwise become a second command
# (for example to make the appended `#print axioms` resolve to a different constant).
# Matched as whole tokens, so dotted names such as `Foo.def` are not affected.
COMMAND_TOKENS: FrozenSet[str] = frozenset({
    "lemma", "def", "abbrev", "example", "structure", "class", "inductive", "coinductive",
    "namespace", "section", "variable", "universe", "noncomputable", "private", "protected",
    "mutual", "export", "deriving", "alias", "omit", "include", "seal", "unseal",
    "binder_predicate",
})

_NUMBER = r"\d+(?:\.\d+)?"
_IDENT = r"[^\W\d][\w'!?₀-₉]*(?:\.[^\W\d][\w'!?₀-₉]*)*"
_OPERATORS = (
    r"<;>|<->|<\|>|:=|<=|>=|->|=>|/\\|\\/|<\||\|>|==|!=|&&|\|\||\+\+|::|\?_"
)
_TOKEN_RE = re.compile(rf"{_OPERATORS}|{_IDENT}|{_NUMBER}|\S")
_IDENT_RE = re.compile(rf"^{_IDENT}$")
_BY_RE = re.compile(r":=\s*by\b")
_NOOP_LINE = re.compile(
    r"^(?:(?:try|all_goals|any_goals|repeat|focus)\s+)*(?:skip|done)\s*;?$"
)


@dataclass(frozen=True)
class SanitizationResult:
    """Result of static anti-cheat inspection before compiler execution."""

    passed: bool
    violations: List[str]
    kinds: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class ProofParts:
    """A submission split into the theorem header and the tactic body after ``:= by``."""

    header: str  # comment-stripped text before `:= by`
    body: str  # canonical, comment-stripped tactic body (indentation preserved)
    theorem_name: str
    ok: bool
    problems: List[str] = field(default_factory=list)


_COMMENT_START_RE = re.compile(r"--|/-")
_BLOCK_DELIM_RE = re.compile(r"/-|-/")


def _strip_comments(code: str) -> Tuple[str, bool]:
    """
    Remove Lean 4 line (``--``) and nested block / doc (``/- ... -/``) comments.

    Returns ``(text, unterminated)``. Block comments nest in Lean, so they are matched by
    depth, scanning delimiters the way Lean's lexer does. An unterminated block comment
    is a file Lean rejects; the rest of the text is kept verbatim (so nothing is hidden
    from the sanitizer) and scanning stops there, which keeps this linear in the input
    size even for thousands of unclosed ``/-``.
    """
    out: List[str] = []
    i, n = 0, len(code)
    while i < n:
        start = _COMMENT_START_RE.search(code, i)
        if start is None:
            out.append(code[i:])
            break
        out.append(code[i:start.start()])
        if start.group() == "--":
            newline = code.find("\n", start.end())
            out.append(" ")
            i = n if newline < 0 else newline
            continue
        depth, end = 1, -1
        for delim in _BLOCK_DELIM_RE.finditer(code, start.end()):
            depth += 1 if delim.group() == "/-" else -1
            if depth == 0:
                end = delim.end()
                break
        if end < 0:
            out.append(code[start.start():])
            return "".join(out), True
        out.append(" ")
        i = end
    return "".join(out), False


def strip_lean_comments(code: str) -> str:
    """Comment-free text of ``code`` (see ``_strip_comments``)."""
    return _strip_comments(code)[0]


def has_unterminated_comment(code: str) -> bool:
    return _strip_comments(code)[1]


def utf8_encodable(text: object) -> bool:
    """True for a ``str`` that can be written as UTF-8 (no lone surrogates)."""
    if not isinstance(text, str):
        return False
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def sanitize_lean_submission(code: str) -> SanitizationResult:
    """Reject ``sorry``, custom axioms, unsafe code, commands and syntax/instance hacks."""
    if not utf8_encodable(code):
        return SanitizationResult(False, ["Submission is not valid UTF-8 text"], ["encoding"])
    if len(code) > MAX_PROOF_CHARS:
        return SanitizationResult(False, [f"Submission is longer than {MAX_PROOF_CHARS} characters"], ["size"])
    cleaned, unterminated = _strip_comments(code)
    if not cleaned.strip():
        return SanitizationResult(False, ["Submission is empty after stripping comments"], ["empty"])

    violations: List[str] = []
    kinds: List[str] = []
    if unterminated:
        violations.append("Unterminated block comment `/-` (Lean rejects the file; it could swallow the audit)")
        kinds.append("comment")
    for pattern, kind, reason in FORBIDDEN_PATTERNS:
        if re.search(pattern, cleaned):
            violations.append(reason)
            kinds.append(kind)

    tokens = _TOKEN_RE.findall(cleaned)
    theorems = sum(1 for tok in tokens if tok == "theorem")
    if theorems > 1:
        violations.append(f"Exactly one `theorem` per submission (found {theorems})")
        kinds.append("command")
    injected = sorted({tok for tok in tokens if tok in COMMAND_TOKENS})
    if injected:
        violations.append(
            "Declarations/commands are not allowed in a submission: "
            + ", ".join(f"`{tok}`" for tok in injected)
        )
        kinds.append("command")
    return SanitizationResult(passed=not violations, violations=violations, kinds=kinds)


def _canonical_text(text: str) -> str:
    """
    Normalise line endings and trailing whitespace while keeping indentation and the
    leading line break after ``by`` (so the body can be re-attached to a header verbatim).
    """
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).rstrip("\n")


def extract_theorem_name(code: str) -> str:
    match = re.search(r"\btheorem\s+([^\s(:{\[]+)", strip_lean_comments(code))
    return match.group(1) if match else "unknown_theorem"


def split_proof(code: str) -> ProofParts:
    """
    Split a submission into header and tactic body.

    Rules (enforced for every miner submission):
      * comments are removed *before* anything else, so the text that is checked is
        exactly the text that is compiled;
      * the submission is a single ``theorem ... := by <tactics>`` declaration;
      * every tactic line after the first must be indented, so no new top-level command
        (``#exit``, ``instance``, a second theorem, ...) can follow the proof.
    """
    cleaned = strip_lean_comments(code)
    problems: List[str] = []
    match = _BY_RE.search(cleaned)
    if not match:
        return ProofParts("", "", extract_theorem_name(code), False, ["Missing `:= by` tactic proof block"])

    header = cleaned[: match.start()]
    body = _canonical_text(cleaned[match.end():])
    theorem_name = extract_theorem_name(header)

    head_stripped = header.strip()
    if not head_stripped.startswith("theorem "):
        problems.append("Submission must be exactly one `theorem` declaration (no preamble commands)")
    if len(re.findall(r"\btheorem\b", header)) != 1:
        problems.append("Submission must declare exactly one theorem")
    if not body.strip():
        problems.append("Proof tactic block is empty")

    for line in body.split("\n")[1:]:
        if line.strip() and not line[:1].isspace():
            problems.append("Tactic lines must be indented; top-level commands after the proof are forbidden")
            break

    return ProofParts(header=header, body=body, theorem_name=theorem_name, ok=not problems, problems=problems)


def canonical_proof_body(code: str) -> str:
    """Canonical tactic body used for commitments and compilation."""
    return split_proof(code).body


def _alpha_normalize_tokens(text: str) -> List[str]:
    var_map: Dict[str, str] = {}
    normalized: List[str] = []
    for tok in _TOKEN_RE.findall(text):
        if not _IDENT_RE.match(tok) or tok in LEAN_RESERVED_TOKENS:
            normalized.append(tok)
            continue
        head, dot, tail = tok.partition(".")
        if dot and head[:1].isupper():
            normalized.append(tok)  # qualified global constant such as `Nat.mul_le_mul`
            continue
        if head not in var_map:
            var_map[head] = f"v{len(var_map)}"
        normalized.append(var_map[head] + (dot + tail if dot else ""))
    return normalized


def _body_text(code: str) -> str:
    cleaned = strip_lean_comments(code)
    match = _BY_RE.search(cleaned)
    return cleaned[match.end():] if match else cleaned


def alpha_normalize_lean(code: str) -> Tuple[List[str], str]:
    """
    Alpha-normalised token stream of the tactic body and its SHA-256 fingerprint.

    Comments, whitespace, local names and no-op lines (``skip``, ``done``, ``try skip``)
    do not change the fingerprint, so trivially disguised copies collide.
    """
    body = _body_text(code)
    kept_lines = [ln for ln in body.splitlines() if not _NOOP_LINE.match(ln.strip())]
    normalized = _alpha_normalize_tokens("\n".join(kept_lines))
    digest = hashlib.sha256(" ".join(normalized).encode("utf-8")).hexdigest()
    return normalized, digest


def proof_fingerprint(code: str) -> str:
    return alpha_normalize_lean(code)[1]


def alpha_normalize_fragment(code: str) -> Tuple[List[str], str]:
    """Alpha-normalise an arbitrary Lean fragment (statement or proof body)."""
    tokens = _alpha_normalize_tokens(strip_lean_comments(code))
    return tokens, hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()


def statement_alpha_hash(code: str) -> str:
    """Fingerprint of the theorem header before ``:= by`` (local names ignored)."""
    return hashlib.sha256(" ".join(normalized_statement(code)).encode("utf-8")).hexdigest()


def normalized_statement(code: str) -> List[str]:
    """Alpha-normalised token stream of the theorem header (statement) only."""
    cleaned = strip_lean_comments(code)
    match = _BY_RE.search(cleaned)
    header = cleaned[: match.start()] if match else cleaned
    return _alpha_normalize_tokens(header)


def statements_match(submission: str, challenge: str) -> bool:
    """True when the submission's header is the challenge header up to renaming of locals."""
    return normalized_statement(submission) == normalized_statement(challenge)


@dataclass(frozen=True)
class ProofShape:
    """Alpha-normalised tokens, fingerprint and n-grams of one proof (computed once)."""

    tokens: Tuple[str, ...]
    fingerprint: str
    ngrams: FrozenSet[Tuple[str, ...]]
    ngram_size: int = 3


def proof_shape(code: str, ngram_size: int = 3) -> ProofShape:
    tokens, digest = alpha_normalize_lean(code)
    grams = frozenset(tuple(tokens[i : i + ngram_size]) for i in range(len(tokens) - ngram_size + 1))
    return ProofShape(tuple(tokens), digest, grams, ngram_size)


def shape_similarity(a: ProofShape, b: ProofShape) -> float:
    """Similarity of two precomputed shapes (same definition as ``structural_similarity``)."""
    if not a.tokens or not b.tokens:
        return 0.0
    if a.fingerprint == b.fingerprint:
        return 1.0
    n = a.ngram_size
    if len(a.tokens) < n or len(b.tokens) < n:
        set_a, set_b = set(a.tokens), set(b.tokens)
        return len(set_a & set_b) / max(1, len(set_a | set_b))
    return len(a.ngrams & b.ngrams) / max(1, len(a.ngrams | b.ngrams))


def structural_similarity(code_a: str, code_b: str, ngram_size: int = 3) -> float:
    """
    Structural similarity in [0, 1] of two proofs using alpha-normalised token n-grams.

    Returns 1.0 when the fingerprints are identical (renamed variables, comments,
    whitespace or no-op padding only).
    """
    return shape_similarity(proof_shape(code_a, ngram_size), proof_shape(code_b, ngram_size))


def extract_tactic_metrics(code: str) -> Dict[str, int]:
    """
    Proof-Golf metrics.

    ``normalized_token_count`` counts *every* token of the tactic body, including padding,
    so verbose or padded proofs always score a lower compactness factor.
    """
    body = _body_text(code)
    tokens = _alpha_normalize_tokens(body)
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    tactic_hits = sum(1 for tok in tokens if tok in LEAN_RESERVED_TOKENS and tok[:1].islower())
    return {
        "normalized_token_count": max(1, len(tokens)),
        "tactic_step_count": max(1, tactic_hits),
        "nonempty_lines": max(1, len(lines)),
    }


def compute_commitment(proof_code: str, miner_hotkey: str, salt: str, task_id: str = "") -> str:
    """
    Phase-1 commitment: ``SHA256("axiomnet-commit-v1" | task_id | SHA256(body) | hotkey | salt)``.

    It binds the *exact* canonical tactic body that will be compiled (not just its
    fingerprint), the miner hotkey (a commitment cannot be stolen) and the task.
    """
    body_digest = hashlib.sha256(canonical_proof_body(proof_code).encode("utf-8")).hexdigest()
    payload = f"axiomnet-commit-v1|{task_id}|{body_digest}|{miner_hotkey}|{salt}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_commitment(
    commitment: Optional[str], proof_code: str, miner_hotkey: str, salt: str, task_id: str = ""
) -> bool:
    """
    Verify that the Phase-2 reveal matches the Phase-1 commitment.

    Every field except the hotkey and task id comes from the miner, so malformed values
    (non-hex or non-ASCII commitments, huge or unencodable salts/proofs) return False
    instead of raising: one hostile miner must not break scoring for the whole task.
    """
    if not isinstance(commitment, str) or not _COMMITMENT_RE.fullmatch(commitment):
        return False
    if not isinstance(salt, str) or not salt or len(salt) > MAX_SALT_CHARS or not utf8_encodable(salt):
        return False
    if not isinstance(proof_code, str) or len(proof_code) > MAX_PROOF_CHARS or not utf8_encodable(proof_code):
        return False
    expected = compute_commitment(proof_code, miner_hotkey, salt, task_id)
    return hmac.compare_digest(expected.encode("ascii"), commitment.lower().encode("ascii"))
