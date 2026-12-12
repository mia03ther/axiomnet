"""One-command terminal walkthrough of AxiomNet across all benchmark theorems."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from axiomnet.benchmarks import load_benchmarks
from axiomnet.console import configure_stdio, emit
from axiomnet.validator.forward import run_simulated_epoch


def main() -> None:
    configure_stdio()
    emit("=== AxiomNet Local Epoch Simulation ===")
    emit("")
    for idx, bench in enumerate(load_benchmarks(), start=1):
        report = run_simulated_epoch(theorem_id=bench.id, epoch=idx, mutate=True)
        emit(f"[Epoch {idx}] {bench.title} ({report.mutated_name})")
        emit(f"  Yuma Weights: {report.yuma_weights} | drand={report.drand_commit_status}")
        for m in report.miners:
            emit(
                f"    UID {m.uid} {m.miner_name:20s} | {m.status:15s} | "
                f"golf={m.proof_golf_factor:.2f} | w={m.normalized_weight:.4f}"
            )
        emit("")


if __name__ == "__main__":
    main()
