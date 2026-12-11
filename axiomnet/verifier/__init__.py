"""Verification, anti-cheat, and parametric theorem mutation primitives."""

from axiomnet.verifier.anti_cheat import (
    SanitizationResult,
    alpha_normalize_lean,
    compute_commitment,
    extract_tactic_metrics,
    sanitize_lean_submission,
    structural_similarity,
    verify_commitment,
)
from axiomnet.verifier.lean_kernel import VerificationResult, verify_lean_submission
from axiomnet.verifier.mutator import MutatedTheorem, mutate_theorem

__all__ = [
    "MutatedTheorem",
    "SanitizationResult",
    "VerificationResult",
    "alpha_normalize_lean",
    "compute_commitment",
    "extract_tactic_metrics",
    "mutate_theorem",
    "sanitize_lean_submission",
    "structural_similarity",
    "verify_commitment",
    "verify_lean_submission",
]
