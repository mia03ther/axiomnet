"""
One-command terminal demo of the full AxiomNet loop (no chain, no GPU).

    python scripts/run_local_demo.py                 # all 15 benchmarks, compact table
    python scripts/run_local_demo.py --theorem buggy_vault_disproof --verbose
    python scripts/run_local_demo.py --require-lean   # fail unless the real kernel is used
    python scripts/run_local_demo.py --json           # machine-readable report

Every task runs: mutate -> commit -> reveal -> sanitizer -> statement binding -> duplicate
check -> Lean kernel + axiom audit -> 80/20 payout -> EMA weight vector.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict
from typing import List, Optional

from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.console import configure_stdio
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.validator.reward import RUNNER_UP_POOL, WINNER_SHARE
from axiomnet.validator.scoreboard import ScoreBoard
from axiomnet.verifier.lean_kernel import lean_status

SHORT_STATUS = {
    "WINNER": "WINNER",
    "PASSED": "RUNNER-UP",
    "SLASHED_CLONE": "DUPLICATE",
    "REJECTED_AXIOM": "CHEAT-BLOCKED",
    "REJECTED_COMMIT": "BAD-REVEAL",
    "REJECTED_STATEMENT": "STMT-SWAP",
    "REJECTED_COMPILE": "INVALID",
    "NO_RESPONSE": "OFFLINE",
}


def safe_stdout() -> None:
    """Never crash on consoles/pipes that can't encode Lean's Unicode (cp1252 / cp936 pipes)."""
    configure_stdio()


def _banner() -> bool:
    status = lean_status()
    if status["available"]:
        pin = "" if status["matches_pin"] else f"  [warning: pinned toolchain is {status['pinned_toolchain']}]"
        print(f"Verifier : Lean 4 kernel  ({status['version']}){pin}")
    else:
        print("Verifier : SIMULATION - `lean` not found, proofs are NOT kernel-checked.")
        print("           Install Lean for real verification: see README (scripts/setup_lean4.sh).")
    print(
        f"Mechanism: gates -> duplicate collapse -> winner {WINNER_SHARE:.0%} / runner-up pool "
        f"{RUNNER_UP_POOL:.0%} -> EMA -> set_weights"
    )
    return bool(status["available"])


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AxiomNet local end-to-end demo")
    parser.add_argument("--theorem", help="run only this benchmark id")
    parser.add_argument("--epochs", type=int, default=0, help="number of tasks (default: all benchmarks once)")
    parser.add_argument("--verbose", action="store_true", help="print the challenge, proofs and audit notes")
    parser.add_argument("--require-lean", action="store_true", help="exit with an error if Lean is not installed")
    parser.add_argument("--json", action="store_true", help="print a JSON report instead of tables")
    args = parser.parse_args(argv)
    safe_stdout()

    if args.require_lean and not lean_status()["available"]:
        print("error: --require-lean set but no `lean` binary was found", file=sys.stderr)
        return 2

    catalog = [get_benchmark(args.theorem)] if args.theorem else load_benchmarks()
    epochs = args.epochs or len(catalog)
    board = ScoreBoard()
    reports = []

    if not args.json:
        print("=== AxiomNet local demo: 4 miners, real scoring code, no chain ===")
        _banner()
        print()
        print(f"{'#':>2}  {'benchmark [difficulty]':38s} {'UID0 Alpha':14s} {'UID1 Cheater':14s} {'UID2 Copycat':14s} {'UID3 Bloated':14s}")

    for epoch in range(1, epochs + 1):
        bench = catalog[(epoch - 1) % len(catalog)]
        report = run_simulated_epoch(theorem_id=bench.id, epoch=epoch, scoreboard=board)
        reports.append(report)
        if args.json:
            continue
        cells = [
            f"{SHORT_STATUS.get(m.status, m.status)} {m.normalized_weight:.0%}" if m.normalized_weight
            else SHORT_STATUS.get(m.status, m.status)
            for m in report.miners
        ]
        task = f"{report.theorem_id} [{report.difficulty}]"
        print(f"{epoch:>2}  {task[:38]:38s} " + " ".join(f"{c:14s}" for c in cells))
        if args.verbose:
            print("\n--- challenge (validator broadcast) ---")
            print(report.lean_challenge)
            for m in report.miners:
                print(f"\n--- UID {m.uid} {m.miner_name}: {m.status} payout={m.normalized_weight:.2f} "
                      f"backend={m.verification.backend} kernel_checked={m.verification.kernel_checked}")
                for note in m.audit_notes:
                    print(f"    - {note}")
                if m.proof_code:
                    code = re.sub(r"/-.*?-/\s*", "", m.proof_code, flags=re.DOTALL)  # hide doc comments
                    print("    submitted:")
                    print("\n".join(f"      | {line}" for line in code.splitlines() if line.strip()))
            print()

    if args.json:
        print(json.dumps(
            {"verifier": lean_status(), "reports": [asdict(r) for r in reports], "ema_weights": board.weights()},
            indent=2, ensure_ascii=False, default=str,
        ))
        return 0

    kernel_checks = sum(1 for r in reports for m in r.miners if m.verification.kernel_checked)
    blocked = sum(1 for r in reports for m in r.miners if m.status.startswith("REJECTED"))
    duplicates = sum(1 for r in reports for m in r.miners if m.status == "SLASHED_CLONE")
    print()
    print(f"Blocked cheats: {blocked} | collapsed duplicates: {duplicates} | kernel-checked proofs: {kernel_checks}")
    print("EMA weight vector a validator would submit with set_weights:")
    for row in board.leaderboard():
        print(f"  UID {row['uid']}  {row['name']:20s} {float(row['weight']):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
