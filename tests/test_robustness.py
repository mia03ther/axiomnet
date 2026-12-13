"""Regression tests for simulation honesty, offline UI, NetUID handling and Windows-safe output."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axiomnet.api import service
from axiomnet.base.neuron import NeuronConfig, require_explicit_netuid
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.console import encode_for_stdio
from axiomnet.miner.prover import NeuroSymbolicProver, build_adversarial_persona_proof
from axiomnet.protocol import FormalTheoremSynapse
from axiomnet.verifier.anti_cheat import sanitize_lean_submission, verify_commitment
from axiomnet.verifier.lean_kernel import verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem
from axiomnet.verifier.solidity_extractor import extract_and_certify_solidity

ROOT = Path(__file__).resolve().parent.parent

def _bash_executable() -> str:
    """Return a bash that can run .sh files.

    On Windows, `bash` on PATH is often the WSL launcher, which fails when no
    Linux distribution is installed and also drops backslashes from the script
    path. Prefer Git for Windows bash, and skip only when no usable bash exists.
    """
    if os.name != "nt":
        return "bash"
    roots = [
        os.environ.get("PROGRAMFILES", r"C:\Program Files"),
        os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
        os.environ.get("LOCALAPPDATA", ""),
    ]
    candidates = []
    for root in roots:
        if not root:
            continue
        base = Path(root)
        candidates.extend(
            [
                base / "Git" / "bin" / "bash.exe",
                base / "Git" / "usr" / "bin" / "bash.exe",
                base / "Programs" / "Git" / "bin" / "bash.exe",
            ]
        )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("bash")
    if found:
        lowered = found.lower()
        if "system32" not in lowered and "windowsapps" not in lowered:
            return found
    pytest.skip("no bash that can run shell scripts is available")


def _bash_script(script: Path) -> str:
    return script.as_posix()



def _miner_cls():
    path = ROOT / "neurons" / "miner.py"
    spec = importlib.util.spec_from_file_location("axiomnet_miner_entry", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.AxiomNetMiner


def test_simulation_does_not_pretend_to_be_a_kernel() -> None:
    bench = get_benchmark("erc4626_solvency")
    result = verify_lean_submission(
        bench.reference_proof,
        expected_statement=bench.lean_statement,
        prefer_cli=False,
    )
    assert result.valid is True
    assert result.backend == "deterministic_sim"
    assert result.kernel_checked is False
    assert result.assurance == "deterministic_simulation"
    assert result.axioms_used == []
    assert "not" in result.note.lower() or "did not" in result.note.lower()
    assert "kernel" in result.note.lower()


def test_require_lean_flag_still_allows_explicit_simulation(monkeypatch) -> None:
    monkeypatch.setenv("AXIOMNET_REQUIRE_LEAN_CLI", "1")
    bench = get_benchmark("erc4626_solvency")
    simulated = verify_lean_submission(
        bench.reference_proof,
        expected_statement=bench.lean_statement,
        prefer_cli=False,
    )
    assert simulated.backend == "deterministic_sim"
    assert simulated.kernel_checked is False


def test_simulation_rejects_tampered_goal_and_renamed_theorem() -> None:
    bench = get_benchmark("erc4626_solvency")
    tampered = bench.reference_proof.replace(
        "total_assets - amount + amount = total_assets",
        "total_assets - amount + amount = user_bal",
        1,
    )
    bad_goal = verify_lean_submission(
        tampered,
        expected_statement=bench.lean_statement,
        prefer_cli=False,
    )
    assert bad_goal.valid is False
    assert bad_goal.kernel_checked is False

    renamed = bench.reference_proof.replace("erc4626_withdraw_solvency", "other_name", 1)
    bad_name = verify_lean_submission(
        renamed,
        expected_statement=bench.lean_statement,
        prefer_cli=False,
    )
    assert bad_name.valid is False


def test_copycat_still_matches_statement_after_variable_rename() -> None:
    bench = get_benchmark("erc4626_solvency")
    mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=2, hotkey_salt="axiomnet-val-0")
    honest = NeuroSymbolicProver().solve(mutated.lean_statement, max_compile_ms=10000)
    copycat = build_adversarial_persona_proof("ast_copycat", mutated.lean_statement, honest.proof_code)
    result = verify_lean_submission(
        copycat,
        expected_statement=mutated.lean_statement,
        prefer_cli=False,
    )
    assert result.valid is True


def test_nested_comment_does_not_hide_or_false_flag_sorry() -> None:
    nested = "theorem t : 1 = 1 := by\n  /-\n  /-\n  sorry\n  -/\n  -/\n  rfl"
    assert sanitize_lean_submission(nested).passed
    unclosed = "theorem t : False := by\n  trivial\n  /-\n  sorry"
    assert not sanitize_lean_submission(unclosed).passed


def test_every_benchmark_mutation_keeps_balanced_epoch_guard() -> None:
    for bench in load_benchmarks():
        mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=4)
        assert "h_epoch_guard" in mutated.lean_statement
        assert mutated.lean_statement.count("(") == mutated.lean_statement.count(")")


def test_health_and_control_room_are_honest_and_offline() -> None:
    health = service.health()
    assert health["testnet_netuid"] is None or os.getenv("AXIOMNET_NETUID")
    if health["verification_backend"] == "deterministic_sim":
        assert health["kernel_checked"] is False
        assert "not a Lean kernel check" in health["verification_note"]
    else:
        assert health["kernel_checked"] is True
        assert health["verification_backend"] == "lean4_cli"

    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "cdn.tailwindcss.com" not in html
    assert "<style>" in html and ".hidden" in html  # styles ship inside the page: works offline


def test_fastapi_serves_the_offline_page() -> None:
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from axiomnet.api.server import app

    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200
    assert page.headers.get("cache-control") == "no-store"
    assert "cdn.tailwindcss.com" not in page.text
    health = client.get("/api/health").json()
    assert health["testnet_netuid"] is None or os.getenv("AXIOMNET_NETUID")
    assert client.post("/api/verify", json={"proof_code": ""}).status_code == 422  # bounded inputs


def test_blank_solidity_is_not_certified() -> None:
    blank = extract_and_certify_solidity("   ")
    assert blank["verdict"] == "UNSUPPORTED_PATTERN"
    assert blank["certificate_id"] is None
    assert blank["verification"]["kernel_checked"] is False
    fragment = extract_and_certify_solidity("uint256 x = 1;")
    assert fragment["verdict"] == "UNSUPPORTED_PATTERN"
    assert fragment["contract_name"] == ""


def test_live_mode_refuses_missing_netuid() -> None:
    try:
        require_explicit_netuid(None, local_demo=False)
        raise AssertionError("missing netuid was accepted")
    except ValueError as exc:
        assert "does not invent" in str(exc)
    assert require_explicit_netuid(None, local_demo=True) is None
    assert require_explicit_netuid(7, local_demo=False) == 7

    proc = subprocess.run(
        [sys.executable, "neurons/miner.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "does not invent" in proc.stderr


def test_deploy_script_dry_run_never_invents_netuid() -> None:
    script = ROOT / "scripts" / "deploy_testnet.sh"
    env = os.environ.copy()
    env["DRY_RUN"] = "1"
    env["NETUID"] = ""
    missing = subprocess.run(
        [_bash_executable(), _bash_script(script)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert missing.returncode == 0
    assert "does not invent" in missing.stdout
    assert "No NETUID" in missing.stdout

    env["NETUID"] = "abc"
    rejected = subprocess.run(
        [_bash_executable(), _bash_script(script)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert rejected.returncode != 0
    assert "does not invent" in rejected.stderr

    env["NETUID"] = "08"
    accepted = subprocess.run(
        [_bash_executable(), _bash_script(script)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert accepted.returncode == 0
    assert "netuid 8" in accepted.stdout
    assert "--netuid 8" in accepted.stdout


def test_miner_reveal_keeps_strategy_and_separates_statements() -> None:
    miner = _miner_cls()(NeuronConfig(local_demo=True, netuid=None))
    forward = miner.solve_synapse  # synchronous core of the async Axon handler
    bench = get_benchmark("erc20_supply_conservation")
    commit = FormalTheoremSynapse(
        task_id="task-shared",
        theorem_name=bench.id,
        lean_statement=bench.lean_statement,
        phase="commit",
        max_compile_ms=10000,
    )
    committed = forward(commit)
    assert committed.proof_code is None
    assert committed.proof_commitment
    assert committed.search_strategy

    revealed = forward(
        FormalTheoremSynapse(
            task_id="task-shared",
            theorem_name=bench.id,
            lean_statement=bench.lean_statement,
            phase="reveal",
            max_compile_ms=10000,
        )
    )
    assert revealed.search_strategy == committed.search_strategy
    assert revealed.proof_code
    assert verify_commitment(
        committed.proof_commitment or "",
        revealed.proof_code or "",
        revealed.miner_hotkey or "",
        revealed.salt or "",
        task_id="task-shared",
    )

    other = forward(
        FormalTheoremSynapse(
            task_id="task-shared",
            theorem_name="other",
            lean_statement="theorem other_goal : True := by\n  sorry",
            phase="reveal",
            max_compile_ms=10000,
        )
    )
    assert other.proof_code != revealed.proof_code


def test_stdio_encoding_survives_cp1252() -> None:
    encoded = encode_for_stdio("Lean uses ¬ ∀ ≠", "cp1252")
    assert "Lean uses" in encoded
    encoded.encode("cp1252")
    assert encode_for_stdio("Lean uses ¬ ∀ ≠", "utf-8") == "Lean uses ¬ ∀ ≠"

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "cp1252"
    env["PYTHONUTF8"] = "0"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "from axiomnet.console import emit; emit('proof uses ¬ and ≠')",
        ],
        cwd=ROOT,
        capture_output=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0
