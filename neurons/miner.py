"""
AxiomNet miner.

    # live (testnet)
    python neurons/miner.py --netuid <id> --network test --wallet.name <cold> --wallet.hotkey <hot>

    # offline walkthrough of one commit -> reveal round
    python neurons/miner.py --local-demo

NOTE: no ``from __future__ import annotations`` here. bittensor's ``Axon.attach`` inspects
the real annotations of ``forward`` / ``blacklist`` / ``priority``.
"""

import argparse
import asyncio
import hashlib
import logging
import secrets
import sys
import threading
import typing
from collections import OrderedDict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.base.miner import BaseMinerNeuron
from axiomnet.base.neuron import NeuronConfig, require_explicit_netuid
from axiomnet.benchmarks import get_benchmark
from axiomnet.console import configure_stdio
from axiomnet.miner.prover import NeuroSymbolicProver
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.verifier.anti_cheat import compute_commitment, verify_commitment
from axiomnet.verifier.lean_kernel import lean_status, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem

logger = logging.getLogger("axiomnet.miner")
LOCAL_HOTKEY = "5LocalMinerHotkeySim"


class AxiomNetMiner(BaseMinerNeuron):
    """Answers FormalTheoremSynapse challenges with a commitment, then the proof."""

    cache_size = 256

    def __init__(self, config: NeuronConfig) -> None:
        super().__init__(config)
        self.prover = NeuroSymbolicProver()
        self._cache: "OrderedDict[str, typing.Tuple[str, str, str]]" = OrderedDict()
        self._cache_lock = threading.Lock()

    @property
    def hotkey(self) -> str:
        return self.bridge.wallet.hotkey.ss58_address if self.bridge.wallet else LOCAL_HOTKEY

    def _answer_for(self, synapse: FormalTheoremSynapse) -> typing.Tuple[str, str, str]:
        """
        (proof, salt, strategy) for this task. Handlers run in worker threads, so two
        requests for the same task can overlap: the first stored answer always wins, so
        the reveal's salt can never differ from the salt used for the commitment.
        """
        key = hashlib.sha256(f"{synapse.task_id}|{synapse.lean_statement}".encode("utf-8", "replace")).hexdigest()
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is not None:
                self._cache.move_to_end(key)
                return entry
        result = self.prover.solve(synapse.lean_statement, max_compile_ms=synapse.max_compile_ms)
        fresh = (result.proof_code, secrets.token_hex(16), result.strategy)
        with self._cache_lock:
            entry = self._cache.setdefault(key, fresh)
            self._cache.move_to_end(key)
            while len(self._cache) > self.cache_size:
                self._cache.popitem(last=False)
        return entry

    def solve_synapse(self, synapse: FormalTheoremSynapse) -> FormalTheoremSynapse:
        """Synchronous core shared by the Axon handler and the local demo."""
        proof_code, salt, strategy = self._answer_for(synapse)

        synapse.miner_hotkey = self.hotkey
        synapse.search_strategy = strategy
        synapse.proof_commitment = compute_commitment(proof_code, self.hotkey, salt, synapse.task_id)
        if synapse.phase == "reveal":
            synapse.proof_code = proof_code
            synapse.salt = salt
        else:  # never leak the proof during the commit phase
            synapse.proof_code = None
            synapse.salt = None
        return synapse

    async def forward(self, synapse: FormalTheoremSynapse) -> FormalTheoremSynapse:
        # Proof search / Lean runs in a worker thread so the Axon event loop stays responsive.
        return await asyncio.to_thread(self.solve_synapse, synapse)

    async def blacklist(self, synapse: FormalTheoremSynapse) -> typing.Tuple[bool, str]:
        caller = getattr(getattr(synapse, "dendrite", None), "hotkey", None)
        metagraph = self.bridge.metagraph
        if caller is None:
            return True, "request has no caller hotkey"
        if metagraph is None:
            return False, "no metagraph (local mode)"
        hotkeys = list(metagraph.hotkeys)
        if caller not in hotkeys:
            return (not self.config.allow_non_registered), "caller hotkey is not registered"
        uid = hotkeys.index(caller)
        if self.config.force_validator_permit and not bool(metagraph.validator_permit[uid]):
            return True, "caller has no validator permit"
        return False, "ok"

    async def priority(self, synapse: FormalTheoremSynapse) -> float:
        caller = getattr(getattr(synapse, "dendrite", None), "hotkey", None)
        metagraph = self.bridge.metagraph
        if metagraph is None or caller not in list(metagraph.hotkeys):
            return 0.0
        return float(metagraph.S[list(metagraph.hotkeys).index(caller)])


def run_local_demo(miner: AxiomNetMiner, theorem_id: str) -> None:
    """Play one validator round against this miner without any network."""
    configure_stdio()
    bench = get_benchmark(theorem_id)
    mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=1, hotkey_salt=secrets.token_hex(8))
    task_id = f"local-{mutated.signature_hash}"
    backend = lean_status()
    print(f"[Miner Local Demo] verifier backend: {backend['backend']} {backend['version'] or '(Lean not installed: SIMULATION)'}")
    print(f"[Miner Local Demo] challenge `{mutated.mutated_name}` ({bench.title}), task_id={task_id}\n")

    commit = miner.solve_synapse(FormalTheoremSynapse(
        task_id=task_id, theorem_name=mutated.mutated_name, lean_statement=mutated.lean_statement, phase="commit",
    ))
    print(f"Phase 1 COMMIT  -> commitment={commit.proof_commitment}  (proof withheld: {commit.proof_code is None})")

    reveal = miner.solve_synapse(FormalTheoremSynapse(
        task_id=task_id, theorem_name=mutated.mutated_name, lean_statement=mutated.lean_statement, phase="reveal",
    ))
    bound = verify_commitment(commit.proof_commitment, reveal.proof_code or "", miner.hotkey, reveal.salt or "", task_id)
    print(f"Phase 2 REVEAL  -> salt={reveal.salt}  strategy={reveal.search_strategy}")
    print(f"                   reveal matches commitment: {bound}\n")
    print(reveal.proof_code)

    ver = verify_lean_submission(reveal.proof_code or "", expected_statement=mutated.lean_statement)
    print(
        f"\nValidator check: valid={ver.valid} kernel_checked={ver.kernel_checked} backend={ver.backend} "
        f"axioms={ver.axioms_used} compile_ms={ver.compile_ms}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the AxiomNet miner")
    parser.add_argument("--netuid", type=int, default=None)
    parser.add_argument("--network", type=str, default="test")
    parser.add_argument("--wallet.name", dest="wallet_name", default="default")
    parser.add_argument("--wallet.hotkey", dest="wallet_hotkey", default="default")
    parser.add_argument("--axon.port", dest="axon_port", type=int, default=8091)
    parser.add_argument("--axon.external_ip", dest="axon_external_ip", default=None)
    parser.add_argument("--axon.external_port", dest="axon_external_port", type=int, default=None)
    parser.add_argument("--blacklist.allow_non_registered", dest="allow_non_registered", action="store_true")
    parser.add_argument("--blacklist.no_force_validator_permit", dest="force_validator_permit", action="store_false")
    parser.add_argument("--local-demo", action="store_true")
    parser.add_argument("--theorem", default="erc4626_solvency", help="benchmark id for --local-demo")
    args = parser.parse_args()
    configure_stdio()
    try:
        netuid = require_explicit_netuid(args.netuid, local_demo=args.local_demo)
    except ValueError as exc:
        parser.error(str(exc))

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = NeuronConfig(
        netuid=netuid,
        network=args.network,
        wallet_name=args.wallet_name,
        wallet_hotkey=args.wallet_hotkey,
        axon_port=args.axon_port,
        axon_external_ip=args.axon_external_ip,
        axon_external_port=args.axon_external_port,
        local_demo=args.local_demo,
        allow_non_registered=args.allow_non_registered,
        force_validator_permit=args.force_validator_permit,
    )
    try:
        miner = AxiomNetMiner(cfg)
    except (RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.local_demo:
        run_local_demo(miner, args.theorem)
    else:
        miner.serve(miner.forward, blacklist_fn=miner.blacklist, priority_fn=miner.priority)


if __name__ == "__main__":
    main()
