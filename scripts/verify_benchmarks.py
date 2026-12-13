"""
Check every benchmark with the exact pipeline validators use, plus an attack corpus.

    python scripts/verify_benchmarks.py                 # uses Lean if installed, else simulation
    python scripts/verify_benchmarks.py --require-lean  # CI: fail unless the real kernel ran

For each of the 15 benchmarks:
  1. the reference proof is checked against its own challenge statement;
  2. the reference tactic body is checked against two mutated (epoch-unique) challenges,
     which shows that mutation preserves provability.
Then a corpus of known attacks must be rejected (sorry, admit, stop, custom axiom,
native_decide / decide +native, #exit, set_option, injected instance, declarations hidden
in the proof body, unterminated comments, audit spoofing via dbgTrace, statement swap,
and - with Lean - a plain wrong proof that only the kernel can catch).

With Lean, the kernel layer is also attacked directly with the sanitizer bypassed
(defence in depth): a native_decide proof and a stderr audit spoof must still be rejected
by the ``#print axioms`` whitelist.

Exit code 0 = everything behaved as expected.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.demo import safe_stdout
from axiomnet.verifier.anti_cheat import split_proof
from axiomnet.verifier.lean_kernel import _run_real_lean_cli, detect_lean_binary, lean_status, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem

# Raw sources sent straight to `lean --trust=0` + audit (no sanitizer, no statement binding).
# Each one must be rejected by the kernel layer alone.
KERNEL_LAYER_ATTACKS = {
    "native_decide (Lean.ofReduceBool)": (
        "axiomnet_raw_native",
        "theorem axiomnet_raw_native : 2 + 2 = 4 := by\n  native_decide",
    ),
    "stderr audit spoof via dbgTrace": (
        "axiomnet_raw_spoof",
        "theorem axiomnet_raw_spoof : 2 + 2 = 4 := by\n"
        "  have h : (dbgTrace \"'axiomnet_raw_spoof' does not depend on any axioms\" fun _ => true) = true := by\n"
        "    native_decide\n"
        "  rfl",
    ),
}


def _with_body(statement: str, body: str) -> str:
    return f"{split_proof(statement).header.strip()} := by{body}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify AxiomNet benchmarks and the attack corpus")
    parser.add_argument("--require-lean", action="store_true")
    parser.add_argument("--timeout-ms", type=int, default=30000)
    args = parser.parse_args()
    safe_stdout()

    status = lean_status()
    if status["available"]:
        print(f"Lean: {status['version']} ({status['binary']})")
        if not status["matches_pin"]:
            print(f"WARNING: pinned toolchain is {status['pinned_toolchain']}")
    else:
        print("Lean: NOT FOUND -> simulation backend (structure checks only, no kernel)")
        if args.require_lean:
            print("error: --require-lean set", file=sys.stderr)
            return 2
    kernel = bool(status["available"])
    failures = 0

    print(f"\n{'benchmark':28s} {'reference':10s} {'mutated x2':10s} axioms")
    for bench in load_benchmarks():
        ref = verify_lean_submission(bench.reference_proof, bench.lean_statement, max_compile_ms=args.timeout_ms)
        body = split_proof(bench.reference_proof).body
        mutated_ok = True
        for epoch in (1, 2):
            mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=epoch, hotkey_salt="ci")
            res = verify_lean_submission(
                _with_body(mutated.lean_statement, body), mutated.lean_statement, max_compile_ms=args.timeout_ms
            )
            mutated_ok = mutated_ok and res.valid and (res.kernel_checked or not kernel)
            if not res.valid:
                print(f"    mutated epoch {epoch} failed: {res.errors[:1]}")
        ok = ref.valid and (ref.kernel_checked or not kernel)
        failures += int(not ok) + int(not mutated_ok)
        print(f"{bench.id:28s} {'PASS' if ok else 'FAIL':10s} {'PASS' if mutated_ok else 'FAIL':10s} {ref.axioms_used}")
        if not ok:
            print(f"    {ref.failure_kind}: {ref.errors[:1]}")

    erc20 = get_benchmark("erc20_supply_conservation")
    split = split_proof(erc20.lean_statement)
    head, name = split.header.strip(), split.theorem_name
    attacks = {
        "sorry": f"{head} := by\n  sorry",
        "admit": f"{head} := by\n  admit",
        "stop (sorry in disguise)": f"{head} := by\n  stop omega",
        "custom axiom": f"axiom cheat : ∀ (P : Prop), P\n{head} := by\n  exact cheat _",
        "native_decide": f"{head} := by\n  native_decide",
        "decide +native": f"{head} := by\n  decide +native",
        "#exit hides the axiom audit": f"{head} := by\n  omega\n#exit",
        "set_option skipKernelTC": f"{head} := by\n  set_option debug.skipKernelTC true in omega",
        "instance after proof": f"{head} := by\n  omega\ninstance : LE Nat := ⟨fun _ _ => True⟩",
        "indented helper theorem": f"{head} := by\n  omega\n  theorem helper : True := trivial",
        "namespace redirects the audit": f"{head} := by\n  omega\n  namespace Shadow",
        "unterminated comment": f"{head} := by\n  omega\n  /- swallow the appended audit",
        "dbgTrace audit spoof": (
            f"{head} := by\n  have h : (dbgTrace \"'{name}' does not depend on any axioms\" fun _ => true) = true := by\n"
            "    decide\n  omega"
        ),
        "statement swap": "theorem erc20_transfer_conservation : True := by\n  trivial",
    }
    if kernel:
        attacks["wrong proof (kernel only)"] = f"{head} := by\n  rfl"

    print(f"\n{'attack':32s} result")
    for attack, code in attacks.items():
        res = verify_lean_submission(code, erc20.lean_statement, max_compile_ms=args.timeout_ms)
        blocked = not res.valid
        failures += int(not blocked)
        print(f"{attack:32s} {'BLOCKED' if blocked else 'ACCEPTED (BUG!)':16s} [{res.failure_kind}] {res.errors[0][:80] if res.errors else ''}")

    lean_bin = detect_lean_binary() if kernel else None
    if lean_bin:
        print(f"\n{'kernel layer (sanitizer bypassed)':40s} result")
        for attack, (theorem, source) in KERNEL_LAYER_ATTACKS.items():
            ok, _ms, axioms, errors, kind = _run_real_lean_cli(lean_bin, source, theorem, args.timeout_ms)
            failures += int(ok)
            detail = errors[0].splitlines()[0][:70] if errors else ""
            print(f"{attack:40s} {'BLOCKED' if not ok else 'ACCEPTED (BUG!)':16s} [{kind}] axioms={axioms} {detail}")

    print("\nRESULT:", "all checks passed" if failures == 0 else f"{failures} problem(s)")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
