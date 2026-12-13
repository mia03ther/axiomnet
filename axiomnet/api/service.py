"""
Framework-free service layer behind the Control Room API (and testable without FastAPI).

Holds the Arena's demo state: an EMA ``ScoreBoard`` that accumulates across "Run epoch"
clicks, so the UI can show how per-task payouts turn into the weight vector a validator
would submit with ``set_weights``.
"""

from __future__ import annotations

import os
import threading
from dataclasses import asdict
from typing import Dict, Iterable, List, Optional

from axiomnet import __version__
from axiomnet.analytics.stress_test import (
    compute_dtao_flywheel,
    run_sybil_stress_test,
    run_weight_copy_stress_test,
)
from axiomnet.base.neuron import BITTENSOR_ERROR, HAS_BITTENSOR
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.validator.forward import SIMULATED_MINERS, run_simulated_epoch
from axiomnet.validator.reward import CLONE_SIMILARITY_THRESHOLD, RUNNER_UP_POOL, WINNER_SHARE
from axiomnet.validator.scoreboard import DEFAULT_EMA_ALPHA, DIFFICULTY_MULTIPLIER, ScoreBoard
from axiomnet.verifier.anti_cheat import MAX_PROOF_CHARS
from axiomnet.verifier.lean_kernel import STANDARD_LEAN_AXIOMS, lean_status, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS, extract_and_certify_solidity

MAX_SOLIDITY_CHARS = 50_000  # MAX_PROOF_CHARS is shared with the validator (anti_cheat)

_lock = threading.Lock()
_board = ScoreBoard(alpha=0.3)  # faster EMA for an interactive demo (validators default to 0.1)
_history: List[Dict[str, object]] = []


def _clamp_ms(value: int) -> int:
    return int(min(30000, max(500, int(value))))


def mechanism() -> Dict[str, object]:
    return {
        "winner_share": WINNER_SHARE,
        "runner_up_pool": RUNNER_UP_POOL,
        "golf": "0.70 + 0.30 * L_min / L_i",
        "clone_similarity_threshold": CLONE_SIMILARITY_THRESHOLD,
        "ema_alpha_validator_default": DEFAULT_EMA_ALPHA,
        "ema_alpha_arena_demo": _board.alpha,
        "difficulty_multiplier": DIFFICULTY_MULTIPLIER,
        "axiom_whitelist": sorted(STANDARD_LEAN_AXIOMS),
    }


SIMULATION_HEALTH_NOTE = (
    "Lean 4 toolchain is unavailable. Verification is a deterministic simulation, not a Lean kernel check."
)
KERNEL_HEALTH_NOTE = "Lean 4 CLI is executing --trust=0 kernel checks with a #print axioms audit."


def configured_netuid() -> Optional[int]:
    """Testnet NetUID from AXIOMNET_NETUID, or None. AxiomNet never invents one."""
    raw = os.getenv("AXIOMNET_NETUID", "").strip()
    return int(raw) if raw.isdigit() else None


def health() -> Dict[str, object]:
    status = lean_status()
    return {
        "status": "ok",
        "version": __version__,
        "verification_backend": status["backend"],
        "kernel_checked": status["kernel_checked"],
        "verification_note": KERNEL_HEALTH_NOTE if status["kernel_checked"] else SIMULATION_HEALTH_NOTE,
        "testnet_netuid": configured_netuid(),
        "lean_binary": status["binary"],
        "lean_version": status["version"],
        "pinned_toolchain": status["pinned_toolchain"],
        "lean_matches_pin": status["matches_pin"],
        "benchmark_count": len(load_benchmarks()),
        "bittensor_sdk_installed": HAS_BITTENSOR,
        "bittensor_sdk_note": None if HAS_BITTENSOR else BITTENSOR_ERROR,
        "mechanism": mechanism(),
    }


def list_theorems() -> Dict[str, object]:
    return {"theorems": [asdict(b) for b in load_benchmarks()]}


def list_solidity_presets() -> Dict[str, object]:
    return {"presets": [asdict(p) for p in SOLIDITY_PRESETS]}


def mutate(theorem_id: str, epoch: int = 1) -> Dict[str, object]:
    bench = get_benchmark(theorem_id)
    return asdict(mutate_theorem(bench.id, bench.lean_statement, epoch=int(epoch)))


def verify(proof_code: str, expected_statement: Optional[str] = None, max_compile_ms: int = 10000) -> Dict[str, object]:
    if len(proof_code) > MAX_PROOF_CHARS:
        raise ValueError(f"proof_code is longer than {MAX_PROOF_CHARS} characters")
    if expected_statement is not None and len(expected_statement) > MAX_PROOF_CHARS:
        raise ValueError(f"expected_statement is longer than {MAX_PROOF_CHARS} characters")
    result = verify_lean_submission(
        proof_code=proof_code,
        expected_statement=expected_statement or None,
        max_compile_ms=_clamp_ms(max_compile_ms),
    )
    return asdict(result)


def scoreboard() -> Dict[str, object]:
    with _lock:
        return {
            "tasks_seen": _board.tasks_seen,
            "alpha": _board.alpha,
            "weights": _board.weights(),
            "leaderboard": _board.leaderboard(),
            "history": list(_history[-60:]),
        }


def reset_scoreboard() -> Dict[str, object]:
    global _board
    with _lock:
        _board = ScoreBoard(alpha=_board.alpha)
        _history.clear()
    return scoreboard()


def run_epoch(
    theorem_id: str = "erc4626_solvency",
    epoch: int = 1,
    mutate_statement: bool = True,
    max_compile_ms: int = 10000,
    offline_uids: Iterable[int] = (),
) -> Dict[str, object]:
    valid_uids = {uid for uid, *_ in SIMULATED_MINERS}
    offline = sorted({int(u) for u in offline_uids if int(u) in valid_uids})
    with _lock:
        report = run_simulated_epoch(
            theorem_id=theorem_id,
            epoch=int(epoch),
            mutate=mutate_statement,
            max_compile_ms=_clamp_ms(max_compile_ms),
            scoreboard=_board,
            offline_uids=offline,
        )
        _history.append(
            {
                "epoch": report.epoch,
                "theorem_id": report.theorem_id,
                "winner_uid": report.winner_uid,
                "weights": dict(report.ema_weights),
            }
        )
        payload = asdict(report)
        payload["scoreboard"] = {
            "tasks_seen": _board.tasks_seen,
            "alpha": _board.alpha,
            "leaderboard": _board.leaderboard(),
            "history": list(_history[-60:]),
        }
    return payload


def extract_solidity(solidity_code: str, max_compile_ms: int = 10000) -> Dict[str, object]:
    if len(solidity_code) > MAX_SOLIDITY_CHARS:
        raise ValueError(f"solidity_code is longer than {MAX_SOLIDITY_CHARS} characters")
    return extract_and_certify_solidity(solidity_code=solidity_code, max_compile_ms=_clamp_ms(max_compile_ms))


def stress_test(epochs: int = 20, sybil_clones: int = 10, enable_drand: bool = True, reveal_delay_epochs: int = 3) -> Dict[str, object]:
    return {
        "sybil": run_sybil_stress_test(epochs=epochs, sybil_clones=sybil_clones),
        "weight_copy": run_weight_copy_stress_test(
            epochs=epochs, enable_drand=enable_drand, reveal_delay_epochs=max(1, min(10, int(reveal_delay_epochs)))
        ),
    }


def dtao_calc(**kwargs: float) -> Dict[str, object]:
    return compute_dtao_flywheel(**kwargs)  # type: ignore[arg-type]


def warm_up_lean() -> None:
    """Compile one known-good proof so the first Arena request doesn't pay Lean's cold start."""
    if not lean_status()["available"]:
        return
    bench = get_benchmark("erc20_supply_conservation")
    try:
        verify_lean_submission(bench.reference_proof, expected_statement=bench.lean_statement, max_compile_ms=30000)
    except Exception:
        pass
