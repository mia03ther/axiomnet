"""
Local end-to-end epoch: challenge -> commit -> reveal -> verify -> score -> EMA.

``run_simulated_epoch`` exercises exactly the validator code path used on testnet
(``score_epoch_submissions`` + ``ScoreBoard``) with four deterministic miner archetypes
instead of real axons:

* UID 0 AlphaProver-MCTS  - honest, shortest proof, commits first
* UID 1 AxiomCheater-Bot   - declares a custom ``axiom`` to "prove" anything
* UID 2 AST-Copycat-Sybil  - copies UID 0 (renamed variables, comment, no-op ``skip``)
* UID 3 BloatedTactic-Node - valid but verbose proof

Only the network transport (Axon/Dendrite) and the on-chain ``set_weights`` call are
simulated. Proof checking uses the real Lean kernel whenever ``lean`` is installed.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from axiomnet.benchmarks import BenchmarkTheorem, get_benchmark
from axiomnet.miner.prover import NeuroSymbolicProver, build_adversarial_persona_proof
from axiomnet.validator.reward import (
    RUNNER_UP_POOL,
    WINNER_SHARE,
    EvaluatedMiner,
    MinerSubmission,
    score_epoch_submissions,
)
from axiomnet.validator.scoreboard import ScoreBoard
from axiomnet.verifier.anti_cheat import compute_commitment
from axiomnet.verifier.lean_kernel import VerificationResult, lean_status
from axiomnet.verifier.mutator import mutate_theorem

# (uid, display name, hotkey, persona, commit latency in seconds)
SIMULATED_MINERS = [
    (0, "AlphaProver-MCTS", "5AlphaProverHotkey001", "alpha_prover", 1.10),
    (1, "AxiomCheater-Bot", "5CheaterHotkey002", "axiom_cheater", 1.20),
    (2, "AST-Copycat-Sybil", "5CopycatHotkey003", "ast_copycat", 1.90),
    (3, "BloatedTactic-Node", "5BloatedHotkey004", "bloated_prover", 2.40),
]


@dataclass
class EpochReport:
    """Complete record of one AxiomNet validation epoch (one task)."""

    epoch: int
    theorem_id: str
    theorem_title: str
    category: str
    mutated_name: str
    mutation_seed_offset: int
    lean_challenge: str
    miners: List[EvaluatedMiner]
    yuma_weights: Dict[int, float]  # this task's payout split (input to the EMA)
    drand_commit_status: str = "not_submitted_local_simulation"
    timestamp: float = field(default_factory=time.time)
    task_id: str = ""
    difficulty: str = "medium"
    verification_backend: str = "deterministic_sim"
    kernel_checked: bool = False
    lean_version: Optional[str] = None
    winner_uid: Optional[int] = None
    phases: List[Dict[str, object]] = field(default_factory=list)
    pipeline: Dict[str, int] = field(default_factory=dict)
    ema_weights: Dict[int, float] = field(default_factory=dict)
    mechanism: Dict[str, float] = field(default_factory=dict)


def _no_response(uid: int, name: str, hotkey: str) -> EvaluatedMiner:
    empty = VerificationResult(
        valid=False, backend="no_response", compile_ms=0.0, theorem_name="", ast_hash="",
        token_length=0, tactic_steps=0, errors=["No commitment before the commit window closed"],
        failure_kind="no_response",
    )
    return EvaluatedMiner(
        uid=uid, miner_name=name, miner_hotkey=hotkey, strategy="offline", commit_verified=False,
        verification=empty, uniqueness_factor=0.0, proof_golf_factor=0.0, raw_score=0.0,
        normalized_weight=0.0, status="NO_RESPONSE",
        audit_notes=["Queried but no commitment arrived in time -> payout 0 (EMA decays)"],
    )


def _pipeline_counts(miners: List[EvaluatedMiner]) -> Dict[str, int]:
    counts = {"submitted": sum(1 for m in miners if m.status != "NO_RESPONSE"), "commit_ok": 0, "gates_passed": 0, "duplicates": 0, "eligible": 0}
    for m in miners:
        counts["commit_ok"] += int(m.commit_verified)
        counts["duplicates"] += int(m.status == "SLASHED_CLONE")
        counts["eligible"] += int(m.status in ("WINNER", "PASSED"))
        counts["gates_passed"] += int(m.status in ("WINNER", "PASSED", "SLASHED_CLONE"))
    return counts


def run_simulated_epoch(
    theorem_id: str = "erc4626_solvency",
    epoch: int = 1,
    mutate: bool = True,
    max_compile_ms: int = 10000,
    prefer_cli: bool = True,
    scoreboard: Optional[ScoreBoard] = None,
    validator_salt: str = "axiomnet-val-0",
    offline_uids: Sequence[int] = (),
) -> EpochReport:
    """
    Run one complete two-phase commit-reveal task across the four miner archetypes.

    ``offline_uids`` simulate miners that are queried but never answer: they score 0 for
    the task, so their EMA weight decays (used by the Arena's "outage" toggle).
    """
    bench: BenchmarkTheorem = get_benchmark(theorem_id)
    if mutate:
        mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=epoch, hotkey_salt=validator_salt)
        challenge_stmt, mutated_name, seed_offset = mutated.lean_statement, mutated.mutated_name, mutated.seed_offset
        sig = mutated.signature_hash
    else:
        challenge_stmt, mutated_name, seed_offset = bench.lean_statement, bench.id, 0
        sig = hashlib.sha256(challenge_stmt.encode("utf-8")).hexdigest()[:16]
    task_id = f"local-e{epoch}-{sig}"

    prover = NeuroSymbolicProver()
    honest = prover.solve(challenge_stmt, max_compile_ms=max_compile_ms, prefer_cli=prefer_cli)

    submissions: List[MinerSubmission] = []
    phases: List[Dict[str, object]] = []
    offline = set(offline_uids)
    if 0 in offline:
        offline.add(2)  # the copycat has nothing to copy when the original prover is offline
    for uid, name, hotkey, persona, latency in SIMULATED_MINERS:
        if uid in offline:
            phases.append({"uid": uid, "commit_latency_s": None, "commitment": None})
            continue
        proof_code = build_adversarial_persona_proof(persona, challenge_stmt, honest.proof_code)
        salt = hashlib.sha256(f"{task_id}|{hotkey}|salt".encode("utf-8")).hexdigest()[:16]
        commitment = compute_commitment(proof_code, hotkey, salt, task_id)
        submissions.append(
            MinerSubmission(
                uid=uid,
                miner_name=name,
                miner_hotkey=hotkey,
                commitment=commitment,
                commit_timestamp=latency,
                proof_code=proof_code,
                salt=salt,
                strategy=honest.strategy if persona == "alpha_prover" else persona,
            )
        )
        phases.append({"uid": uid, "commit_latency_s": latency, "commitment": commitment[:16]})

    evaluated = score_epoch_submissions(
        submissions,
        expected_statement=challenge_stmt,
        max_compile_ms=max_compile_ms,
        prefer_cli=prefer_cli,
        task_id=task_id,
    )
    for uid, name, hotkey, _persona, _latency in SIMULATED_MINERS:
        if uid in offline:
            evaluated.append(_no_response(uid, name, hotkey))
    evaluated.sort(key=lambda m: m.uid)
    payouts = {m.uid: m.normalized_weight for m in evaluated}
    winner = next((m.uid for m in evaluated if m.status == "WINNER"), None)

    ema: Dict[int, float] = {}
    if scoreboard is not None:
        scoreboard.update(
            payouts,
            queried_uids=[m.uid for m in evaluated],
            hotkeys={m.uid: m.miner_hotkey for m in evaluated},
            names={m.uid: m.miner_name for m in evaluated},
            difficulty=bench.difficulty,
        )
        ema = {uid: round(w, 6) for uid, w in scoreboard.weights().items()}

    status = lean_status() if prefer_cli else {"backend": "deterministic_sim", "version": None}
    kernel = any(m.verification.kernel_checked for m in evaluated)
    return EpochReport(
        epoch=epoch,
        theorem_id=bench.id,
        theorem_title=bench.title,
        category=bench.category,
        mutated_name=mutated_name,
        mutation_seed_offset=seed_offset,
        lean_challenge=challenge_stmt,
        miners=evaluated,
        yuma_weights=payouts,
        task_id=task_id,
        difficulty=bench.difficulty,
        verification_backend=str(status.get("backend", "deterministic_sim")),
        kernel_checked=kernel,
        lean_version=status.get("version") if kernel else None,  # type: ignore[arg-type]
        winner_uid=winner,
        phases=phases,
        pipeline=_pipeline_counts(evaluated),
        ema_weights=ema,
        mechanism={"winner_share": WINNER_SHARE, "runner_up_pool": RUNNER_UP_POOL},
    )
