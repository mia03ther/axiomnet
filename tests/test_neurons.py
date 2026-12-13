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


def test_live_validator_step_with_fake_chain(tmp_path: Path) -> None:
    honest = _local_miner()
    honest.bridge.wallet = SimpleNamespace(hotkey=SimpleNamespace(ss58_address="5Honest"))
    cheater = _local_miner()
    cheater.prover.solve = lambda stmt, **kw: SimpleNamespace(proof_code=stmt, strategy="sorry")  # submits `sorry`
    cheater.bridge.wallet = SimpleNamespace(hotkey=SimpleNamespace(ss58_address="5Cheater"))

    def silent(syn):
        return syn  # never commits

    validator = validator_mod.AxiomNetValidator.__new__(validator_mod.AxiomNetValidator)
    validator.config = NeuronConfig(netuid=1, sample_size=8, state_dir=str(tmp_path))
    validator.bridge = _FakeBridge(["5Validator", "5Honest", "5Cheater", "5Silent"])
    validator.dendrite = _FakeDendrite({1: honest.solve_synapse, 2: cheater.solve_synapse, 3: silent})
    validator.catalog = load_benchmarks()[:1]
    validator.state_path = tmp_path / "scoreboard.json"
    validator.scoreboard = ScoreBoard(alpha=0.5)

    validator.step_testnet(1)

    phases = [(c["phase"], sorted(c["uids"]), c["deserialize"]) for c in validator.dendrite.calls]
    assert phases[0] == ("commit", [1, 2, 3], False)  # validator never queries itself
    assert phases[1] == ("reveal", [1, 2], False)  # only miners that committed get the reveal
    assert validator.bridge.weights == {1: 1.0}
    assert validator.state_path.exists()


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
