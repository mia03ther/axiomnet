"""Solidity CI gate, certificates, stress tests and the dTAO calculator."""

from axiomnet.analytics.stress_test import (
    compute_dtao_flywheel,
    run_sybil_stress_test,
    run_weight_copy_stress_test,
)
from axiomnet.verifier.lean_kernel import lean_status
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS, extract_and_certify_solidity


def _expected(kind: str) -> str:
    kernel = bool(lean_status()["available"])
    if kind == "proof":
        return "MATHEMATICALLY_VERIFIED" if kernel else "SIMULATED_PASS"
    return "VULNERABILITY_PROVEN" if kernel else "SIMULATED_VULNERABILITY"


def test_solidity_ci_gate_certifies_safe_and_catches_buggy_contracts() -> None:
    by_id = {p.id: p for p in SOLIDITY_PRESETS}

    safe_cert = extract_and_certify_solidity(by_id["erc4626_withdraw"].solidity_code)
    assert safe_cert["verdict"] == _expected("proof")
    assert str(safe_cert["certificate_id"]).startswith("AXM-")
    assert safe_cert["verification"]["valid"] is True
    assert safe_cert["invariant_type"] == "VAULT_SOLVENCY_INVARIANT"
    assert safe_cert["extraction"]["evidence"]
    assert safe_cert["attestation_signature"] is None  # no fake signature
    assert str(safe_cert["attestation_digest"]).startswith("0x")

    assert extract_and_certify_solidity(by_id["erc20_transfer"].solidity_code)["verdict"] == _expected("proof")
    assert extract_and_certify_solidity(by_id["amm_swap_floor"].solidity_code)["verdict"] == _expected("proof")

    bug_cert = extract_and_certify_solidity(by_id["buggy_fee_vault"].solidity_code)
    assert bug_cert["verdict"] == _expected("bug")
    assert bug_cert["invariant_type"] == "RED_TEAM_BUG_DISPROOF"
    assert bug_cert["verification"]["valid"] is True


def test_unsupported_contract_gets_no_certificate() -> None:
    cert = extract_and_certify_solidity(
        "pragma solidity ^0.8.24;\ncontract Greeter { function greet() external pure returns (string memory) { return 'hi'; } }"
    )
    assert cert["verdict"] == "UNSUPPORTED_PATTERN"
    assert cert["certificate_id"] is None


def test_guarded_unchecked_subtraction_is_not_flagged() -> None:
    code = """contract Fees {
        function deduct(uint256 bal, uint256 fee) external pure returns (uint256) {
            require(fee <= bal, "FEE");
            unchecked { return bal - fee; }
        }
    }"""
    assert extract_and_certify_solidity(code)["invariant_type"] != "RED_TEAM_BUG_DISPROOF"


def test_sybil_stress_test_is_computed_by_the_scorer() -> None:
    sybil = run_sybil_stress_test(epochs=20, sybil_clones=10)
    summary = sybil["summary"]
    assert summary["honest_final_net_tao"] > summary["bloated_final_net_tao"] > 0.0
    assert summary["sybil_income_tao"] == 0.0 and summary["sybil_final_net_tao"] < 0.0
    assert summary["status_counts"]["sybil:SLASHED_CLONE"] == 200
    assert len(sybil["series"]) == 20


def test_commit_reveal_removes_the_weight_copier_edge() -> None:
    with_drand = run_weight_copy_stress_test(epochs=20, enable_drand=True)["summary"]
    without_drand = run_weight_copy_stress_test(epochs=20, enable_drand=False)["summary"]
    assert without_drand["copier_avg_vtrust"] > without_drand["honest_avg_vtrust"]
    assert with_drand["copier_avg_vtrust"] < with_drand["honest_avg_vtrust"]


def test_dtao_flywheel_metrics() -> None:
    res = compute_dtao_flywheel(
        protocols_count=50,
        monthly_prs_per_protocol=20,
        fee_per_pr_usd=20.0,
        buyback_ratio=0.70,
        alpha_price_usd=1.0,
    )
    m = res["metrics"]
    assert m["monthly_verifications"] == 1000
    assert m["monthly_revenue_usd"] == 20000.0
    assert m["monthly_alpha_buyback_usd"] == 14000.0
    assert m["monthly_miner_bounty_usd"] == 6000.0
    assert 0.0 <= m["cost_savings_vs_manual_audit_pct"] <= 100.0
