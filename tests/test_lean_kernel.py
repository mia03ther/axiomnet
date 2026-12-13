"""
Lean CLI integration path, exercised with a fake `lean` executable.

The fake prints exactly what real Lean prints for each scenario, so these tests pin down
the fail-closed behaviour (missing audit, spoofed audit, forbidden axioms, timeouts) and
that the validator compiles *its own* statement. The real kernel is exercised in CI by
`scripts/verify_benchmarks.py --require-lean` and the AXIOMNET_REQUIRE_LEAN_CLI=1 job.
"""

import os
import stat
import sys
import textwrap
import time
from pathlib import Path

import pytest

from axiomnet.benchmarks import get_benchmark
from axiomnet.verifier.anti_cheat import MAX_PROOF_CHARS
from axiomnet.verifier.lean_kernel import clear_verification_cache, lean_status, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem

pytestmark = pytest.mark.skipif(os.name == "nt", reason="fake lean uses a POSIX shebang")

FAKE_LEAN = textwrap.dedent(
    f"""\
    #!{sys.executable}
    import os, re, shutil, subprocess, sys, time
    args = sys.argv[1:]
    if "--version" in args:
        print("Lean (version 4.36.0, x86_64-unknown-linux-gnu, commit fake, Release)")
        sys.exit(0)
    path = args[-1]
    src = open(path, encoding="utf-8").read()
    if os.environ.get("FAKE_LEAN_CAPTURE"):
        shutil.copy(path, os.environ["FAKE_LEAN_CAPTURE"])
    name = re.search(r"#print axioms (\\S+)\\s*$", src).group(1)
    if "FAKE_COMPILE_ERROR" in src:
        print(f"{{path}}:3:2: error: unknown identifier 'FAKE_COMPILE_ERROR'")
        sys.exit(1)
    if "FAKE_SILENT" in src:
        sys.exit(0)
    if "FAKE_SLOW" in src:
        time.sleep(3)
    if "FAKE_FORK" in src:
        # Like the elan proxy on Windows: the real work happens in a child process that
        # also holds our stdout/stderr pipes.
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        with open(os.environ["FAKE_LEAN_PIDFILE"], "w") as fh:
            fh.write(str(child.pid))
        time.sleep(60)
    if "FAKE_STDERR_SPOOF" in src:
        # Code run during elaboration (e.g. dbgTrace under native_decide) can only write
        # to stderr; Lean's own audit on stdout lists the forbidden axiom.
        print(f"'{{name}}' depends on axioms: [Lean.ofReduceBool]")
        print(f"[dbgTrace] '{{name}}' does not depend on any axioms", file=sys.stderr)
        sys.exit(0)
    if "FAKE_STDERR_ONLY" in src:
        print(f"'{{name}}' does not depend on any axioms", file=sys.stderr)
        sys.exit(0)
    if "FAKE_PANIC" in src:
        print("PANIC at Lean.Expr.bindingBody! Lean.Expr:1234:23: binding expected", file=sys.stderr)
        print(f"'{{name}}' does not depend on any axioms")
        sys.exit(0)
    if "FAKE_NATIVE" in src:
        print(f"'{{name}}' depends on axioms: [Lean.ofReduceBool, propext]")
        sys.exit(0)
    if "FAKE_SORRY" in src:
        print(f"{{path}}:2:8: warning: declaration uses 'sorry'")
        print(f"'{{name}}' depends on axioms: [sorryAx]")
        sys.exit(0)
    if "FAKE_SPOOF" in src:
        print(f"'{{name}}' does not depend on any axioms")
        print(f"'{{name}}' depends on axioms: [sorryAx]")
        sys.exit(0)
    if "FAKE_NO_AXIOMS" in src:
        print(f"'{{name}}' does not depend on any axioms")
        sys.exit(0)
    print(f"'{{name}}' depends on axioms: [propext,\\n Classical.choice]")
    """
)


@pytest.fixture()
def fake_lean(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    exe = tmp_path / "lean"
    exe.write_text(FAKE_LEAN, encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("AXIOMNET_LEAN_BIN", str(exe))
    monkeypatch.delenv("AXIOMNET_REQUIRE_LEAN_CLI", raising=False)
    clear_verification_cache()
    return exe


def _challenge():
    bench = get_benchmark("erc4626_solvency")
    return mutate_theorem(bench.id, bench.lean_statement, epoch=4).lean_statement


def _proof(challenge: str, body: str) -> str:
    return challenge.split(":= by")[0] + f":= by\n  {body}"


def test_valid_proof_is_kernel_checked(fake_lean: Path) -> None:
    challenge = _challenge()
    res = verify_lean_submission(_proof(challenge, "constructor <;> omega"), challenge)
    assert res.valid and res.kernel_checked and res.backend == "lean4_cli"
    assert res.axioms_used == ["propext", "Classical.choice"]
    assert res.lean_version and "4.36.0" in res.lean_version
    assert lean_status()["matches_pin"]


@pytest.mark.parametrize(
    "marker, kind",
    [
        ("FAKE_COMPILE_ERROR", "compile"),
        ("FAKE_SILENT", "audit"),  # e.g. output cut short: no audit line -> reject
        ("FAKE_NATIVE", "axiom"),
        ("FAKE_SORRY", "axiom"),
        ("FAKE_SPOOF", "axiom"),  # an earlier fake "no axioms" line must not win
        ("FAKE_STDERR_SPOOF", "axiom"),  # a later fake line on stderr must not win either
        ("FAKE_STDERR_ONLY", "audit"),  # stderr is never accepted as the audit
        ("FAKE_PANIC", "compile"),  # a runtime panic while checking = reject
    ],
)
def test_kernel_failures_fail_closed(fake_lean: Path, marker: str, kind: str) -> None:
    challenge = _challenge()
    res = verify_lean_submission(_proof(challenge, f"exact {marker}"), challenge)
    assert not res.valid and not res.kernel_checked
    assert res.failure_kind == kind


def test_no_axioms_is_accepted(fake_lean: Path) -> None:
    challenge = _challenge()
    res = verify_lean_submission(_proof(challenge, "exact FAKE_NO_AXIOMS"), challenge)
    assert res.valid and res.axioms_used == []


def test_timeout_is_rejected(fake_lean: Path) -> None:
    challenge = _challenge()
    res = verify_lean_submission(_proof(challenge, "exact FAKE_SLOW"), challenge, max_compile_ms=1000)
    assert not res.valid and res.failure_kind == "timeout"


def _alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return False
    return state not in ("Z", "X")  # a zombie is dead, it only waits to be reaped


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="needs /proc to inspect processes")
def test_timeout_kills_the_whole_lean_process_tree(fake_lean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pidfile = tmp_path / "grandchild.pid"
    monkeypatch.setenv("FAKE_LEAN_PIDFILE", str(pidfile))
    challenge = _challenge()
    started = time.monotonic()
    res = verify_lean_submission(_proof(challenge, "exact FAKE_FORK"), challenge, max_compile_ms=1000)
    elapsed = time.monotonic() - started
    assert not res.valid and res.failure_kind == "timeout"
    # subprocess.run(timeout=...) kills only the direct child: the grandchild kept running,
    # and on Windows run() then blocks reading the pipes that the orphan still holds.
    assert elapsed < 20
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(pid), "a Lean child process survived the timeout"


def test_oversized_or_unencodable_submissions_never_reach_lean(
    fake_lean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    capture = tmp_path / "compiled.lean"
    monkeypatch.setenv("FAKE_LEAN_CAPTURE", str(capture))
    challenge = _challenge()
    huge = _proof(challenge, "constructor <;> omega" + "\n  skip" * 4000)
    assert len(huge) > MAX_PROOF_CHARS
    res = verify_lean_submission(huge, challenge)
    assert not res.valid and res.failure_kind == "size" and res.backend == "input_check"
    bad = verify_lean_submission(_proof(challenge, "constructor <;> omega -- \ud800"), challenge)
    assert not bad.valid and bad.failure_kind == "encoding"
    assert not capture.exists()


def test_validator_compiles_its_own_statement(fake_lean: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    challenge = _challenge()
    capture = tmp_path / "compiled.lean"
    monkeypatch.setenv("FAKE_LEAN_CAPTURE", str(capture))
    renamed = _proof(challenge, "constructor <;> omega").replace("total_assets", "ta").replace("user_bal", "ub")
    res = verify_lean_submission("-- miner comment\n" + renamed, challenge)
    compiled = capture.read_text(encoding="utf-8")
    assert res.valid
    assert "total_assets user_bal amount : Nat" in compiled  # the validator's binders, not the miner's
    assert "miner comment" not in compiled and compiled.rstrip().endswith("#print axioms " + res.theorem_name)
    assert any("local names" in n for n in res.notes)


def test_statement_swap_never_reaches_lean(fake_lean: Path) -> None:
    challenge = _challenge()
    name = challenge.split("theorem ")[1].split()[0]
    res = verify_lean_submission(f"theorem {name} : True := by\n  trivial", challenge)
    assert not res.valid and res.failure_kind == "statement" and res.backend == "statement_check"


def test_cache_reuses_identical_sources(fake_lean: Path) -> None:
    challenge = _challenge()
    first = verify_lean_submission(_proof(challenge, "constructor <;> omega"), challenge)
    second = verify_lean_submission(_proof(challenge, "constructor <;> omega"), challenge)
    assert first.valid and second.valid
    assert any("cache" in n for n in second.notes)


def test_require_lean_env_only_applies_when_cli_preferred(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AXIOMNET_LEAN_BIN", "/nonexistent/lean")
    monkeypatch.setenv("AXIOMNET_REQUIRE_LEAN_CLI", "1")
    challenge = _challenge()
    with pytest.raises(RuntimeError):
        verify_lean_submission(_proof(challenge, "constructor <;> omega"), challenge)
    sim = verify_lean_submission(_proof(challenge, "constructor <;> omega"), challenge, prefer_cli=False)
    assert sim.valid and not sim.kernel_checked and sim.backend == "deterministic_sim"
