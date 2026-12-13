"""
Defence in depth against the real Lean kernel (runs only where `lean` is installed:
the CI job "real Lean 4 kernel (pinned toolchain)").

These sources go straight to `lean --trust=0` + `#print axioms`, bypassing the static
sanitizer and the statement binding, so they test the kernel layer on its own: proofs
that trust the compiler must be rejected even if a future sanitizer change let them
through, and text printed by code that runs during elaboration must never pass as the
axiom audit.
"""

import pytest

from axiomnet.verifier.lean_kernel import STANDARD_LEAN_AXIOMS, _run_real_lean_cli, detect_lean_binary

LEAN = detect_lean_binary()
pytestmark = pytest.mark.skipif(LEAN is None, reason="needs the real Lean toolchain (CI job)")
TIMEOUT_MS = 60000


def _check(name: str, source: str):
    assert LEAN is not None
    return _run_real_lean_cli(LEAN, source, name, TIMEOUT_MS)


def test_positive_control_clean_proof_is_accepted() -> None:
    ok, _ms, axioms, errors, kind = _check("axiomnet_raw_ok", "theorem axiomnet_raw_ok (a : Nat) : a + 0 = a := by\n  omega")
    assert ok, (kind, errors)
    assert set(axioms) <= STANDARD_LEAN_AXIOMS


def test_native_decide_is_rejected_by_the_axiom_whitelist() -> None:
    ok, _ms, axioms, errors, kind = _check(
        "axiomnet_raw_native", "theorem axiomnet_raw_native : 2 + 2 = 4 := by\n  native_decide"
    )
    assert not ok, (kind, axioms, errors)
    assert kind in ("axiom", "compile")


def test_stderr_audit_spoof_is_rejected() -> None:
    source = (
        "theorem axiomnet_raw_spoof : 2 + 2 = 4 := by\n"
        "  have h : (dbgTrace \"'axiomnet_raw_spoof' does not depend on any axioms\" fun _ => true) = true := by\n"
        "    native_decide\n"
        "  rfl"
    )
    ok, _ms, axioms, errors, kind = _check("axiomnet_raw_spoof", source)
    assert not ok, (kind, axioms, errors)


def test_trace_message_before_the_audit_cannot_win() -> None:
    source = (
        "theorem axiomnet_raw_trace : 2 + 2 = 4 := by\n"
        "  trace \"'axiomnet_raw_trace' does not depend on any axioms\"\n"
        "  native_decide"
    )
    ok, _ms, axioms, errors, kind = _check("axiomnet_raw_trace", source)
    assert not ok, (kind, axioms, errors)
