"""FastAPI backend exposing AxiomNet Arena endpoints and serving the interactive web UI."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from axiomnet.base.neuron import HAS_BITTENSOR
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.verifier.lean_kernel import _detect_lean_binary, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem

_WEB_INDEX = Path(__file__).resolve().parent.parent.parent / "web" / "index.html"

app = FastAPI(
    title="AxiomNet Live Proof Arena",
    description="Decentralized AI x Lean 4 Formal Verification Subnet on Bittensor",
    version="0.1.0",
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


@app.get("/", response_class=HTMLResponse)
def serve_arena() -> str:
    """Serve the interactive single-page Proof Arena web app."""
    if not _WEB_INDEX.exists():
        raise HTTPException(status_code=404, detail="web/index.html not found")
    return _WEB_INDEX.read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    """Return active verification backend and Bittensor SDK readiness."""
    lean_bin = _detect_lean_binary()
    return {
        "status": "ok",
        "verification_backend": "lean4_cli" if lean_bin else "deterministic_sim",
        "lean_binary": lean_bin,
        "bittensor_sdk_installed": HAS_BITTENSOR,
    }


@app.get("/api/theorems")
def list_theorems() -> dict:
    """List built-in DeFi & Bittensor benchmark theorems."""
    return {"theorems": [asdict(b) for b in load_benchmarks()]}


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


def main() -> None:
    """Launch the AxiomNet Live Proof Arena web server."""
    uvicorn.run("axiomnet.api.server:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
