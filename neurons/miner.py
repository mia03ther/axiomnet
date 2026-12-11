"""AxiomNet Miner entrypoint (Bittensor Testnet Axon & Local Demo modes)."""

from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.base.miner import BaseMinerNeuron
from axiomnet.base.neuron import NeuronConfig
from axiomnet.benchmarks import get_benchmark
from axiomnet.miner.prover import NeuroSymbolicProver
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.verifier.anti_cheat import compute_commitment


class AxiomNetMiner(BaseMinerNeuron):
    """Axon handler answering Validator FormalTheoremSynapse challenges."""

    def __init__(self, config: NeuronConfig) -> None:
        super().__init__(config)
        self.prover = NeuroSymbolicProver()
        self._cache: dict[str, tuple[str, str]] = {}

    def forward(self, synapse: FormalTheoremSynapse) -> FormalTheoremSynapse:
        """Solve incoming theorem and return either Commit hash or full Reveal proof."""
        hotkey = (
            self.bridge.wallet.hotkey.ss58_address
            if self.bridge.wallet
            else "5LocalMinerHotkeySim"
        )
        if synapse.task_id not in self._cache:
            res = self.prover.solve(
                synapse.lean_statement, max_compile_ms=synapse.max_compile_ms
            )
            salt = secrets.token_hex(8)
            self._cache[synapse.task_id] = (res.proof_code, salt)
            synapse.search_strategy = res.strategy

        proof_code, salt = self._cache[synapse.task_id]
        synapse.miner_hotkey = hotkey
        synapse.proof_commitment = compute_commitment(proof_code, hotkey, salt)

        if synapse.phase == "reveal":
            synapse.proof_code = proof_code
            synapse.salt = salt

        return synapse


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AxiomNet Miner Neuron")
    parser.add_argument("--netuid", type=int, default=1)
    parser.add_argument("--network", type=str, default="test")
    parser.add_argument("--wallet.name", dest="wallet_name", default="default")
    parser.add_argument("--wallet.hotkey", dest="wallet_hotkey", default="default")
    parser.add_argument("--axon.port", dest="axon_port", type=int, default=8091)
    parser.add_argument("--local-demo", action="store_true")
    args = parser.parse_args()

    cfg = NeuronConfig(
        netuid=args.netuid,
        network=args.network,
        wallet_name=args.wallet_name,
        wallet_hotkey=args.wallet_hotkey,
        axon_port=args.axon_port,
        local_demo=args.local_demo,
    )
    miner = AxiomNetMiner(cfg)

    if args.local_demo:
        bench = get_benchmark("erc4626_solvency")
        syn = FormalTheoremSynapse(
            task_id="demo-task-1",
            theorem_name=bench.id,
            lean_statement=bench.lean_statement,
            phase="reveal",
        )
        out = miner.forward(syn)
        print(f"[Miner Local Demo] Strategy={out.search_strategy}")
        print(f"[Miner Local Demo] Commitment={out.proof_commitment}")
        print(out.proof_code)
    else:
        miner.serve(miner.forward)


if __name__ == "__main__":
    main()
