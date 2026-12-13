"""Control Room service/API and the MCP stdio server."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from axiomnet.api import service
from axiomnet.mcp.server import handle_mcp_request
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS

ROOT = Path(__file__).resolve().parent.parent


def test_service_layer_end_to_end() -> None:
    health = service.health()
    assert health["status"] == "ok" and health["benchmark_count"] == 15
    assert health["mechanism"]["winner_share"] == 0.8

    theorems = service.list_theorems()["theorems"]
    assert len(theorems) == 15
    first = theorems[0]
    assert service.verify(first["reference_proof"], first["lean_statement"])["valid"] is True
    assert service.verify(first["lean_statement"], first["lean_statement"])["valid"] is False  # sorry

    service.reset_scoreboard()
    report = service.run_epoch("buggy_vault_disproof", epoch=3)
    assert report["epoch"] == 3 and len(report["miners"]) == 4
    assert report["scoreboard"]["tasks_seen"] == 1
    outage = service.run_epoch("buggy_vault_disproof", epoch=4, offline_uids=[0, 99])
    statuses = {m["uid"]: m["status"] for m in outage["miners"]}
    assert statuses[0] == "NO_RESPONSE" and statuses[3] == "WINNER"
    assert len(service.scoreboard()["history"]) == 2

    with pytest.raises(ValueError):
        service.verify("x" * (service.MAX_PROOF_CHARS + 1))
    with pytest.raises(KeyError):
        service.run_epoch("no_such_theorem")


def test_fastapi_routes() -> None:
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from axiomnet.api.server import app

    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200 and "cdn.tailwindcss.com" not in page.text
    health = client.get("/api/health").json()
    assert health["status"] == "ok" and health["benchmark_count"] == 15

    theorems = client.get("/api/theorems").json()["theorems"]
    assert len(client.get("/api/solidity-presets").json()["presets"]) == 4
    ok = client.post("/api/verify", json={"proof_code": theorems[0]["reference_proof"], "expected_statement": theorems[0]["lean_statement"]}).json()
    assert ok["valid"] is True
    assert client.post("/api/verify", json={"proof_code": theorems[0]["lean_statement"]}).json()["valid"] is False

    client.post("/api/scoreboard/reset")
    epoch_res = client.post("/api/epoch", json={"theorem_id": "buggy_vault_disproof", "epoch": 3}).json()
    assert epoch_res["epoch"] == 3 and len(epoch_res["miners"]) == 4
    assert client.post("/api/epoch", json={"theorem_id": "nope"}).status_code == 404
    assert client.get("/api/scoreboard").json()["tasks_seen"] == 1

    sol = client.post("/api/extract-solidity", json={"solidity_code": SOLIDITY_PRESETS[0].solidity_code}).json()
    assert sol["verdict"] in ("MATHEMATICALLY_VERIFIED", "SIMULATED_PASS")
    stress = client.post("/api/stress-test", json={"epochs": 20, "sybil_clones": 12, "enable_drand": True}).json()
    assert stress["sybil"]["summary"]["sybil_final_net_tao"] < 0
    dtao = client.post("/api/dtao-calc", json={"protocols_count": 40, "monthly_prs_per_protocol": 25}).json()
    assert dtao["metrics"]["monthly_revenue_usd"] > 0


def test_mcp_jsonrpc_flow() -> None:
    init_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
    assert init_resp["result"]["serverInfo"]["name"] == "axiomnet-mcp"
    assert init_resp["result"]["protocolVersion"] == "2025-06-18"
    assert handle_mcp_request({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert handle_mcp_request({"jsonrpc": "2.0", "id": 9, "method": "ping"})["result"] == {}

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
            "params": {"name": "extract_and_verify_solidity", "arguments": {"solidity_code": SOLIDITY_PRESETS[3].solidity_code}},
        }
    )
    assert sol_call["result"]["isError"] is False
    parsed = json.loads(sol_call["result"]["content"][0]["text"])
    assert parsed["verdict"] in ("VULNERABILITY_PROVEN", "SIMULATED_VULNERABILITY")

    swap = handle_mcp_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "verify_lean_proof",
                "arguments": {"theorem_id": "erc20_supply_conservation", "proof_code": "theorem erc20_transfer_conservation : True := by\n  trivial"},
            },
        }
    )
    assert json.loads(swap["result"]["content"][0]["text"])["failure_kind"] == "statement"
    bad = handle_mcp_request({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "nope"}})
    assert bad["result"]["isError"] is True


def test_mcp_stdio_roundtrip_utf8() -> None:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "mutate_theorem", "arguments": {"theorem_id": "buggy_ltv_disproof"}}},
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "axiomnet.mcp.server"],
        input="\n".join(json.dumps(r, ensure_ascii=False) for r in requests) + "\n",
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=60,
        env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    lines = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert [msg["id"] for msg in lines] == [1, 2]  # the notification gets no reply
    assert "¬ (∀" in json.loads(lines[1]["result"]["content"][0]["text"])["lean_statement"]


def test_web_page_is_self_contained_and_consistent() -> None:
    import re

    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert not re.search(r"""<(script|link)[^>]+(src|href)=["']https?://""", html), "no CDN: the demo must work offline"
    ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', html))
    used = set(re.findall(r'\$\("([A-Za-z0-9_-]+)"\)', html))
    assert used and used <= ids, f"JS references missing elements: {sorted(used - ids)}"
    for tab in ("arena", "solidity", "stress", "dtao"):
        assert f'id="tab-{tab}"' in html and f'id="tab-btn-{tab}"' in html
