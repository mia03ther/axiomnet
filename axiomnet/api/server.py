"""
FastAPI app for the AxiomNet Control Room (Proof Arena, Solidity CI Gate, Stress Lab, dTAO).

    python -m axiomnet.api.server                 # http://127.0.0.1:8000
    python -m axiomnet.api.server --port 8080 --open
    python -m axiomnet.api.server --host 0.0.0.0  # inside Docker / on a LAN

The page is a single self-contained HTML file (no CDN), so the demo also works offline.
"""

from __future__ import annotations

import argparse
import os
import threading
import webbrowser
from pathlib import Path
from typing import List, Optional

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from axiomnet import __version__
from axiomnet.api import service
from axiomnet.console import configure_stdio

_WEB_INDEX = Path(__file__).resolve().parent.parent.parent / "web" / "index.html"

app = FastAPI(
    title="AxiomNet Control Room & Proof Arena",
    description="Decentralized AI x Lean 4 formal verification subnet on Bittensor",
    version=__version__,
)


class MutateRequest(BaseModel):
    theorem_id: str = Field(min_length=1, max_length=128)
    epoch: int = Field(default=1, ge=0, le=100_000)


class VerifyRequest(BaseModel):
    proof_code: str = Field(min_length=1, max_length=service.MAX_PROOF_CHARS)
    expected_statement: Optional[str] = Field(default=None, max_length=service.MAX_PROOF_CHARS)
    max_compile_ms: int = Field(default=10000, ge=50, le=120_000)


class EpochRequest(BaseModel):
    theorem_id: str = Field(default="erc4626_solvency", min_length=1, max_length=128)
    epoch: int = Field(default=1, ge=0, le=100_000)
    mutate: bool = True
    max_compile_ms: int = Field(default=10000, ge=50, le=120_000)
    offline_uids: List[int] = Field(default_factory=list, max_length=16)


class SolidityExtractRequest(BaseModel):
    solidity_code: str = Field(min_length=1, max_length=service.MAX_SOLIDITY_CHARS)
    max_compile_ms: int = Field(default=10000, ge=50, le=120_000)


class StressTestRequest(BaseModel):
    epochs: int = Field(default=20, ge=1, le=60)
    sybil_clones: int = Field(default=10, ge=1, le=50)
    enable_drand: bool = True
    reveal_delay_epochs: int = Field(default=3, ge=1, le=10)


class DtaoCalcRequest(BaseModel):
    protocols_count: int = Field(default=40, ge=1, le=10_000)
    monthly_prs_per_protocol: int = Field(default=25, ge=1, le=1_000)
    fee_per_pr_usd: float = Field(default=18.0, gt=0, le=5_000)
    buyback_ratio: float = Field(default=0.70, ge=0.1, le=0.95)
    alpha_price_usd: float = Field(default=1.25, gt=0, le=1_000_000)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/", response_class=HTMLResponse)
def serve_arena() -> HTMLResponse:
    if not _WEB_INDEX.exists():
        raise HTTPException(status_code=404, detail="web/index.html not found")
    # no-store: after `git pull` the browser must not keep showing an old Control Room.
    return HTMLResponse(_WEB_INDEX.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/api/health")
def health() -> dict:
    return service.health()


@app.get("/api/theorems")
def list_theorems() -> dict:
    return service.list_theorems()


@app.get("/api/solidity-presets")
def list_solidity_presets() -> dict:
    return service.list_solidity_presets()


@app.post("/api/mutate")
def api_mutate(req: MutateRequest) -> dict:
    return _call(service.mutate, req.theorem_id, req.epoch)


@app.post("/api/verify")
def api_verify(req: VerifyRequest) -> dict:
    return _call(service.verify, req.proof_code, req.expected_statement, req.max_compile_ms)


@app.post("/api/epoch")
def api_run_epoch(req: EpochRequest) -> dict:
    return _call(
        service.run_epoch,
        theorem_id=req.theorem_id,
        epoch=req.epoch,
        mutate_statement=req.mutate,
        max_compile_ms=req.max_compile_ms,
        offline_uids=req.offline_uids,
    )


@app.get("/api/scoreboard")
def api_scoreboard() -> dict:
    return service.scoreboard()


@app.post("/api/scoreboard/reset")
def api_reset_scoreboard() -> dict:
    return service.reset_scoreboard()


@app.post("/api/extract-solidity")
def api_extract_solidity(req: SolidityExtractRequest) -> dict:
    return _call(service.extract_solidity, req.solidity_code, req.max_compile_ms)


@app.post("/api/stress-test")
def api_stress_test(req: StressTestRequest) -> dict:
    return _call(service.stress_test, req.epochs, req.sybil_clones, req.enable_drand, req.reveal_delay_epochs)


@app.post("/api/dtao-calc")
def api_dtao_calc(req: DtaoCalcRequest) -> dict:
    return _call(
        service.dtao_calc,
        protocols_count=req.protocols_count,
        monthly_prs_per_protocol=req.monthly_prs_per_protocol,
        fee_per_pr_usd=req.fee_per_pr_usd,
        buyback_ratio=req.buyback_ratio,
        alpha_price_usd=req.alpha_price_usd,
    )


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Run the AxiomNet Control Room")
    parser.add_argument("--host", default=os.getenv("AXIOMNET_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("AXIOMNET_PORT", "8000")))
    parser.add_argument("--open", action="store_true", help="open the browser after start")
    args = parser.parse_args(argv)
    configure_stdio()

    threading.Thread(target=service.warm_up_lean, daemon=True).start()
    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    print(f"AxiomNet Control Room -> {url}")
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
