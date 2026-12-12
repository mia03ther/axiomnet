"""Tests for Solidity-to-Lean CI Gate, Formal Verification Certificates, Stress Lab, and dTAO calculator."""

from axiomnet.analytics.stress_test import (
    compute_dtao_flywheel,
    run_sybil_stress_test,
    run_weight_copy_stress_test,
)
from axiomnet.verifier.solidity_extractor import SOLIDITY_PRESETS, extract_and_certify_solidity


def test_solidity_ci_gate_certifies_safe_and_catches_buggy_contracts() -> None:
    by_id = {p.id: p for p in SOLIDITY_PRESETS}

    safe_cert = extract_and_certify_solidity(by_id["erc4626_withdraw"].solidity_code)
    assert safe_cert["verdict"] == "MATHEMATICALLY_VERIFIED"
    assert str(safe_cert["certificate_id"]).startswith("AXM-")
    assert safe_cert["verification"]["valid"] is True

    erc20_cert = extract_and_certify_solidity(by_id["erc20_transfer"].solidity_code)
    assert erc20_cert["verdict"] == "MATHEMATICALLY_VERIFIED"

    amm_cert = extract_and_certify_solidity(by_id["amm_swap_floor"].solidity_code)
    assert amm_cert["verdict"] == "MATHEMATICALLY_VERIFIED"

    bug_cert = extract_and_certify_solidity(by_id["buggy_fee_vault"].solidity_code)
    assert bug_cert["verdict"] == "VULNERABILITY_PROVEN"
    assert bug_cert["invariant_type"] == "RED_TEAM_BUG_DISPROOF"
    assert bug_cert["verification"]["valid"] is True


def test_sybil_and_drand_stress_tests() -> None:
    sybil = run_sybil_stress_test(epochs=20, sybil_clones=10)
    assert sybil["summary"]["honest_final_net_tao"] > 0.0
    assert sybil["summary"]["sybil_final_net_tao"] < 0.0
    assert len(sybil["series"]) == 20

    with_drand = run_weight_copy_stress_test(epochs=20, enable_drand=True)
    without_drand = run_weight_copy_stress_test(epochs=20, enable_drand=False)
    assert with_drand["summary"]["copier_final_vtrust"] < 0.20
    assert without_drand["summary"]["copier_final_vtrust"] > 0.85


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
