"""Lightweight MCP stdio server exposing AxiomNet formal verification & Solidity CI Gate to AI agents."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from typing import Any, Dict, List

from axiomnet import __version__
from axiomnet.analytics.stress_test import run_sybil_stress_test, run_weight_copy_stress_test
from axiomnet.benchmarks import get_benchmark, load_benchmarks
from axiomnet.console import configure_stdio, stdout_is_utf8
from axiomnet.validator.forward import run_simulated_epoch
from axiomnet.verifier.lean_kernel import verify_lean_submission
from axiomnet.verifier.mutator import mutate_theorem
from axiomnet.verifier.solidity_extractor import extract_and_certify_solidity

TOOLS_SCHEMA: List[Dict[str, Any]] = [
    {
        "name": "list_invariants",
        "description": "List all 15 built-in DeFi, Bittensor, and Red-Team Disproof Lean 4 invariants in AxiomNet.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "verify_lean_proof",
        "description": (
            "Run AxiomNet proof verification. Uses lean --trust=0 when the Lean 4 binary is installed. "
            "Otherwise returns a deterministic simulation and says so; that result is not a kernel check."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "proof_code": {"type": "string", "description": "Complete Lean 4 theorem and proof source."},
                "max_compile_ms": {"type": "integer", "default": 3000},
            },
            "required": ["proof_code"],
        },
    },
    {
        "name": "extract_and_verify_solidity",
        "description": "Extract a Lean 4 invariant from a Solidity contract function, solve, verify, and return a Formal Verification Certificate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "solidity_code": {"type": "string", "description": "Solidity contract snippet to formally verify."},
                "max_compile_ms": {"type": "integer", "default": 3000},
            },
            "required": ["solidity_code"],
        },
    },
    {
        "name": "mutate_theorem",
        "description": "Apply deterministic isomorphic mutation to a benchmark theorem for anti-contamination testing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "theorem_id": {"type": "string"},
                "epoch": {"type": "integer", "default": 1},
            },
            "required": ["theorem_id"],
        },
    },
    {
        "name": "run_subnet_epoch_sim",
        "description": "Simulate a complete 4-miner AxiomNet Commit-Reveal validation epoch and return Yuma weights.",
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
        "description": "Run multi-epoch Sybil clone and drand Validator weight-copying economic stress tests.",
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
            "invariants": [
                {
                    "id": b.id,
                    "title": b.title,
                    "category": b.category,
                    "difficulty": b.difficulty,
                    "track_mode": b.track_mode,
                }
                for b in load_benchmarks()
            ]
        }

    if name == "verify_lean_proof":
        res = verify_lean_submission(
            proof_code=str(arguments["proof_code"]),
            max_compile_ms=int(arguments.get("max_compile_ms", 3000)),
        )
        return asdict(res)

    if name == "extract_and_verify_solidity":
        return extract_and_certify_solidity(
            solidity_code=str(arguments["solidity_code"]),
            max_compile_ms=int(arguments.get("max_compile_ms", 3000)),
        )

    if name == "mutate_theorem":
        bench = get_benchmark(str(arguments["theorem_id"]))
        mutated = mutate_theorem(bench.id, bench.lean_statement, epoch=int(arguments.get("epoch", 1)))
        return asdict(mutated)

    if name == "run_subnet_epoch_sim":
        report = run_simulated_epoch(
            theorem_id=str(arguments.get("theorem_id", "erc4626_solvency")),
            epoch=int(arguments.get("epoch", 1)),
            mutate=bool(arguments.get("mutate", True)),
        )
        return asdict(report)

    if name == "run_stress_test":
        epochs = int(arguments.get("epochs", 20))
        return {
            "sybil": run_sybil_stress_test(
                epochs=epochs, sybil_clones=int(arguments.get("sybil_clones", 10))
            ),
            "weight_copy": run_weight_copy_stress_test(
                epochs=epochs, enable_drand=bool(arguments.get("enable_drand", True))
            ),
        }

    raise ValueError(f"Unknown MCP tool: {name}")


def handle_mcp_request(request: Dict[str, Any]) -> Dict[str, Any]:
    """Process one JSON-RPC 2.0 MCP request payload and return a structured response."""
    req_id = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "axiomnet-mcp", "version": __version__},
                "capabilities": {"tools": {}},
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SCHEMA}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            payload = _execute_tool(tool_name, arguments)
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
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    """Run line-delimited JSON-RPC MCP server over stdio."""
    configure_stdio()
    ascii_json = not stdout_is_utf8()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if "id" not in req:
                continue
            resp = handle_mcp_request(req)
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        sys.stdout.write(json.dumps(resp, ensure_ascii=ascii_json) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
