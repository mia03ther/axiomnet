"""
Minimal MCP (Model Context Protocol) stdio server: line-delimited JSON-RPC 2.0.

    python -m axiomnet.mcp.server

Claude Desktop / Cursor config example (adjust the path):

    {"mcpServers": {"axiomnet": {"command": "python",
                                  "args": ["-m", "axiomnet.mcp.server"],
                                  "cwd": "/path/to/axiomnet"}}}

Only JSON-RPC messages are written to stdout (UTF-8, also on Windows).
"""

from __future__ import annotations

import io
import json
import sys
from dataclasses import asdict
from typing import Any, Dict, List, Optional

from axiomnet import __version__
from axiomnet.analytics.stress_test import run_sybil_stress_test, run_weight_copy_stress_test
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.verifier.lean_kernel import lean_status, verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem
from axiomnet.verifier.solidity_extractor import extract_and_certify_solidity

SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "name": "list_invariants",
        "description": "List the 15 built-in DeFi, Bittensor and red-team disproof Lean 4 benchmarks.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "verify_lean_proof",
        "description": (
            "Verify a Lean 4 proof: static anti-cheat sanitizer, optional binding to a benchmark "
            "statement, `lean --trust=0` + `#print axioms` whitelist. Reports kernel_checked=false "
            "when Lean is not installed (simulation)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "proof_code": {"type": "string", "description": "A single `theorem ... := by ...` declaration."},
                "theorem_id": {"type": "string", "description": "Optional benchmark id to bind the statement to."},
                "epoch": {"type": "integer", "description": "With theorem_id: bind to that epoch's mutated challenge."},
                "max_compile_ms": {"type": "integer", "default": 10000},
            },
            "required": ["proof_code"],
        },
    },
    {
        "name": "extract_and_verify_solidity",
        "description": "Pattern-based Solidity -> Lean 4 invariant extraction, proof search, verification and certificate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "solidity_code": {"type": "string", "description": "Solidity contract snippet."},
                "max_compile_ms": {"type": "integer", "default": 10000},
            },
            "required": ["solidity_code"],
        },
    },
    {
        "name": "mutate_theorem",
        "description": "Produce the epoch-unique challenge variant of a benchmark theorem.",
        "inputSchema": {
            "type": "object",
            "properties": {"theorem_id": {"type": "string"}, "epoch": {"type": "integer", "default": 1}},
            "required": ["theorem_id"],
        },
    },
    {
        "name": "run_subnet_epoch_sim",
        "description": "Run one 4-miner commit-reveal task through the real validator scorer and return payouts.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "theorem_id": {"type": "string", "default": "erc4626_solvency"},
                "epoch": {"type": "integer", "default": 1},
                "mutate": {"type": "boolean", "default": True},
            },
            "required": [],
        },
    },
    {
        "name": "run_stress_test",
        "description": "Multi-epoch Sybil copycat and validator weight-copying stress tests (computed, with stated assumptions).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "epochs": {"type": "integer", "default": 20},
                "sybil_clones": {"type": "integer", "default": 10},
                "enable_drand": {"type": "boolean", "default": True},
            },
            "required": [],
        },
    },
]


def _execute_tool(name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    if name == "list_invariants":
        return {
            "verifier": lean_status(),
            "invariants": [
                {"id": b.id, "title": b.title, "category": b.category, "difficulty": b.difficulty, "track_mode": b.track_mode}
                for b in load_benchmarks()
            ],
        }

    if name == "verify_lean_proof":
        expected: Optional[str] = None
        if arguments.get("theorem_id"):
            bench = get_benchmark(str(arguments["theorem_id"]))
            expected = bench.lean_statement
            if arguments.get("epoch") is not None:
                expected = mutate_theorem(bench.id, bench.lean_statement, epoch=int(arguments["epoch"])).lean_statement
        res = verify_lean_submission(
            proof_code=str(arguments["proof_code"]),
            expected_statement=expected,
            max_compile_ms=int(arguments.get("max_compile_ms", 10000)),
        )
        return asdict(res)

    if name == "extract_and_verify_solidity":
        return extract_and_certify_solidity(
            solidity_code=str(arguments["solidity_code"]),
            max_compile_ms=int(arguments.get("max_compile_ms", 10000)),
        )

    if name == "mutate_theorem":
        bench = get_benchmark(str(arguments["theorem_id"]))
        return asdict(mutate_theorem(bench.id, bench.lean_statement, epoch=int(arguments.get("epoch", 1))))

    if name == "run_subnet_epoch_sim":
        report = run_simulated_epoch(
            theorem_id=str(arguments.get("theorem_id", "erc4626_solvency")),
            epoch=int(arguments.get("epoch", 1)),
            mutate=bool(arguments.get("mutate", True)),
        )
        return asdict(report)

    if name == "run_stress_test":
        # Same bounds as the HTTP API: an agent must not be able to wedge the server.
        epochs = max(1, min(60, int(arguments.get("epochs", 20))))
        clones = max(1, min(50, int(arguments.get("sybil_clones", 10))))
        return {
            "sybil": run_sybil_stress_test(epochs=epochs, sybil_clones=clones),
            "weight_copy": run_weight_copy_stress_test(epochs=epochs, enable_drand=bool(arguments.get("enable_drand", True))),
        }

    raise ValueError(f"Unknown MCP tool: {name}")


def handle_mcp_request(request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Process one JSON-RPC request. Returns None for notifications (no response)."""
    req_id = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}
    if "id" not in request:
        return None  # notification, e.g. notifications/initialized

    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": version,
                "serverInfo": {"name": "axiomnet-mcp", "version": __version__},
                "capabilities": {"tools": {"listChanged": False}},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SCHEMA}}
    if method == "resources/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": []}}
    if method == "tools/call":
        try:
            payload = _execute_tool(params.get("name", ""), params.get("arguments") or {})
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True},
            }
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main() -> None:
    """Serve line-delimited JSON-RPC over stdio (UTF-8 on every platform)."""
    stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
    stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
    for raw_line in stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            resp = handle_mcp_request(json.loads(line))
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        if resp is None:
            continue
        stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        stdout.flush()


if __name__ == "__main__":
    main()
