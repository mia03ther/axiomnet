"""
Miner/validator neuron logic without the Bittensor SDK.

* the miner handlers have the exact signatures bittensor's ``Axon.attach`` checks;
* the live validator step runs end-to-end over a fake dendrite/metagraph/chain:
  commit -> reveal -> score -> EMA -> set_weights;
* protocol import survives an SDK without ``Synapse`` (bittensor>=11).
"""

import importlib.util
import inspect
import os
import subprocess
import sys
import typing
from pathlib import Path
from types import SimpleNamespace
from typing import List

import pytest

from axiomnet.base.neuron import NeuronConfig, normalize_extrinsic_result
from axiomnet.benchmarks import load_benchmarks
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.validator.scoreboard import ScoreBoard
from axiomnet.verifier.anti_cheat import verify_commitment

ROOT = Path(__file__).resolve().parent.parent


def _load_script(name: str):
    spec = importlib.util.spec_from_file_location(f"axiomnet_script_{name}", ROOT / "neurons" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


miner_mod = _load_script("miner")
validator_mod = _load_script("validator")


def _local_miner():
    return miner_mod.AxiomNetMiner(NeuronConfig(local_demo=True))


def test_miner_handlers_match_axon_attach_signatures() -> None:
    miner = _local_miner()
    fwd = inspect.signature(miner.forward)
    param = next(iter(fwd.parameters.values()))
    assert param.name == "synapse"
    assert param.annotation is FormalTheoremSynapse  # a real class, not a string annotation
    expected = [inspect.Parameter("synapse", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=FormalTheoremSynapse)]
    assert inspect.signature(miner.blacklist) == inspect.Signature(expected, return_annotation=typing.Tuple[bool, str])
    assert inspect.signature(miner.priority) == inspect.Signature(expected, return_annotation=float)


def test_miner_commit_hides_proof_and_reveal_matches() -> None:
    miner = _local_miner()
    bench = load_benchmarks()[0]
    args = dict(task_id="t-1", theorem_name=bench.id, lean_statement=bench.lean_statement)
    commit = miner.solve_synapse(FormalTheoremSynapse(phase="commit", **args))
    assert commit.proof_commitment and commit.proof_code is None and commit.salt is None
    reveal = miner.solve_synapse(FormalTheoremSynapse(phase="reveal", **args))
    assert verify_commitment(commit.proof_commitment, reveal.proof_code, miner.hotkey, reveal.salt, "t-1")


def test_miner_blacklist_and_priority() -> None:
    import asyncio

    miner = _local_miner()
    miner.bridge.metagraph = SimpleNamespace(hotkeys=["val", "nopermit"], validator_permit=[True, False], S=[42.0, 1.0])

    def call(fn, hotkey):
        syn = FormalTheoremSynapse()
        syn.dendrite = SimpleNamespace(hotkey=hotkey)
        return asyncio.run(fn(syn))

    assert call(miner.blacklist, "val")[0] is False
    assert call(miner.blacklist, "nopermit")[0] is True
    assert call(miner.blacklist, "stranger")[0] is True
    assert call(miner.priority, "val") == 42.0


def test_normalize_extrinsic_result_handles_sdk_v9_and_v10() -> None:
    assert normalize_extrinsic_result((True, "ok")) == (True, "ok")
    assert normalize_extrinsic_result(SimpleNamespace(success=False, message="too fast")) == (False, "too fast")
    assert normalize_extrinsic_result(True) == (True, "")


class _FakeDendrite:
    def __init__(self, handlers):
        self.handlers = handlers
        self.calls: List[dict] = []

    def query(self, axons, synapse, timeout, deserialize=True):
        self.calls.append({"phase": synapse.phase, "uids": [a.uid for a in axons], "deserialize": deserialize})
        out = []
        for axon in axons:
            resp = self.handlers[axon.uid](synapse.model_copy(deep=True))
            resp.dendrite = SimpleNamespace(process_time=0.5 + axon.uid / 10, status_code=200)
            out.append(resp)
        return out


class _FakeBridge:
    def __init__(self, hotkeys):
        self.metagraph = SimpleNamespace(hotkeys=hotkeys, axons=[SimpleNamespace(uid=i, is_serving=True) for i in range(len(hotkeys))])
        self.wallet = SimpleNamespace(hotkey=SimpleNamespace(ss58_address=hotkeys[0]))
        self.uid = 0
        self.weights = None

    def can_set_weights(self):
        return True

    def set_weights(self, uids, weights):
        self.weights = dict(zip(uids, weights))
        return True, "ok"

    def sync_metagraph(self):
        pass


def _miner_with_hotkey(hotkey: str):
    miner = _local_miner()
    miner.bridge.wallet = SimpleNamespace(hotkey=SimpleNamespace(ss58_address=hotkey))
    return miner


def _validator(tmp_path: Path, handlers, hotkeys, dendrite_cls=_FakeDendrite):
    validator = validator_mod.AxiomNetValidator.__new__(validator_mod.AxiomNetValidator)
    validator.config = NeuronConfig(netuid=1, sample_size=8, state_dir=str(tmp_path))
    validator.bridge = _FakeBridge(hotkeys)
    validator.dendrite = dendrite_cls(handlers)
    validator.catalog = load_benchmarks()[:1]
    validator.state_path = tmp_path / "scoreboard.json"
    validator.scoreboard = ScoreBoard(alpha=0.5)
    return validator


def test_live_validator_step_with_fake_chain(tmp_path: Path) -> None:
    honest = _miner_with_hotkey("5Honest")
    cheater = _miner_with_hotkey("5Cheater")
    cheater.prover.solve = lambda stmt, **kw: SimpleNamespace(proof_code=stmt, strategy="sorry")  # submits `sorry`

    def silent(syn):
        return syn  # never commits

    validator = _validator(
        tmp_path,
        {1: honest.solve_synapse, 2: cheater.solve_synapse, 3: silent},
        ["5Validator", "5Honest", "5Cheater", "5Silent"],
    )

    validator.step_testnet(1)

    phases = [(c["phase"], sorted(c["uids"]), c["deserialize"]) for c in validator.dendrite.calls]
    assert phases[0] == ("commit", [1, 2, 3], False)  # validator never queries itself
    assert phases[1] == ("reveal", [1, 2], False)  # only miners that committed get the reveal
    assert validator.bridge.weights == {1: 1.0}
    assert validator.state_path.exists()


def test_hostile_miner_cannot_break_the_task_for_others(tmp_path: Path) -> None:
    honest = _miner_with_hotkey("5Honest")

    def hostile(syn):
        syn.proof_commitment = "é" * 64  # used to crash hmac.compare_digest -> whole step lost
        if syn.phase == "reveal":
            syn.proof_code = "theorem x : True := by\n  trivial" + "\n  skip" * 5000
            syn.salt = "\ud800"
        return syn

    validator = _validator(tmp_path, {1: honest.solve_synapse, 2: hostile}, ["5Validator", "5Honest", "5Hostile"])
    validator.step_testnet(1)
    assert validator.bridge.weights == {1: 1.0}
    assert validator.scoreboard.scores[2] == 0.0


class _RevealOutageDendrite(_FakeDendrite):
    def query(self, axons, synapse, timeout, deserialize=True):
        if synapse.phase == "reveal":
            raise ConnectionError("validator lost its network")
        return super().query(axons, synapse, timeout, deserialize)


def test_validator_outage_during_reveal_does_not_punish_miners(tmp_path: Path) -> None:
    honest = _miner_with_hotkey("5Honest")
    validator = _validator(tmp_path, {1: honest.solve_synapse}, ["5Validator", "5Honest"], _RevealOutageDendrite)
    validator.scoreboard.update({1: 1.0}, queried_uids=[1], hotkeys={1: "5Honest"})
    before = dict(validator.scoreboard.scores)
    validator.step_testnet(2)  # must not raise
    assert validator.scoreboard.scores == before  # the task is skipped, not scored 0 for everyone
    assert validator.scoreboard.tasks_seen == 1


def test_scoreboard_write_failure_does_not_block_weights(tmp_path: Path) -> None:
    honest = _miner_with_hotkey("5Honest")
    validator = _validator(tmp_path, {1: honest.solve_synapse}, ["5Validator", "5Honest"])
    blocker = tmp_path / "blocked"
    blocker.mkdir()
    validator.state_path = blocker  # replacing a directory with a file fails like a full/locked disk
    validator.step_testnet(1)
    assert validator.bridge.weights == {1: 1.0}


def test_latency_used_for_ordering_is_never_nan_or_negative() -> None:
    resp = SimpleNamespace(dendrite=SimpleNamespace(process_time=float("nan")))
    assert validator_mod._latency(resp, 20.0) == 20.0
    resp.dendrite.process_time = -1.0
    assert validator_mod._latency(resp, 20.0) == 20.0
    resp.dendrite.process_time = "0.7"
    assert validator_mod._latency(resp, 20.0) == 0.7


def test_concurrent_requests_for_one_task_share_one_salt() -> None:
    import threading
    import time

    miner = _local_miner()

    def slow_solve(statement, **kwargs):
        time.sleep(0.2)  # both handler threads are inside the prover at the same time
        return SimpleNamespace(proof_code="theorem t : True := by\n  trivial", strategy="stub")

    miner.prover.solve = slow_solve
    args = dict(task_id="t-race", theorem_name="t", lean_statement="theorem t : True := by\n  sorry")
    results = {}

    def handle(phase):
        results[phase] = miner.solve_synapse(FormalTheoremSynapse(phase=phase, **args))

    threads = [threading.Thread(target=handle, args=(phase,)) for phase in ("commit", "reveal")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    commit, reveal = results["commit"], results["reveal"]
    assert verify_commitment(commit.proof_commitment, reveal.proof_code, miner.hotkey, reveal.salt, "t-race")


def test_bridge_reports_set_weights_rpc_errors_instead_of_raising() -> None:
    from axiomnet.base.neuron import BittensorBridge

    class _BrokenSubtensor:
        def set_weights(self, **kwargs):
            raise ConnectionError("rpc endpoint down")

    bridge = BittensorBridge.__new__(BittensorBridge)
    bridge.config = NeuronConfig(netuid=1)
    bridge.wallet, bridge.metagraph, bridge.uid, bridge._last_weights_ts = object(), None, 0, 0.0
    bridge.subtensor = _BrokenSubtensor()
    ok, message = bridge.set_weights([1], [1.0])
    assert ok is False and "rpc endpoint down" in message
    assert bridge._last_weights_ts == 0.0  # retried on the next step


def test_protocol_import_survives_sdk_without_synapse(tmp_path: Path) -> None:
    fake = tmp_path / "bittensor"
    fake.mkdir()
    (fake / "__init__.py").write_text("__version__ = '11.0.0'\n", encoding="utf-8")
    code = "import axiomnet.protocol as p, axiomnet.base.neuron as n; print(p.BITTENSOR_AVAILABLE, n.HAS_BITTENSOR)"
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, timeout=60,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(tmp_path), str(ROOT)])},
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "False False"


@pytest.mark.parametrize("script", ["miner", "validator"])
def test_live_mode_requires_netuid_or_sdk(script: str) -> None:
    proc = subprocess.run(
        [sys.executable, str(ROOT / "neurons" / f"{script}.py")], capture_output=True, text=True, cwd=ROOT, timeout=60,
    )
    assert proc.returncode != 0
    assert "SDK" in proc.stderr or "netuid" in proc.stderr
