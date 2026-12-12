"""FastAPI backend exposing AxiomNet Arena, Solidity CI Gate, Stress Lab, and dTAO endpoints."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from axiomnet import __version__
from axiomnet.analytics.stress_test import (
    compute_dtao_flywheel,
    run_sybil_stress_test,
    run_weight_copy_stress_test,
)
from axiomnet.base.neuron import HAS_BITTENSOR
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.console import configure_stdio
from axiomnet.verifier.lean_kernel import _detect_lean_binary, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS, extract_and_certify_solidity

_WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"
_WEB_INDEX = _WEB_DIR / "index.html"

SIMULATION_HEALTH_NOTE = (
    "Lean 4 toolchain is unavailable. Verification is a deterministic simulation, not a Lean kernel check."
)
KERNEL_HEALTH_NOTE = "Lean 4 CLI is executing --trust=0 kernel checks."

app = FastAPI(
    title="AxiomNet Control Room & Proof Arena",
    description="Decentralized AI x Lean 4 Formal Verification Subnet on Bittensor",
    version=__version__,
)


class MutateRequest(BaseModel):
    theorem_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(default=1, ge=0, le=100_000)


class VerifyRequest(BaseModel):
    proof_code: str = Field(min_length=1, max_length=200_000)
    expected_statement: Optional[str] = Field(default=None, max_length=200_000)
    max_compile_ms: int = Field(default=3000, ge=50, le=120_000)


class EpochRequest(BaseModel):
    theorem_id: str = "erc4626_solvency"
    epoch: int = Field(default=1, ge=0, le=100_000)
    mutate: bool = True
    max_compile_ms: int = Field(default=3000, ge=50, le=120_000)


class SolidityExtractRequest(BaseModel):
    solidity_code: str = Field(min_length=1, max_length=200_000)
    max_compile_ms: int = Field(default=3000, ge=50, le=120_000)


class StressTestRequest(BaseModel):
    epochs: int = Field(default=20, ge=1, le=60)
    sybil_clones: int = Field(default=10, ge=1, le=50)
    enable_drand: bool = True


class DtaoCalcRequest(BaseModel):
    protocols_count: int = Field(default=40, ge=1, le=10_000)
    monthly_prs_per_protocol: int = Field(default=25, ge=1, le=1_000)
    fee_per_pr_usd: float = Field(default=18.0, gt=0, le=5_000)
    buyback_ratio: float = Field(default=0.70, ge=0.1, le=0.95)
    alpha_price_usd: float = Field(default=1.25, gt=0, le=1_000_000)


@app.get("/", response_class=HTMLResponse)
def serve_arena() -> HTMLResponse:
    """Serve the interactive 4-tab Proof Arena & Control Room web app."""
    if not _WEB_INDEX.exists():
        raise HTTPException(status_code=404, detail="web/index.html not found")
    return HTMLResponse(
        _WEB_INDEX.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/health")
def health() -> dict:
    """Return active verification backend, benchmark count, and Bittensor SDK readiness."""
    lean_bin = _detect_lean_binary()
    kernel = bool(lean_bin)
    return {
        "status": "ok",
        "version": __version__,
        "verification_backend": "lean4_cli" if kernel else "deterministic_sim",
        "lean_binary": lean_bin,
        "kernel_checked": kernel,
        "verification_note": KERNEL_HEALTH_NOTE if kernel else SIMULATION_HEALTH_NOTE,
        "benchmark_count": len(load_benchmarks()),
        "bittensor_sdk_installed": HAS_BITTENSOR,
        "testnet_netuid": None,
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


if _WEB_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=_WEB_DIR), name="assets")


def main() -> None:
    """Launch the AxiomNet Live Proof Arena web server."""
    configure_stdio()
    uvicorn.run("axiomnet.api.server:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
