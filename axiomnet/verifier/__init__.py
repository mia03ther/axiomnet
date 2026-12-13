"""Verification, anti-cheat, and per-epoch theorem mutation primitives."""

from axiomnet.verifier.anti_cheat import (
    SanitizationResult,
    alpha_normalize_lean,
    canonical_proof_body,
    compute_commitment,
    extract_tactic_metrics,
    proof_fingerprint,
    sanitize_lean_submission,
    split_proof,
    statements_match,
    structural_similarity,
    verify_commitment,
)
from axiomnet.verifier.lean_kernel import (
    VerificationResult,
    detect_lean_binary,
    lean_status,
    verify_lean_submission,
)
from axiomnet.verifier.mutator import MutatedTheorem, mutate_theorem

__all__ = [
    "MutatedTheorem",
    "SanitizationResult",
    "VerificationResult",
    "alpha_normalize_lean",
    "canonical_proof_body",
    "compute_commitment",
    "detect_lean_binary",
    "extract_tactic_metrics",
    "lean_status",
    "mutate_theorem",
    "proof_fingerprint",
    "sanitize_lean_submission",
    "split_proof",
    "statements_match",
    "structural_similarity",
    "verify_commitment",
    "verify_lean_submission",
]
