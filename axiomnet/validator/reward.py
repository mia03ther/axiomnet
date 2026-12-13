"""
Per-challenge scoring: gates -> duplicate collapse -> winner / runner-up payout.

Every submission is processed in commit order (earliest Phase-1 commit first):

=====  ===============================================  =====================
Step   Check                                            Failure status
=====  ===============================================  =====================
0      size <= MAX_PROOF_CHARS and valid UTF-8 text     REJECTED_COMPILE
1      reveal matches the Phase-1 commitment            REJECTED_COMMIT
2      static sanitizer (sorry, axiom, #exit, macros)   REJECTED_AXIOM
3      single theorem + statement == challenge          REJECTED_STATEMENT
4      duplicate of an earlier *eligible* proof         SLASHED_CLONE
5      Lean kernel + ``#print axioms`` whitelist        REJECTED_COMPILE / REJECTED_AXIOM
=====  ===============================================  =====================

Duplicates are detected *before* compiling, so a Sybil flood of copies costs the
validator one kernel check. Each proof is tokenised once (``proof_shape``), so the
duplicate search stays cheap with many miners. No miner-controlled value can raise here:
a hostile reveal is rejected on its own and never voids the task for everyone else.

Payout over the eligible set E (scores sum to 1 whenever E is non-empty):

* **Winner** = shortest proof (normalised tokens); ties -> earliest commit -> a per-task
  hash of the hotkey. It receives ``WINNER_SHARE`` (80 %), or 100 % if it is alone.
* **Runner-up pool** (20 %) is split among the other eligible proofs in proportion to
  ``golf_i = 0.70 + 0.30 * L_min / L_i``.

Why this split: extra hotkeys of one operator can never win more than one task, and
together they can at most share the 20 % pool. Copies are worth nothing, and padding a
proof makes it longer, which can only lower its rank and golf factor.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import List, Optional

from axiomnet.verifier.anti_cheat import (
    MAX_PROOF_CHARS,
    ProofShape,
    extract_tactic_metrics,
    extract_theorem_name,
    proof_fingerprint,
    proof_shape,
    sanitize_lean_submission,
    shape_similarity,
    utf8_encodable,
    verify_commitment,
)
from axiomnet.verifier.lean_kernel import INPUT_NOTE, VerificationResult, verify_lean_submission

WINNER_SHARE = 0.80
RUNNER_UP_POOL = 0.20
GOLF_FLOOR = 0.70
CLONE_SIMILARITY_THRESHOLD = 0.88

STATUS_WINNER = "WINNER"
STATUS_PASSED = "PASSED"
STATUS_CLONE = "SLASHED_CLONE"
STATUS_AXIOM = "REJECTED_AXIOM"
STATUS_COMMIT = "REJECTED_COMMIT"
STATUS_STATEMENT = "REJECTED_STATEMENT"
STATUS_COMPILE = "REJECTED_COMPILE"


@dataclass
class MinerSubmission:
    """Phase-1 commitment + Phase-2 reveal of one miner for one task."""

    uid: int
    miner_name: str
    miner_hotkey: str
    commitment: str
    commit_timestamp: float  # commit latency (s) measured by the validator, or a timestamp
    proof_code: str
    salt: str
    strategy: str = "unknown"


@dataclass
class EvaluatedMiner:
    """Audit trail and payout of a single miner for one task."""

    uid: int
    miner_name: str
    miner_hotkey: str
    strategy: str
    commit_verified: bool
    verification: VerificationResult
    uniqueness_factor: float
    proof_golf_factor: float
    raw_score: float
    normalized_weight: float  # this task's payout share (sums to 1 over the task)
    status: str  # WINNER | PASSED | SLASHED_CLONE | REJECTED_AXIOM | REJECTED_COMMIT | REJECTED_STATEMENT | REJECTED_COMPILE
    audit_notes: List[str] = field(default_factory=list)
    commit_timestamp: float = 0.0
    rank: Optional[int] = None
    duplicate_of_uid: Optional[int] = None
    proof_code: str = ""  # the revealed submission, kept for audit trails and the Arena UI


def _tiebreak(task_id: str, hotkey: str) -> str:
    return hashlib.sha256(f"{task_id}|{hotkey}".encode("utf-8")).hexdigest()


def _acceptable_input(proof_code: object) -> bool:
    return utf8_encodable(proof_code) and len(proof_code) <= MAX_PROOF_CHARS  # type: ignore[arg-type]


def _input_rejected(proof_code: object) -> VerificationResult:
    """Result for a reveal that is too large or not text; nothing in it is parsed."""
    too_long = isinstance(proof_code, str) and len(proof_code) > MAX_PROOF_CHARS
    return VerificationResult(
        valid=False, backend="input_check", compile_ms=0.0, theorem_name="unknown_theorem",
        ast_hash="", token_length=0, tactic_steps=0,
        errors=[f"Reveal is longer than {MAX_PROOF_CHARS} characters" if too_long else "Reveal is not valid UTF-8 text"],
        failure_kind="size" if too_long else "encoding",
        assurance="rejected_before_kernel", note=INPUT_NOTE,
    )


def _audit_copy(proof_code: object, limit: int = 2000) -> str:
    """The revealed text kept for audit trails / the UI (bounded and printable)."""
    if not isinstance(proof_code, str):
        return ""
    text = proof_code.encode("utf-8", "replace").decode("utf-8")
    return text if len(text) <= limit else text[:limit] + f"\n... [{len(text) - limit} more characters not shown]"


def _placeholder_result(sub: MinerSubmission, backend: str, errors: List[str], kind: str) -> VerificationResult:
    """Result for submissions that are rejected before the kernel is ever invoked."""
    metrics = extract_tactic_metrics(sub.proof_code)
    return VerificationResult(
        valid=False,
        backend=backend,
        compile_ms=0.0,
        theorem_name=extract_theorem_name(sub.proof_code),
        ast_hash=proof_fingerprint(sub.proof_code),
        token_length=metrics["normalized_token_count"],
        tactic_steps=metrics["tactic_step_count"],
        errors=errors,
        failure_kind=kind,
        assurance="rejected_before_kernel",
        note={
            "commit": "Rejected before compilation: the reveal does not match the Phase-1 commitment.",
            "duplicate": "Not compiled: duplicate of an earlier eligible proof.",
        }.get(kind, "Rejected before compilation."),
    )


def score_epoch_submissions(
    submissions: List[MinerSubmission],
    expected_statement: Optional[str] = None,
    max_compile_ms: int = 10000,
    clone_similarity_threshold: float = CLONE_SIMILARITY_THRESHOLD,
    prefer_cli: bool = True,
    task_id: str = "",
    runner_up_pool: float = RUNNER_UP_POOL,
) -> List[EvaluatedMiner]:
    """
    Evaluate all submissions for one task and return per-miner payout shares.

    ``expected_statement`` (the validator's challenge) is required: without it a miner
    could prove a statement of its own choosing.
    """
    if not expected_statement or not expected_statement.strip():
        raise ValueError("score_epoch_submissions needs the validator's challenge statement")
    ordered = sorted(
        submissions,
        key=lambda s: (s.commit_timestamp, _tiebreak(task_id, s.miner_hotkey)),
    )
    evaluated: List[EvaluatedMiner] = []
    eligible: List[EvaluatedMiner] = []
    eligible_shapes: List[ProofShape] = []  # parallel to `eligible`

    def record(sub: MinerSubmission, ver: VerificationResult, status: str, notes: List[str],
               commit_ok: bool, duplicate_of: Optional[int] = None) -> EvaluatedMiner:
        item = EvaluatedMiner(
            uid=sub.uid,
            miner_name=sub.miner_name,
            miner_hotkey=sub.miner_hotkey,
            strategy=sub.strategy,
            commit_verified=commit_ok,
            verification=ver,
            uniqueness_factor=0.0,
            proof_golf_factor=0.0,
            raw_score=0.0,
            normalized_weight=0.0,
            status=status,
            audit_notes=notes,
            commit_timestamp=sub.commit_timestamp,
            duplicate_of_uid=duplicate_of,
            proof_code=_audit_copy(sub.proof_code),
        )
        evaluated.append(item)
        return item

    for sub in ordered:
        # 0. Bounded, encodable input (nothing below runs on a hostile blob).
        if not _acceptable_input(sub.proof_code):
            ver = _input_rejected(sub.proof_code)
            record(sub, ver, STATUS_COMPILE, list(ver.errors), False)
            continue

        # 1. Commit-reveal binding.
        if not verify_commitment(sub.commitment, sub.proof_code, sub.miner_hotkey, sub.salt, task_id):
            ver = _placeholder_result(
                sub, "commit_check", ["Phase-2 reveal does not match the Phase-1 commitment"], "commit"
            )
            record(sub, ver, STATUS_COMMIT, ["Phase-2 reveal hash mismatch against Phase-1 commitment"], False)
            continue

        # 2. Static sanitizer (cheap, no compiler).
        sanitized = sanitize_lean_submission(sub.proof_code)
        if not sanitized.passed:
            ver = verify_lean_submission(
                sub.proof_code, expected_statement, max_compile_ms=max_compile_ms, prefer_cli=prefer_cli
            )
            record(sub, ver, STATUS_AXIOM, list(sanitized.violations), True)
            continue

        # 4. Duplicate collapse against earlier eligible proofs (before compiling).
        shape = proof_shape(sub.proof_code)
        duplicate: Optional[EvaluatedMiner] = None
        best_sim = 0.0
        for prev, prev_shape in zip(eligible, eligible_shapes):
            sim = shape_similarity(shape, prev_shape)
            best_sim = max(best_sim, sim)
            if sim >= clone_similarity_threshold:
                duplicate = prev
                break

        if duplicate is not None:
            ver = _placeholder_result(sub, "duplicate_check", [], "duplicate")
            record(
                sub,
                ver,
                STATUS_CLONE,
                [
                    f"Duplicate of UID {duplicate.uid} (`{duplicate.miner_name}`, committed earlier): "
                    f"similarity={best_sim:.0%} after stripping comments, renaming locals and "
                    "removing no-op tactics -> payout 0"
                ],
                True,
                duplicate_of=duplicate.uid,
            )
            continue

        # 3 + 5. Statement binding and Lean kernel (verify_lean_submission does both).
        ver = verify_lean_submission(
            sub.proof_code, expected_statement, max_compile_ms=max_compile_ms, prefer_cli=prefer_cli
        )
        notes: List[str] = list(ver.notes)
        if not ver.valid:
            if ver.failure_kind == "statement":
                status = STATUS_STATEMENT
            elif ver.failure_kind in ("sanitizer", "axiom"):
                status = STATUS_AXIOM
            else:
                status = STATUS_COMPILE
            record(sub, ver, status, list(ver.errors) + notes, True)
            continue

        check = "Lean kernel" if ver.kernel_checked else "SIMULATED check (Lean not installed)"
        notes.insert(0, f"{check} passed via `{ver.backend}` in {ver.compile_ms} ms")
        item = record(sub, ver, STATUS_PASSED, notes, True)
        item.uniqueness_factor = 1.0
        eligible.append(item)
        eligible_shapes.append(shape)

    # Payout: winner = shortest proof, ties -> earliest commit -> per-task hash.
    if eligible:
        ranked = sorted(
            eligible,
            key=lambda m: (m.verification.token_length, m.commit_timestamp, _tiebreak(task_id, m.miner_hotkey)),
        )
        min_tokens = max(1, ranked[0].verification.token_length)
        for idx, item in enumerate(ranked):
            item.rank = idx + 1
            item.proof_golf_factor = round(
                GOLF_FLOOR + (1.0 - GOLF_FLOOR) * (min_tokens / max(1, item.verification.token_length)), 4
            )

        winner, others = ranked[0], ranked[1:]
        pool = runner_up_pool if others else 0.0
        winner.raw_score = round(1.0 - pool, 4)
        winner.status = STATUS_WINNER
        golf_total = sum(m.proof_golf_factor for m in others)
        for item in others:
            item.raw_score = round(pool * item.proof_golf_factor / golf_total, 4) if golf_total else 0.0
        # Rounding to 4 decimals can leave +-0.0001; absorb it in the pool so the winner stays at 80 %.
        drift = round(1.0 - sum(m.raw_score for m in ranked), 4)
        absorber = others[0] if others else winner
        absorber.raw_score = round(max(0.0, absorber.raw_score + drift), 4)
        for item in ranked:
            item.normalized_weight = item.raw_score
            role = "winner (shortest proof)" if item is winner else f"runner-up #{item.rank - 1}"
            item.audit_notes.append(
                f"{role}: tokens={item.verification.token_length} (best={min_tokens}), "
                f"golf={item.proof_golf_factor:.2f}, payout={item.raw_score:.2%}"
            )

    evaluated.sort(key=lambda m: m.uid)
    return evaluated
