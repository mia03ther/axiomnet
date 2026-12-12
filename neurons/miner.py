"""AxiomNet Miner entrypoint (Bittensor Testnet Axon & Local Demo modes)."""

from __future__ import annotations

import argparse
import hashlib
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.base.miner import BaseMinerNeuron
from axiomnet.base.neuron import NeuronConfig, require_explicit_netuid
from axiomnet.benchmarks import get_benchmark
from axiomnet.console import configure_stdio, emit
from axiomnet.miner.prover import NeuroSymbolicProver
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.verifier.anti_cheat import compute_commitment


class AxiomNetMiner(BaseMinerNeuron):
    """Axon handler answering Validator FormalTheoremSynapse challenges."""

    def __init__(self, config: NeuronConfig) -> None:
        super().__init__(config)
        self.prover = NeuroSymbolicProver()
        self._cache: dict[str, tuple[str, str, str]] = {}

    def forward(self, synapse: FormalTheoremSynapse) -> FormalTheoremSynapse:
        """Solve incoming theorem and return either Commit hash or full Reveal proof."""
        hotkey = (
            self.bridge.wallet.hotkey.ss58_address
            if self.bridge.wallet
            else "5LocalMinerHotkeySim"
        )
        statement_hash = hashlib.sha256(synapse.lean_statement.encode("utf-8")).hexdigest()
        cache_key = f"{synapse.task_id}:{statement_hash}"
        if cache_key not in self._cache:
            res = self.prover.solve(
                synapse.lean_statement, max_compile_ms=synapse.max_compile_ms
            )
            salt = secrets.token_hex(8)
            self._cache[cache_key] = (res.proof_code, salt, res.strategy)

        proof_code, salt, strategy = self._cache[cache_key]
        synapse.miner_hotkey = hotkey
        synapse.search_strategy = strategy
        synapse.proof_commitment = compute_commitment(proof_code, hotkey, salt)

        if synapse.phase == "reveal":
            synapse.proof_code = proof_code
            synapse.salt = salt

        return synapse


def main() -> None:
    configure_stdio()
    parser = argparse.ArgumentParser(description="Run AxiomNet Miner Neuron")
    parser.add_argument("--netuid", type=int, default=None)
    parser.add_argument("--network", type=str, default="test")
    parser.add_argument("--wallet.name", dest="wallet_name", default="default")
    parser.add_argument("--wallet.hotkey", dest="wallet_hotkey", default="default")
    parser.add_argument("--axon.port", dest="axon_port", type=int, default=8091)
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
        emit(f"[Miner Local Demo] Strategy={out.search_strategy}")
        emit(f"[Miner Local Demo] Commitment={out.proof_commitment}")
        emit(out.proof_code or "")
    else:
        miner.serve(miner.forward)


if __name__ == "__main__":
    main()
