"""Tests for FastAPI Live Proof Arena endpoints and MCP JSON-RPC tool server."""

import json
from fastapi.testclient import TestClient

from axiomnet.api.server import app
from axiomnet.mcp.server import handle_mcp_request

client = TestClient(app)


def test_api_endpoints_end_to_end() -> None:
    assert client.get("/").status_code == 200
    assert client.get("/api/health").json()["status"] == "ok"

    theorems = client.get("/api/theorems").json()["theorems"]
    assert len(theorems) == 5

    verify_ok = client.post("/api/verify", json={"proof_code": theorems[0]["reference_proof"]}).json()
    assert verify_ok["valid"] is True

    verify_sorry = client.post("/api/verify", json={"proof_code": theorems[0]["lean_statement"]}).json()
    assert verify_sorry["valid"] is False

    epoch_res = client.post("/api/epoch", json={"theorem_id": "yuma_weight_norm", "epoch": 3}).json()
    assert epoch_res["epoch"] == 3
    assert len(epoch_res["miners"]) == 4


def test_mcp_jsonrpc_flow() -> None:
    init_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_resp["result"]["serverInfo"]["name"] == "axiomnet-mcp"

    tools_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert {"list_invariants", "verify_lean_proof", "mutate_theorem", "run_subnet_epoch_sim"} <= tool_names

    call_resp = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "run_subnet_epoch_sim", "arguments": {"theorem_id": "dtao_pool_bound", "epoch": 2}},
        }
    )
    assert call_resp["result"]["isError"] is False
    parsed = json.loads(call_resp["result"]["content"][0]["text"])
    assert parsed["theorem_id"] == "dtao_pool_bound"
