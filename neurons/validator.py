"""AxiomNet Validator entrypoint (Bittensor Testnet Dendrite/Subtensor & Local Demo modes)."""

from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.base.neuron import HAS_BITTENSOR, NeuronConfig, bt, require_explicit_netuid
from axiomnet.base.validator import BaseValidatorNeuron
from axiomnet.benchmarks import load_benchmarks
from axiomnet.console import configure_stdio, emit
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.validator.reward import MinerSubmission, score_epoch_submissions
from axiomnet.verifier.mutator import mutate_theorem


class AxiomNetValidator(BaseValidatorNeuron):
    """Validator loop querying Metagraph miners via two-phase Commit-Reveal."""

    def step_testnet(self, step: int) -> None:
        """Query live Bittensor miners, verify Lean proofs, and set drand-timelocked weights."""
        if not HAS_BITTENSOR or not self.bridge.metagraph or not self.bridge.wallet:
            raise RuntimeError("step_testnet requires live bittensor SDK and wallet")
        if self.config.netuid is None:
            raise RuntimeError(
                "step_testnet requires the NetUID assigned at subnet creation. "
                "AxiomNet does not invent a Testnet NetUID."
            )

        dendrite = bt.Dendrite(wallet=self.bridge.wallet)
        catalog = load_benchmarks()
        bench = random.choice(catalog)
        mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=step)
        task_id = f"epoch-{step}-{mutated.signature_hash}"

        axons = self.bridge.metagraph.axons
        # Phase 1: Commit
        commit_syn = FormalTheoremSynapse(
            task_id=task_id,
            theorem_name=mutated.mutated_name,
            lean_statement=mutated.lean_statement,
            difficulty=bench.difficulty,
            phase="commit",
            epoch=step,
        )
        try:
            commit_responses = list(dendrite.query(axons=axons, synapse=commit_syn, timeout=12.0) or [])
            commit_ts_map = {idx: time.time() for idx, _ in enumerate(commit_responses)}

            # Phase 2: Reveal
            reveal_syn = FormalTheoremSynapse(
                task_id=task_id,
                theorem_name=mutated.mutated_name,
                lean_statement=mutated.lean_statement,
                difficulty=bench.difficulty,
                phase="reveal",
                epoch=step,
            )
            reveal_responses = list(dendrite.query(axons=axons, synapse=reveal_syn, timeout=12.0) or [])
        except Exception as exc:
            emit(f"[Epoch {step}] miner query failed: {exc}")
            return

        hotkeys = list(self.bridge.metagraph.hotkeys)
        submissions = []
        for uid, resp in enumerate(reveal_responses):
            if uid >= len(hotkeys):
                break
            commit_resp = commit_responses[uid] if uid < len(commit_responses) else None
            commitment = getattr(commit_resp, "proof_commitment", None) or ""
            proof_code = getattr(resp, "proof_code", None) or ""
            salt = getattr(resp, "salt", None) or ""
            hotkey = hotkeys[uid]
            if proof_code:
                submissions.append(
                    MinerSubmission(
                        uid=uid,
                        miner_name=f"UID-{uid}",
                        miner_hotkey=hotkey,
                        commitment=commitment,
                        commit_timestamp=commit_ts_map.get(uid, time.time()),
                        proof_code=proof_code,
                        salt=salt,
                        strategy=getattr(resp, "search_strategy", None) or "live",
                    )
                )

        if not submissions:
            return

        evaluated = score_epoch_submissions(
            submissions, expected_statement=mutated.lean_statement
        )
        uids = [m.uid for m in evaluated]
        weights = [m.normalized_weight for m in evaluated]
        ok, msg = self.bridge.commit_weights(uids=uids, weights=weights)
        emit(f"[Epoch {step}] drand weight commit={ok}: {msg} | weights={dict(zip(uids, weights))}")


def main() -> None:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Run AxiomNet Validator Neuron")
    parser.add_argument("--netuid", type=int, default=None)
    parser.add_argument("--network", type=str, default="test")
    parser.add_argument("--wallet.name", dest="wallet_name", default="default")
    parser.add_argument("--wallet.hotkey", dest="wallet_hotkey", default="default")
    parser.add_argument("--local-demo", action="store_true")
    args = parser.parse_args()
    try:
        netuid = require_explicit_netuid(args.netuid, local_demo=args.local_demo)
    except ValueError as exc:
        parser.error(str(exc))

    cfg = NeuronConfig(
        netuid=netuid,
        network=args.network,
        wallet_name=args.wallet_name,
        wallet_hotkey=args.wallet_hotkey,
        local_demo=args.local_demo,
    )
    validator = AxiomNetValidator(cfg)

    if args.local_demo:
        report = run_simulated_epoch(theorem_id="erc4626_solvency", epoch=1)
        emit(f"[Validator Local Demo] Theorem={report.mutated_name} | Weights={report.yuma_weights}")
        for m in report.miners:
            emit(
                f"  UID {m.uid} | {m.miner_name:20s} | {m.status:16s} | "
                f"w={m.normalized_weight:.4f} | {'; '.join(m.audit_notes)}"
            )
    else:
        validator.run_loop(validator.step_testnet)


if __name__ == "__main__":
    main()
