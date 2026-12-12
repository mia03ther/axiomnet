"""Anti-cheat sanitization, Commit-Reveal helpers, and alpha-normalized AST clone detection."""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Dict, List, Set, Tuple

# Reserved Lean 4 keywords, core types, and standard tactics that must NOT be alpha-renamed
# so structural proof comparison stays faithful across variable renamings.
LEAN_RESERVED_TOKENS: Set[str] = {
    "theorem",
    "lemma",
    "def",
    "example",
    "by",
    "let",
    "have",
    "show",
    "from",
    "fun",
    "match",
    "with",
    "if",
    "then",
    "else",
    "where",
    "in",
    "do",
    "return",
    "Nat",
    "Int",
    "Bool",
    "Prop",
    "True",
    "False",
    "And",
    "Or",
    "Not",
    "intro",
    "intros",
    "rintro",
    "omega",
    "simp",
    "ring",
    "linarith",
    "nlinarith",
    "decide",
    "rfl",
    "exact",
    "apply",
    "refine",
    "rw",
    "rewrite",
    "cases",
    "rcases",
    "obtain",
    "induction",
    "constructor",
    "left",
    "right",
    "exists",
    "use",
    "split",
    "calc",
    "aesop",
    "norm_num",
    "contradiction",
    "exfalso",
    "assumption",
    "trivial",
    "skip",
    "try",
    "all_goals",
    "any_goals",
    "focus",
    "clear",
    "rename_i",
    "subst",
}

DISALLOWED_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"\bsorry\b", "Contains forbidden placeholder `sorry`"),
    (r"\badmit\b", "Contains forbidden placeholder `admit`"),
    (r"\baxiom\b", "Custom `axiom` declarations are forbidden"),
    (r"\bopaque\b", "Custom `opaque` definitions are forbidden"),
    (r"\bunsafe\b", "Unsafe blocks are forbidden"),
    (r"\bpartial\b", "Partial definitions are forbidden"),
    (r"@\[\s*(?:extern|implemented_by|csimp)", "Unsafe FFI/compiler attributes are forbidden"),
    (r"#(?:eval|print|check|reduce)\b", "Meta commands are forbidden in miner submissions"),
    (r"\bimport\s+(?:Lean|Init\.System|System)\b", "Forbidden compiler/system import"),
)

# Unicode Lean operators are part of the proof, not whitespace. Dropping them
# made `≠` invisible to clone detection.
_TOKEN_RE = re.compile(
    r"[A-Za-z_][A-Za-z0-9_']*|\d+|:=|<=|>=|/\\|\\/|->|<->|"
    r"≠|≤|≥|∧|∨|¬|∀|∃|→|↔|⟨|⟩|"
    r"[(){}\[\]:,;.+*\-/<>=]"
)


@dataclass(frozen=True)
class SanitizationResult:
    """Result of static anti-cheat inspection before compiler execution."""

    passed: bool
    violations: List[str]


def strip_lean_comments(code: str) -> str:
    """Remove Lean 4 line (`--`) and nested block (`/- ... -/`) comments.

    An unclosed block comment is left in place. Swallowing the rest of the
    file would hide a trailing ``sorry`` from the sanitizer while a real
    Lean kernel would reject the file.
    """
    out: List[str] = []
    i = 0
    n = len(code)
    while i < n:
        if code.startswith("--", i):
            i += 2
            while i < n and code[i] != "\n":
                i += 1
            out.append(" ")
            continue
        if code.startswith("/-", i):
            depth = 1
            j = i + 2
            while j < n and depth:
                if code.startswith("/-", j):
                    depth += 1
                    j += 2
                elif code.startswith("-/", j):
                    depth -= 1
                    j += 2
                else:
                    j += 1
            if depth == 0:
                out.append(" ")
                i = j
                continue
            out.append(code[i])
            i += 1
            continue
        out.append(code[i])
        i += 1
    return "".join(out)


def sanitize_lean_submission(code: str) -> SanitizationResult:
    """Reject `sorry`, custom axioms, unsafe attributes, and meta-programming escapes."""
    cleaned = strip_lean_comments(code)
    violations: List[str] = []
    if not cleaned.strip():
        violations.append("Submission is empty after stripping comments")
        return SanitizationResult(passed=False, violations=violations)

    for pattern, reason in DISALLOWED_PATTERNS:
        if re.search(pattern, cleaned):
            violations.append(reason)

    return SanitizationResult(passed=len(violations) == 0, violations=violations)


def _extract_proof_body(code: str) -> str:
    """Isolate the tactic body after `:= by` when present to focus clone checks on proof logic."""
    cleaned = strip_lean_comments(code)
    marker = re.search(r":=\s*by\b", cleaned)
    if marker:
        return cleaned[marker.end() :]
    return cleaned


def alpha_normalize_fragment(code: str) -> Tuple[List[str], str]:
    """Alpha-normalize an arbitrary Lean fragment (statement or proof body)."""
    raw_tokens = _TOKEN_RE.findall(strip_lean_comments(code))
    var_map: Dict[str, str] = {}
    normalized: List[str] = []
    for tok in raw_tokens:
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_']*", tok):
            if tok in LEAN_RESERVED_TOKENS:
                normalized.append(tok)
            elif tok not in var_map:
                var_map[tok] = f"v{len(var_map)}"
                normalized.append(var_map[tok])
            else:
                normalized.append(var_map[tok])
        else:
            normalized.append(tok)

    joined = " ".join(normalized)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()
    return normalized, digest


def statement_alpha_hash(code: str) -> str:
    """Fingerprint the theorem header before ``:= by``, ignoring proof text."""
    cleaned = strip_lean_comments(code)
    marker = re.search(r":=\s*by\b", cleaned)
    header = cleaned[: marker.start()] if marker else cleaned
    _, digest = alpha_normalize_fragment(header)
    return digest


def alpha_normalize_lean(code: str) -> Tuple[List[str], str]:
    """
    Convert a Lean proof into an alpha-normalized token stream and SHA-256 fingerprint.

    Renaming local variables (`a -> x_0`) or changing whitespace/comments produces the
    exact same normalized hash, stopping trivial copycat submissions.
    """
    return alpha_normalize_fragment(_extract_proof_body(code))


def structural_similarity(code_a: str, code_b: str, ngram_size: int = 3) -> float:
    """
    Compute structural similarity in [0.0, 1.0] using alpha-normalized token n-grams.

    Returns 1.0 if normalized hashes match or tokens are identical after variable renaming.
    """
    toks_a, hash_a = alpha_normalize_lean(code_a)
    toks_b, hash_b = alpha_normalize_lean(code_b)
    if not toks_a or not toks_b:
        return 0.0
    if hash_a == hash_b:
        return 1.0

    # Fall back to token multiset overlap for very short proofs (< ngram_size)
    if len(toks_a) < ngram_size or len(toks_b) < ngram_size:
        set_a, set_b = set(toks_a), set(toks_b)
        return len(set_a & set_b) / max(1, len(set_a | set_b))

    grams_a = {tuple(toks_a[i : i + ngram_size]) for i in range(len(toks_a) - ngram_size + 1)}
    grams_b = {tuple(toks_b[i : i + ngram_size]) for i in range(len(toks_b) - ngram_size + 1)}
    return len(grams_a & grams_b) / max(1, len(grams_a | grams_b))


def extract_tactic_metrics(code: str) -> Dict[str, int]:
    """Compute Proof-Golf compactness metrics (AST-like token length and tactic count)."""
    tokens, _ = alpha_normalize_lean(code)
    cleaned_body = _extract_proof_body(code)
    lines = [ln.strip() for ln in cleaned_body.splitlines() if ln.strip()]
    tactic_hits = sum(1 for tok in tokens if tok in LEAN_RESERVED_TOKENS and tok not in {"Nat", "Int", "Prop"})
    return {
        "normalized_token_count": max(1, len(tokens)),
        "tactic_step_count": max(1, tactic_hits),
        "nonempty_lines": max(1, len(lines)),
    }


def compute_commitment(proof_code: str, miner_hotkey: str, salt: str) -> str:
    """Compute Phase-1 Commit hash bound to normalized proof, miner hotkey, and secret salt."""
    _, ast_hash = alpha_normalize_lean(proof_code)
    payload = f"{ast_hash}:{miner_hotkey}:{salt}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def verify_commitment(commitment: str, proof_code: str, miner_hotkey: str, salt: str) -> bool:
    """Verify that Phase-2 Reveal matches Phase-1 Commit."""
    expected = compute_commitment(proof_code, miner_hotkey, salt)
    if len(commitment) != len(expected):
        return False
    return hmac.compare_digest(expected, commitment)
