"""Static anti-cheat checks, commit-reveal helpers and proof fingerprints.

Everything in this module is pure Python (no Lean needed), so every validator runs it
*before* the more expensive Lean kernel check:

* ``sanitize_lean_submission`` rejects escape hatches (``sorry``, custom axioms,
  ``#exit``, ``set_option``, macros/notation/instances, native evaluation, ...).
* ``split_proof`` / ``canonical_proof_body`` define exactly which text is committed to
  and later compiled ("what you commit is what we compile").
* ``proof_fingerprint`` / ``structural_similarity`` detect duplicates that differ only by
  comments, whitespace, local variable names or no-op tactics such as ``skip``.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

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
        r"\bnative_decide\b|\bofReduceBool\b|\bofReduceNat\b|\btrustCompiler\b|\breduceBool\b",
        "native",
        "Native evaluation trusts the compiler instead of the kernel and is forbidden",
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


def strip_lean_comments(code: str) -> str:
    """
    Remove Lean 4 line (``--``) and nested block / doc (``/- ... -/``) comments.

    Block comments nest in Lean, so they are matched by depth. An unclosed block
    comment is left in place: swallowing the rest of the file would hide a trailing
    ``sorry`` from the sanitizer, while Lean itself rejects the file.
    """
    out: List[str] = []
    i, n = 0, len(code)
    while i < n:
        if code.startswith("--", i):
            while i < n and code[i] != "\n":
                i += 1
            out.append(" ")
            continue
        if code.startswith("/-", i):
            depth, j = 1, i + 2
            while j < n and depth:
                if code.startswith("/-", j):
                    depth, j = depth + 1, j + 2
                elif code.startswith("-/", j):
                    depth, j = depth - 1, j + 2
                else:
                    j += 1
            if depth == 0:
                out.append(" ")
                i = j
                continue
        out.append(code[i])
        i += 1
    return "".join(out)


def sanitize_lean_submission(code: str) -> SanitizationResult:
    """Reject ``sorry``, custom axioms, unsafe code, commands and syntax/instance hacks."""
    cleaned = strip_lean_comments(code)
    if not cleaned.strip():
        return SanitizationResult(False, ["Submission is empty after stripping comments"], ["empty"])

    violations: List[str] = []
    kinds: List[str] = []
    for pattern, kind, reason in FORBIDDEN_PATTERNS:
        if re.search(pattern, cleaned):
            violations.append(reason)
            kinds.append(kind)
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


def structural_similarity(code_a: str, code_b: str, ngram_size: int = 3) -> float:
    """
    Structural similarity in [0, 1] of two proofs using alpha-normalised token n-grams.

    Returns 1.0 when the fingerprints are identical (renamed variables, comments,
    whitespace or no-op padding only).
    """
    toks_a, hash_a = alpha_normalize_lean(code_a)
    toks_b, hash_b = alpha_normalize_lean(code_b)
    if not toks_a or not toks_b:
        return 0.0
    if hash_a == hash_b:
        return 1.0
    if len(toks_a) < ngram_size or len(toks_b) < ngram_size:
        set_a, set_b = set(toks_a), set(toks_b)
        return len(set_a & set_b) / max(1, len(set_a | set_b))
    grams_a = {tuple(toks_a[i : i + ngram_size]) for i in range(len(toks_a) - ngram_size + 1)}
    grams_b = {tuple(toks_b[i : i + ngram_size]) for i in range(len(toks_b) - ngram_size + 1)}
    return len(grams_a & grams_b) / max(1, len(grams_a | grams_b))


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
    """Verify that the Phase-2 reveal matches the Phase-1 commitment."""
    if not commitment or not salt:
        return False
    expected = compute_commitment(proof_code, miner_hotkey, salt, task_id)
    return len(commitment) == len(expected) and hmac.compare_digest(expected, commitment)
