"""
AxiomNet validator.

    # live (testnet) - requires the real Lean kernel
    python neurons/validator.py --netuid <id> --network test --wallet.name <cold> --wallet.hotkey <hot>

    # offline: several tasks through the real scoring + EMA code, no chain needed
    python neurons/validator.py --local-demo --epochs 6

Each step = one task:
  1. pick a benchmark and mutate it with a secret per-task salt (unpredictable statement)
  2. Phase 1: query miners for commitments (latency is measured per miner)
  3. Phase 2: query only miners that committed in time for proof + salt
  4. score the task (commit binding, sanitizer, statement binding, duplicates, Lean kernel)
  5. fold the payouts into the persisted EMA scoreboard
  6. set weights when the chain's rate limit allows (drand commit-reveal is applied by the
     chain when the subnet enables `commit_reveal_weights_enabled`)
"""

from __future__ import annotations

import argparse
import logging
import math
import random
import secrets
import sys
from pathlib import Path
from typing import Dict, List, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.base.neuron import NeuronConfig, require_explicit_netuid
from axiomnet.base.validator import BaseValidatorNeuron
from axiomnet.benchmarks import load_benchmarks
from axiomnet.console import configure_stdio
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.validator.reward import MinerSubmission, score_epoch_submissions
from axiomnet.validator.scoreboard import ScoreBoard
from axiomnet.verifier.lean_kernel import lean_status
from axiomnet.verifier.mutator import mutate_theorem

logger = logging.getLogger("axiomnet.validator")


def _latency(resp: object, default: float) -> float:
    """Commit latency measured by the validator's dendrite (never NaN/negative: it orders payouts)."""
    try:
        value = getattr(getattr(resp, "dendrite", None), "process_time", None)
        latency = float(value) if value is not None else default
    except (TypeError, ValueError):
        return default
    return latency if math.isfinite(latency) and latency >= 0 else default


def _ok(resp: object) -> bool:
    status = getattr(getattr(resp, "dendrite", None), "status_code", None)
    try:
        return status is None or int(status) == 200
    except (TypeError, ValueError):
        return False


class AxiomNetValidator(BaseValidatorNeuron):
    """Two-phase commit-reveal validator with an EMA scoreboard persisted on disk."""

    def __init__(self, config: NeuronConfig) -> None:
        super().__init__(config)
        self.catalog = load_benchmarks()
        hotkey = self.bridge.wallet.hotkey.ss58_address if self.bridge.wallet else "local"
        self.state_path = Path(config.state_dir).expanduser() / f"scoreboard-netuid{config.netuid}-{hotkey[:10]}.json"
        self.scoreboard = (
            ScoreBoard(alpha=config.ema_alpha)
            if config.local_demo
            else ScoreBoard.load(self.state_path, alpha=config.ema_alpha)
        )
        if not config.local_demo:
            status = lean_status()
            if not status["available"] and not config.allow_simulated_verifier:
                raise RuntimeError(
                    "No `lean` binary found. Live validators must check proofs with the real Lean "
                    "kernel (run scripts/setup_lean4.sh or see README). Use "
                    "--allow-simulated-verifier only for dry runs; it can be gamed."
                )
            if status["available"] and not status["matches_pin"]:
                logger.warning(
                    "Lean version %s differs from the pinned %s; validators should agree on one toolchain",
                    status["version"], status["pinned_toolchain"],
                )

    def _candidate_uids(self) -> List[int]:
        metagraph = self.bridge.metagraph
        uids = [
            uid
            for uid, axon in enumerate(metagraph.axons)
            if uid != self.bridge.uid and bool(getattr(axon, "is_serving", True))
        ]
        random.shuffle(uids)
        return uids[: self.config.sample_size]

    def step_testnet(self, step: int) -> None:
        metagraph = self.bridge.metagraph
        bench = random.choice(self.catalog)
        mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=step, hotkey_salt=secrets.token_hex(16))
        task_id = f"{self.bridge.wallet.hotkey.ss58_address[:8]}-{step}-{mutated.signature_hash}"
        uids = self._candidate_uids()
        if not uids:
            logger.info("[step %d] no serving miners on netuid %s", step, self.config.netuid)
            return

        def challenge(phase: str) -> FormalTheoremSynapse:
            return FormalTheoremSynapse(
                task_id=task_id,
                theorem_name=mutated.mutated_name,
                lean_statement=mutated.lean_statement,
                difficulty=bench.difficulty,
                max_compile_ms=self.config.max_compile_ms,
                phase=phase,
                epoch=step,
            )

        # Phase 1: commitments only. deserialize=False -> we get Synapse objects back.
        try:
            commit_responses = list(self.dendrite.query(
                axons=[metagraph.axons[u] for u in uids],
                synapse=challenge("commit"),
                timeout=self.config.query_timeout_sec,
                deserialize=False,
            ) or [])
        except Exception as exc:  # network errors must not kill the validator
            logger.warning("[step %d] commit query failed: %s", step, exc)
            return
        commits: Dict[int, Tuple[str, float]] = {}
        for uid, resp in zip(uids, commit_responses):
            commitment = getattr(resp, "proof_commitment", None)
            if commitment and _ok(resp):
                # A real commitment is 64 hex chars; keep a bounded copy of whatever was sent.
                commits[uid] = (str(commitment)[:128], _latency(resp, self.config.query_timeout_sec))

        # Phase 2: reveal, only for miners that committed before the window closed.
        submissions: List[MinerSubmission] = []
        if commits:
            reveal_uids = list(commits)
            try:
                reveal_responses = list(self.dendrite.query(
                    axons=[metagraph.axons[u] for u in reveal_uids],
                    synapse=challenge("reveal"),
                    timeout=self.config.query_timeout_sec,
                    deserialize=False,
                ) or [])
            except Exception as exc:
                # The validator's own network failed: skip the task instead of scoring every
                # committed miner 0 (which would decay honest miners' EMA for our outage).
                logger.warning("[step %d] reveal query failed, task skipped: %s", step, exc)
                return
            for uid, resp in zip(reveal_uids, reveal_responses):
                proof_code = getattr(resp, "proof_code", None) or ""
                if not proof_code or not _ok(resp):
                    continue
                commitment, latency = commits[uid]
                submissions.append(
                    MinerSubmission(
                        uid=uid,
                        miner_name=f"UID-{uid}",
                        miner_hotkey=metagraph.hotkeys[uid],  # registered hotkey, not a claimed one
                        commitment=commitment,
                        commit_timestamp=latency,
                        proof_code=proof_code,
                        salt=getattr(resp, "salt", None) or "",
                        strategy=getattr(resp, "search_strategy", None) or "live",
                    )
                )

        evaluated = (
            score_epoch_submissions(
                submissions,
                expected_statement=mutated.lean_statement,
                max_compile_ms=self.config.max_compile_ms,
                prefer_cli=True,  # uses Lean whenever installed (startup refuses to run without it)
                task_id=task_id,
            )
            if submissions
            else []
        )
        payouts = {m.uid: m.normalized_weight for m in evaluated}
        self.scoreboard.sync_hotkeys(list(metagraph.hotkeys))
        self.scoreboard.update(
            payouts,
            queried_uids=uids,
            hotkeys={u: metagraph.hotkeys[u] for u in uids},
            difficulty=bench.difficulty,
        )
        try:
            self.scoreboard.save(self.state_path)
        except OSError as exc:  # a full disk must not stop scoring or weight setting
            logger.warning("[step %d] could not persist scoreboard to %s: %s", step, self.state_path, exc)

        logger.info(
            "[step %d] %s (%s) queried=%d committed=%d revealed=%d",
            step, mutated.mutated_name, bench.difficulty, len(uids), len(commits), len(submissions),
        )
        for m in evaluated:
            logger.info(
                "  UID %-4d %-18s payout=%.3f kernel=%s %s",
                m.uid, m.status, m.normalized_weight, m.verification.kernel_checked, "; ".join(m.audit_notes)[:160],
            )

        if self.bridge.can_set_weights():
            weights = self.scoreboard.weights()
            if weights:
                ok, message = self.bridge.set_weights(list(weights.keys()), list(weights.values()))
                logger.info("[step %d] set_weights ok=%s %s | %s", step, ok, message, {u: round(w, 4) for u, w in weights.items()})


def run_local_demo(epochs: int, require_lean: bool) -> None:
    """Rotate through the benchmarks with the real scoring + EMA code (no chain)."""
    configure_stdio()
    status = lean_status()
    if require_lean and not status["available"]:
        raise SystemExit("--require-lean set but no `lean` binary found")
    print(f"[Validator Local Demo] backend={status['backend']} {status['version'] or '(SIMULATION - Lean not installed)'}")
    board = ScoreBoard()
    catalog = load_benchmarks()
    for epoch in range(1, epochs + 1):
        bench = catalog[(epoch - 1) % len(catalog)]
        report = run_simulated_epoch(theorem_id=bench.id, epoch=epoch, scoreboard=board)
        print(f"\nTask {epoch}: {report.mutated_name} [{report.difficulty}] task_id={report.task_id}")
        for m in report.miners:
            print(
                f"  UID {m.uid} | {m.miner_name:20s} | {m.status:18s} | payout={m.normalized_weight:.2f} | "
                f"{m.audit_notes[0] if m.audit_notes else ''}"
            )
    print("\nEMA weight vector that set_weights would submit:")
    for row in board.leaderboard():
        print(f"  UID {row['uid']} {row['name']:20s} weight={float(row['weight']):.4f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the AxiomNet validator")
    parser.add_argument("--netuid", type=int, default=None)
    parser.add_argument("--network", type=str, default="test")
    parser.add_argument("--wallet.name", dest="wallet_name", default="default")
    parser.add_argument("--wallet.hotkey", dest="wallet_hotkey", default="default")
    parser.add_argument("--neuron.sample_size", dest="sample_size", type=int, default=32)
    parser.add_argument("--neuron.timeout", dest="timeout", type=float, default=20.0)
    parser.add_argument("--neuron.epoch_length", dest="epoch_length", type=int, default=12)
    parser.add_argument("--neuron.weights_interval", dest="weights_interval", type=int, default=300)
    parser.add_argument("--neuron.ema_alpha", dest="ema_alpha", type=float, default=0.1)
    parser.add_argument("--neuron.state_dir", dest="state_dir", default="~/.axiomnet")
    parser.add_argument("--allow-simulated-verifier", action="store_true", help="dry runs only; can be gamed")
    parser.add_argument("--local-demo", action="store_true")
    parser.add_argument("--epochs", type=int, default=6, help="tasks to run in --local-demo")
    parser.add_argument("--require-lean", action="store_true", help="fail if Lean is missing (--local-demo)")
    args = parser.parse_args()
    configure_stdio()
    try:
        netuid = require_explicit_netuid(args.netuid, local_demo=args.local_demo)
    except ValueError as exc:
        parser.error(str(exc))

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if args.local_demo:
        run_local_demo(max(1, args.epochs), args.require_lean)
        return

    cfg = NeuronConfig(
        netuid=netuid,
        network=args.network,
        wallet_name=args.wallet_name,
        wallet_hotkey=args.wallet_hotkey,
        sample_size=args.sample_size,
        query_timeout_sec=args.timeout,
        epoch_length_sec=args.epoch_length,
        weights_interval_sec=args.weights_interval,
        ema_alpha=args.ema_alpha,
        state_dir=args.state_dir,
        allow_simulated_verifier=args.allow_simulated_verifier,
    )
    try:
        validator = AxiomNetValidator(cfg)
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    validator.run_loop(validator.step_testnet)


if __name__ == "__main__":
    main()
