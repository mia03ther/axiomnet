"""FastAPI backend exposing AxiomNet Arena, Solidity CI Gate, Stress Lab, and dTAO endpoints."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from axiomnet.analytics.stress_test import (
    compute_dtao_flywheel,
    run_sybil_stress_test,
    run_weight_copy_stress_test,
)
from axiomnet.base.neuron import HAS_BITTENSOR
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.verifier.lean_kernel import _detect_lean_binary, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS, extract_and_certify_solidity

_WEB_INDEX = Path(__file__).resolve().parent.parent.parent / "web" / "index.html"

app = FastAPI(
    title="AxiomNet Control Room & Proof Arena",
    description="Decentralized AI x Lean 4 Formal Verification Subnet on Bittensor",
    version="0.2.0",
)


class MutateRequest(BaseModel):
    theorem_id: str
    epoch: int = 1


class VerifyRequest(BaseModel):
    proof_code: str
    expected_statement: Optional[str] = None
    max_compile_ms: int = 3000


class EpochRequest(BaseModel):
    theorem_id: str = "erc4626_solvency"
    epoch: int = 1
    mutate: bool = True
    max_compile_ms: int = 3000


class SolidityExtractRequest(BaseModel):
    solidity_code: str
    max_compile_ms: int = 3000


class StressTestRequest(BaseModel):
    epochs: int = 20
    sybil_clones: int = 10
    enable_drand: bool = True


class DtaoCalcRequest(BaseModel):
    protocols_count: int = 40
    monthly_prs_per_protocol: int = 25
    fee_per_pr_usd: float = 18.0
    buyback_ratio: float = 0.70
    alpha_price_usd: float = 1.25


@app.get("/", response_class=HTMLResponse)
def serve_arena() -> str:
    """Serve the interactive 4-tab Proof Arena & Control Room web app."""
    if not _WEB_INDEX.exists():
        raise HTTPException(status_code=404, detail="web/index.html not found")
    return _WEB_INDEX.read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    """Return active verification backend, benchmark count, and Bittensor SDK readiness."""
    lean_bin = _detect_lean_binary()
    return {
        "status": "ok",
        "version": "0.2.0",
        "verification_backend": "lean4_cli" if lean_bin else "deterministic_sim",
        "lean_binary": lean_bin,
        "benchmark_count": len(load_benchmarks()),
        "bittensor_sdk_installed": HAS_BITTENSOR,
    }


@app.get("/api/theorems")
def list_theorems() -> dict:
    """List all 15 built-in DeFi, Bittensor, and Red-Team Disproof benchmark theorems."""
    return {"theorems": [asdict(b) for b in load_benchmarks()]}


@app.get("/api/solidity-presets")
def list_solidity_presets() -> dict:
    """List built-in Solidity contract presets for the CI Gate tab."""
    return {"presets": [asdict(p) for p in SOLIDITY_PRESETS]}


@app.post("/api/mutate")
def api_mutate(req: MutateRequest) -> dict:
    """Apply parametric isomorphic mutation to a benchmark theorem."""
    try:
        bench = get_benchmark(req.theorem_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=req.epoch)
    return asdict(mutated)


@app.post("/api/verify")
def api_verify(req: VerifyRequest) -> dict:
    """Verify a Lean 4 proof with anti-cheat sanitization and kernel execution."""
    res = verify_lean_submission(
        proof_code=req.proof_code,
        expected_statement=req.expected_statement,
        max_compile_ms=req.max_compile_ms,
    )
    return asdict(res)


@app.post("/api/epoch")
def api_run_epoch(req: EpochRequest) -> dict:
    """Run a 4-miner two-phase Commit-Reveal validation epoch and return Yuma weights."""
    try:
        report = run_simulated_epoch(
            theorem_id=req.theorem_id,
            epoch=req.epoch,
            mutate=req.mutate,
            max_compile_ms=req.max_compile_ms,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return asdict(report)


@app.post("/api/extract-solidity")
def api_extract_solidity(req: SolidityExtractRequest) -> dict:
    """Extract Lean 4 invariant from Solidity, solve, verify, and issue Formal Certificate."""
    return extract_and_certify_solidity(
        solidity_code=req.solidity_code, max_compile_ms=req.max_compile_ms
    )


@app.post("/api/stress-test")
def api_stress_test(req: StressTestRequest) -> dict:
    """Run 20-Epoch Sybil clone and drand Validator weight-copying stress tests."""
    return {
        "sybil": run_sybil_stress_test(epochs=req.epochs, sybil_clones=req.sybil_clones),
        "weight_copy": run_weight_copy_stress_test(
            epochs=req.epochs, enable_drand=req.enable_drand
        ),
    }


@app.post("/api/dtao-calc")
def api_dtao_calc(req: DtaoCalcRequest) -> dict:
    """Compute dTAO external API fee buyback and miner bounty metrics."""
    return compute_dtao_flywheel(
        protocols_count=req.protocols_count,
        monthly_prs_per_protocol=req.monthly_prs_per_protocol,
        fee_per_pr_usd=req.fee_per_pr_usd,
        buyback_ratio=req.buyback_ratio,
        alpha_price_usd=req.alpha_price_usd,
    )


def main() -> None:
    """Launch the AxiomNet Live Proof Arena web server."""
    uvicorn.run("axiomnet.api.server:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
