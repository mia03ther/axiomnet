"""Tests for FastAPI Control Room endpoints and 6-tool MCP JSON-RPC server."""

import json
from fastapi.testclient import TestClient

from axiomnet.api.server import app
from axiomnet.mcp.server import handle_mcp_request
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS

client = TestClient(app)


def test_api_endpoints_end_to_end() -> None:
    assert client.get("/").status_code == 200
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["benchmark_count"] == 15

    theorems = client.get("/api/theorems").json()["theorems"]
    assert len(theorems) == 15

    presets = client.get("/api/solidity-presets").json()["presets"]
    assert len(presets) == 4

    verify_ok = client.post("/api/verify", json={"proof_code": theorems[0]["reference_proof"], "max_compile_ms": 10000}).json()
    assert verify_ok["valid"] is True

    verify_sorry = client.post("/api/verify", json={"proof_code": theorems[0]["lean_statement"], "max_compile_ms": 10000}).json()
    assert verify_sorry["valid"] is False

    epoch_res = client.post("/api/epoch", json={"theorem_id": "buggy_vault_disproof", "epoch": 3, "max_compile_ms": 10000}).json()
    assert epoch_res["epoch"] == 3
    assert len(epoch_res["miners"]) == 4

    sol_res = client.post(
        "/api/extract-solidity",
        json={"solidity_code": SOLIDITY_PRESETS[0].solidity_code, "max_compile_ms": 10000},
    ).json()
    assert sol_res["verdict"] == "MATHEMATICALLY_VERIFIED"

    stress_res = client.post("/api/stress-test", json={"epochs": 20, "sybil_clones": 12, "enable_drand": True}).json()
    assert stress_res["sybil"]["summary"]["sybil_final_net_tao"] < 0
    assert stress_res["weight_copy"]["summary"]["copier_final_vtrust"] < 0.2

    dtao_res = client.post("/api/dtao-calc", json={"protocols_count": 40, "monthly_prs_per_protocol": 25}).json()
    assert dtao_res["metrics"]["monthly_revenue_usd"] > 0


def test_mcp_jsonrpc_flow() -> None:
    init_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp["result"]["serverInfo"]["name"] == "axiomnet-mcp"

    tools_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert {
        "list_invariants",
        "verify_lean_proof",
        "extract_and_verify_solidity",
        "mutate_theorem",
        "run_subnet_epoch_sim",
        "run_stress_test",
    } <= tool_names

    sol_call = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "extract_and_verify_solidity",
                "arguments": {"solidity_code": SOLIDITY_PRESETS[3].solidity_code, "max_compile_ms": 10000},
            },
        }
    )
    assert sol_call["result"]["isError"] is False
    parsed = json.loads(sol_call["result"]["content"][0]["text"])
    assert parsed["verdict"] == "VULNERABILITY_PROVEN"

    stress_call = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "run_stress_test", "arguments": {"epochs": 15, "sybil_clones": 8}},
        }
    )
    assert stress_call["result"]["isError"] is False
