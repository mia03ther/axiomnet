"""AxiomNet Validator scoring: Axiom Hard-Gate, AST Clone Slashing, and Proof Golf."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from axiomnet.verifier.anti_cheat import structural_similarity, verify_commitment
from axiomnet.verifier.lean_kernel import VerificationResult, verify_lean_submission


@dataclass
class MinerSubmission:
    """Miner Phase-1 Commit + Phase-2 Reveal submission record."""

    uid: int
    miner_name: str
    miner_hotkey: str
    commitment: str
    commit_timestamp: float
    proof_code: str
    salt: str
    strategy: str = "unknown"


@dataclass
class EvaluatedMiner:
    """Full audit & reward outcome for a single Miner in an Epoch."""

    uid: int
    miner_name: str
    miner_hotkey: str
    strategy: str
    commit_verified: bool
    verification: VerificationResult
    uniqueness_factor: float
    proof_golf_factor: float
    raw_score: float
    normalized_weight: float
    status: str  # "WINNER" | "PASSED" | "SLASHED_CLONE" | "REJECTED_AXIOM" | "REJECTED_COMMIT" | "REJECTED_COMPILE"
    audit_notes: List[str] = field(default_factory=list)


def score_epoch_submissions(
    submissions: List[MinerSubmission],
    expected_statement: Optional[str] = None,
    max_compile_ms: int = 10000,
    clone_similarity_threshold: float = 0.88,
    prefer_cli: bool = True,
) -> List[EvaluatedMiner]:
    """
    Evaluate all miner submissions for an epoch and compute Yuma-ready weights.

    Pipeline:
      1. Sort by Phase-1 commit timestamp, then UID (earliest commit wins ties/clones).
      2. Verify Phase-2 Reveal matches Phase-1 Commitment hash.
      3. Run Zero-Trust Lean 4 verifier (`sorryAx` check, axiom whitelist, compile timeout).
      4. Run Alpha-Normalized AST structural clone detection against earlier valid proofs.
      5. Apply Proof-Golf compactness bonus: `0.70 + 0.30 * (L_min / L_i)`.
      6. Normalize weights to sum to 1.0 across passing non-clone miners.
    """
    ordered = sorted(submissions, key=lambda s: (s.commit_timestamp, s.uid))
    pre_results: List[Dict[str, object]] = []
    accepted_proofs: List[MinerSubmission] = []

    for sub in ordered:
        notes: List[str] = []
        commit_ok = verify_commitment(
            sub.commitment, sub.proof_code, sub.miner_hotkey, sub.salt
        )
        ver = verify_lean_submission(
            sub.proof_code,
            expected_statement=expected_statement,
            max_compile_ms=max_compile_ms,
            prefer_cli=prefer_cli,
        )

        if not commit_ok:
            notes.append("Phase-2 reveal hash mismatch against Phase-1 commitment")
            pre_results.append(
                {
                    "sub": sub,
                    "commit_ok": False,
                    "ver": ver,
                    "uniqueness": 0.0,
                    "status": "REJECTED_COMMIT",
                    "notes": notes,
                }
            )
            continue

        if not ver.valid:
            status = (
                "REJECTED_AXIOM"
                if ver.backend == "anti_cheat_sanitizer" or any("axiom" in e.lower() or "sorry" in e.lower() for e in ver.errors)
                else "REJECTED_COMPILE"
            )
            notes.extend(ver.errors)
            pre_results.append(
                {
                    "sub": sub,
                    "commit_ok": True,
                    "ver": ver,
                    "uniqueness": 0.0,
                    "status": status,
                    "notes": notes,
                }
            )
            continue

        # Anti-Sybil / Anti-Copycat: compare alpha-normalized AST against earlier accepted commits
        clone_of: Optional[str] = None
        max_sim = 0.0
        for prev in accepted_proofs:
            sim = structural_similarity(sub.proof_code, prev.proof_code)
            if sim > max_sim:
                max_sim = sim
            if sim >= clone_similarity_threshold:
                clone_of = prev.miner_name
                break

        if clone_of is not None:
            notes.append(
                f"Alpha-normalized AST structural clone of earlier commit `{clone_of}` "
                f"(similarity={max_sim:.1%}); slashed to 0.0"
            )
            pre_results.append(
                {
                    "sub": sub,
                    "commit_ok": True,
                    "ver": ver,
                    "uniqueness": 0.0,
                    "status": "SLASHED_CLONE",
                    "notes": notes,
                }
            )
            continue

        accepted_proofs.append(sub)
        if ver.backend == "deterministic_sim":
            notes.append(
                f"Simulation accepted in {ver.compile_ms}ms. Lean 4 kernel did not run."
            )
        elif ver.backend == "lean4_cli":
            notes.append(f"Verified with lean --trust=0 in {ver.compile_ms}ms")
        else:
            notes.append(f"Verified cleanly via `{ver.backend}` in {ver.compile_ms}ms")
        pre_results.append(
            {
                "sub": sub,
                "commit_ok": True,
                "ver": ver,
                "uniqueness": 1.0,
                "status": "PASSED",
                "notes": notes,
            }
        )

    # Proof Golf shortest-AST baseline across passing non-clone submissions
    valid_lengths = [
        item["ver"].token_length  # type: ignore[union-attr]
        for item in pre_results
        if item["uniqueness"] > 0.0  # type: ignore[operator]
    ]
    min_tokens = min(valid_lengths) if valid_lengths else 1

    evaluated: List[EvaluatedMiner] = []
    for item in pre_results:
        sub: MinerSubmission = item["sub"]  # type: ignore[assignment]
        ver: VerificationResult = item["ver"]  # type: ignore[assignment]
        uniq: float = item["uniqueness"]  # type: ignore[assignment]
        notes: List[str] = item["notes"]  # type: ignore[assignment]
        status: str = item["status"]  # type: ignore[assignment]

        if uniq > 0.0:
            golf = round(0.70 + 0.30 * (min_tokens / max(1, ver.token_length)), 4)
            raw_score = round(uniq * golf, 4)
            notes.append(f"Proof Golf compactness factor={golf:.4f} (tokens={ver.token_length}, best={min_tokens})")
        else:
            golf = 0.0
            raw_score = 0.0

        evaluated.append(
            EvaluatedMiner(
                uid=sub.uid,
                miner_name=sub.miner_name,
                miner_hotkey=sub.miner_hotkey,
                strategy=sub.strategy,
                commit_verified=bool(item["commit_ok"]),
                verification=ver,
                uniqueness_factor=uniq,
                proof_golf_factor=golf,
                raw_score=raw_score,
                normalized_weight=0.0,
                status=status,
                audit_notes=notes,
            )
        )

    _assign_normalized_weights(evaluated)

    # Re-sort by uid for deterministic Yuma weight vector alignment
    evaluated.sort(key=lambda m: m.uid)
    return evaluated


def _assign_normalized_weights(evaluated: List[EvaluatedMiner]) -> None:
    """Scale raw scores to a 4-decimal weight vector that sums to 1."""
    total_raw = sum(m.raw_score for m in evaluated)
    if total_raw <= 0:
        return
    winner = max(evaluated, key=lambda m: m.raw_score)
    for m in evaluated:
        m.normalized_weight = round(m.raw_score / total_raw, 4)
        if m.uid == winner.uid and m.raw_score > 0:
            m.status = "WINNER"
    drift = round(1.0 - sum(m.normalized_weight for m in evaluated), 4)
    winner.normalized_weight = round(max(0.0, winner.normalized_weight + drift), 4)
