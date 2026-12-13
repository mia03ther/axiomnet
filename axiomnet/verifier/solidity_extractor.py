"""
Solidity -> Lean 4 "CI gate" (pattern-based prototype) and verification certificates.

Scope, stated plainly: this is **not** a general Solidity semantics translator. It detects
five common DeFi state-transition shapes (vault withdraw, ERC-20 transfer, AMM swap,
lending repay, unchecked fee subtraction), emits the matching Lean 4 invariant (or, for
the unchecked subtraction, its negation as a bug "disproof"), solves it with the reference
prover and verifies it with the same pipeline validators use. Contracts that match no
pattern get ``UNSUPPORTED_PATTERN`` instead of a certificate.

Verdicts are only called ``MATHEMATICALLY_VERIFIED`` / ``VULNERABILITY_PROVEN`` when the
real Lean kernel checked the proof; otherwise they are prefixed with ``SIMULATED_``.
Certificates carry a content digest; in production a validator signs that digest with its
hotkey. The demo leaves ``attestation_signature`` empty rather than faking one.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from typing import Dict, List

from axiomnet.miner.prover import NeuroSymbolicProver
from axiomnet.verifier.lean_kernel import verify_lean_submission


@dataclass(frozen=True)
class SolidityPreset:
    """Built-in Solidity snippets for one-click CI Gate demos."""

    id: str
    title: str
    description: str
    solidity_code: str


SOLIDITY_PRESETS: List[SolidityPreset] = [
    SolidityPreset(
        id="erc4626_withdraw",
        title="ERC-4626 Vault withdraw()",
        description="Safe bounded withdrawal preserving non-negative reserves and totalAssets accounting.",
        solidity_code="""// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

contract SafeVault {
    uint256 public totalAssets;
    mapping(address => uint256) public balances;

    function withdraw(uint256 amount) external {
        require(balances[msg.sender] <= totalAssets, "SOLVENCY");
        require(amount <= balances[msg.sender], "INSUFFICIENT");
        balances[msg.sender] -= amount;
        totalAssets -= amount;
    }
}""",
    ),
    SolidityPreset(
        id="erc20_transfer",
        title="ERC-20 Token transfer()",
        description="Checks balance bound and proves sender + recipient combined supply is strictly conserved.",
        solidity_code="""// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

contract ConservedToken {
    mapping(address => uint256) public balanceOf;

    function transfer(address to, uint256 amt) external {
        require(amt <= balanceOf[msg.sender], "BALANCE");
        balanceOf[msg.sender] -= amt;
        balanceOf[to] += amt;
    }
}""",
    ),
    SolidityPreset(
        id="amm_swap_floor",
        title="AMM Pool swap() Reserve Floor",
        description="Checks input liquidity addition and bounded swap output against minimum reserve floor.",
        solidity_code="""// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

contract BoundedAMM {
    uint256 public reserveIn;
    uint256 public reserveOut;
    uint256 public floorK;

    function swap(uint256 dx, uint256 dy) external {
        require(reserveIn >= floorK, "FLOOR");
        require(dy <= reserveOut, "LIQUIDITY");
        reserveIn += dx;
        reserveOut -= dy;
    }
}""",
    ),
    SolidityPreset(
        id="buggy_fee_vault",
        title="[BUG CATCH] Unchecked Fee Subtraction Vault",
        description="Intentionally omits `require(fee <= bal)` - AxiomNet flags the flaw and proves a Lean 4 counterexample.",
        solidity_code="""// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

contract BuggyFeeVault {
    // WARNING: Missing require(fee <= bal) guard!
    function deductFeeUnchecked(uint256 bal, uint256 fee) external pure returns (uint256) {
        unchecked {
            return bal - fee;
        }
    }
}""",
    ),
]

EXTRACTION_LIMITS = (
    "Pattern-based prototype: recognises 5 state-transition shapes and models uint256 as Nat. "
    "It does not translate arbitrary Solidity; unmatched contracts are reported as unsupported."
)


def _extract_contract_and_fn(solidity_code: str) -> tuple[str, str]:
    c_match = re.search(r"\bcontract\s+([A-Za-z_][A-Za-z0-9_]*)", solidity_code)
    f_match = re.search(r"\bfunction\s+([A-Za-z_][A-Za-z0-9_]*)", solidity_code)
    return (c_match.group(1) if c_match else "UserContract", f_match.group(1) if f_match else "transition")


def _strip_solidity_comments(code: str) -> str:
    without_blocks = re.sub(r"/\*.*?\*/", " ", code, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", " ", without_blocks)


def _evidence(code: str, patterns: List[str]) -> List[str]:
    lines = []
    for line in code.splitlines():
        if any(re.search(p, line) for p in patterns) and line.strip() not in lines:
            lines.append(line.strip())
    return lines[:6]


def _spec(contract: str, fn: str, kind: str, summary: str, statement: str, evidence: List[str]) -> Dict[str, object]:
    return {
        "contract_name": contract,
        "function_name": fn,
        "invariant_type": kind,
        "summary": summary,
        "lean_statement": statement,
        "evidence": evidence,
    }


def extract_solidity_to_lean_spec(solidity_code: str) -> Dict[str, object]:
    """Detect a supported state-transition shape and emit its Lean 4 statement."""
    cleaned = _strip_solidity_comments(solidity_code)
    if not cleaned.strip() or not re.search(r"\bcontract\s+[A-Za-z_]", cleaned):
        return _spec(
            "", "", "UNSUPPORTED_PATTERN",
            "No Solidity contract declaration was found, so nothing was extracted or certified.",
            "", [],
        )
    contract, fn = _extract_contract_and_fn(cleaned)
    safe_id = re.sub(r"[^A-Za-z0-9_]", "_", f"{contract}_{fn}").lower()

    unchecked = re.search(r"unchecked\s*\{([^{}]*)\}", cleaned)
    sub = re.search(r"\b([A-Za-z_]\w*)\s*-\s*([A-Za-z_]\w*)\b", unchecked.group(1)) if unchecked else None
    if sub:
        left, right = sub.group(1), sub.group(2)
        guarded = re.search(rf"require\s*\(\s*{right}\s*<=\s*{left}\b", cleaned)
        if not guarded:
            return _spec(
                contract, fn, "RED_TEAM_BUG_DISPROOF",
                f"`{left} - {right}` inside `unchecked` with no `require({right} <= {left})`: emitting the "
                "negated conservation law; a proof of it is a concrete counterexample.",
                (
                    f"/-- Auto-extracted bug disproof for `{contract}.{fn}` (missing {right} <= {left} guard). -/\n"
                    f"theorem {safe_id}_bug_disproof :\n"
                    f"  ¬ (∀ (bal fee : Nat), bal - fee + fee = bal) := by\n"
                    f"  sorry"
                ),
                _evidence(solidity_code, [r"unchecked", rf"\b{left}\s*-\s*{right}\b"]),
            )

    if re.search(r"\bfunction\s+transfer\s*\(", cleaned) and re.search(r"balanceOf\s*\[[^\]]+\]\s*-=", cleaned) \
            and re.search(r"balanceOf\s*\[[^\]]+\]\s*\+=", cleaned):
        return _spec(
            contract, fn, "ERC20_SUPPLY_CONSERVATION",
            "ERC-20 transfer: sender balance -= amt, recipient balance += amt -> combined supply is conserved.",
            (
                f"/-- Auto-extracted supply conservation invariant for `{contract}.{fn}`. -/\n"
                f"theorem {safe_id}_supply_conserved\n"
                f"  (sender recipient amt : Nat)\n"
                f"  (h_bal : amt <= sender) :\n"
                f"  (sender - amt) + (recipient + amt) = sender + recipient := by\n"
                f"  sorry"
            ),
            _evidence(solidity_code, [r"function\s+transfer", r"require\s*\(", r"balanceOf\s*\[.*\]\s*[-+]="]),
        )

    if re.search(r"\bfunction\s+swap\s*\(", cleaned) and re.search(r"reserveIn\s*\+=", cleaned, re.I) \
            and re.search(r"reserveOut\s*-=", cleaned, re.I):
        return _spec(
            contract, fn, "AMM_RESERVE_FLOOR",
            "AMM swap: reserveIn += dx, reserveOut -= dy with floor and liquidity guards -> floor and output accounting hold.",
            (
                f"/-- Auto-extracted AMM reserve invariant for `{contract}.{fn}`. -/\n"
                f"theorem {safe_id}_amm_floor\n"
                f"  (reserve_in reserve_out dx dy floor_k : Nat)\n"
                f"  (h_floor : reserve_in >= floor_k)\n"
                f"  (h_out_bound : dy <= reserve_out) :\n"
                f"  (reserve_in + dx >= floor_k) /\\ (reserve_out - dy + dy = reserve_out) := by\n"
                f"  sorry"
            ),
            _evidence(solidity_code, [r"function\s+swap", r"require\s*\(", r"reserve(In|Out)\s*[-+]="]),
        )

    if re.search(r"\bfunction\s+repay\s*\(", cleaned) and re.search(r"debt\w*\s*(\[[^\]]+\])?\s*-=", cleaned, re.I):
        return _spec(
            contract, fn, "LENDING_LTV_GUARD",
            "Lending repay: debt -= repay under LTV and collateral caps -> remaining debt stays within both caps.",
            (
                f"/-- Auto-extracted lending LTV guard for `{contract}.{fn}`. -/\n"
                f"theorem {safe_id}_ltv_safe\n"
                f"  (collateral_val debt repay max_ltv_cap : Nat)\n"
                f"  (h_healthy : debt <= max_ltv_cap)\n"
                f"  (h_repay : repay <= debt)\n"
                f"  (h_col : max_ltv_cap <= collateral_val) :\n"
                f"  (debt - repay <= max_ltv_cap) /\\ (debt - repay <= collateral_val) := by\n"
                f"  sorry"
            ),
            _evidence(solidity_code, [r"function\s+repay", r"require\s*\(", r"debt\w*.*-="]),
        )

    if re.search(r"\bfunction\s+withdraw\s*\(", cleaned) and re.search(r"balances?\s*\[[^\]]+\]\s*-=", cleaned) \
            and re.search(r"totalAssets\s*-=", cleaned):
        return _spec(
            contract, fn, "VAULT_SOLVENCY_INVARIANT",
            "Vault withdraw: bounded user balance and totalAssets decrements -> solvency and asset conservation hold.",
            (
                f"/-- Auto-extracted solvency invariant for `{contract}.{fn}`. -/\n"
                f"theorem {safe_id}_solvency\n"
                f"  (total_assets user_bal amount : Nat)\n"
                f"  (h_bound : user_bal <= total_assets)\n"
                f"  (h_withdraw : amount <= user_bal) :\n"
                f"  (user_bal - amount <= total_assets - amount) /\\ (total_assets - amount + amount = total_assets) := by\n"
                f"  sorry"
            ),
            _evidence(solidity_code, [r"function\s+withdraw", r"require\s*\(", r"(balances?\s*\[.*\]|totalAssets)\s*-="]),
        )

    return _spec(
        contract, fn, "UNSUPPORTED_PATTERN",
        "No supported state-transition shape was recognised; no invariant was extracted.",
        "", [],
    )


def _verdict(is_disproof: bool, valid: bool, kernel_checked: bool) -> str:
    if not valid:
        return "VERIFICATION_FAILED"
    if not kernel_checked:
        return "SIMULATED_VULNERABILITY" if is_disproof else "SIMULATED_PASS"
    return "VULNERABILITY_PROVEN" if is_disproof else "MATHEMATICALLY_VERIFIED"


def extract_and_certify_solidity(solidity_code: str, max_compile_ms: int = 10000) -> Dict[str, object]:
    """Extract -> solve -> verify -> certificate (see module docstring for the scope)."""
    spec = extract_solidity_to_lean_spec(solidity_code)
    sol_hash = hashlib.sha256(solidity_code.encode("utf-8")).hexdigest()
    issued_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    base: Dict[str, object] = {
        "contract_name": spec["contract_name"],
        "function_name": spec["function_name"],
        "invariant_type": spec["invariant_type"],
        "summary": spec["summary"],
        "extraction": {
            "method": "pattern-template",
            "template": spec["invariant_type"],
            "evidence": spec["evidence"],
            "limitations": EXTRACTION_LIMITS,
        },
        "solidity_sha256": sol_hash,
        "issued_at_utc": issued_at,
    }

    if spec["invariant_type"] == "UNSUPPORTED_PATTERN":
        return {
            "certificate_id": None,
            "verdict": "UNSUPPORTED_PATTERN",
            "kernel_checked": False,
            **base,
            "lean_statement": "",
            "verified_proof": "",
            "prover_strategy": None,
            # Same shape as a real result so clients can always read verification.kernel_checked.
            "verification": {
                "valid": False,
                "backend": "not_run",
                "kernel_checked": False,
                "assurance": "rejected_before_kernel",
                "note": spec["summary"],
                "errors": [spec["summary"]],
                "axioms_used": [],
            },
            "attestation_digest": None,
            "attestation_signature": None,
        }

    statement = str(spec["lean_statement"])
    solved = NeuroSymbolicProver().solve(statement, max_compile_ms=max_compile_ms)
    ver = verify_lean_submission(solved.proof_code, expected_statement=statement, max_compile_ms=max_compile_ms)
    is_disproof = spec["invariant_type"] == "RED_TEAM_BUG_DISPROOF"
    verdict = _verdict(is_disproof, ver.valid, ver.kernel_checked)

    core = {
        "verdict": verdict,
        "kernel_checked": ver.kernel_checked,
        "verification_backend": ver.backend,
        "lean_version": ver.lean_version,
        "solidity_sha256": sol_hash,
        "lean_statement_sha256": hashlib.sha256(statement.encode("utf-8")).hexdigest(),
        "lean_source_sha256": ver.source_sha256,
        "axioms_used": ver.axioms_used,
        "issued_at_utc": issued_at,
    }
    digest = hashlib.sha256(json.dumps(core, sort_keys=True).encode("utf-8")).hexdigest()
    return {
        "certificate_id": "AXM-" + digest[:12].upper(),
        **core,
        **base,
        "lean_statement": statement,
        "verified_proof": solved.proof_code,
        "prover_strategy": solved.strategy,
        "verification": asdict(ver),
        "attestation_digest": f"0x{digest}",
        "attestation_signature": None,
        "signature_note": (
            "Unsigned demo certificate. A production validator signs attestation_digest with its "
            "hotkey (sr25519) so anyone can verify who attested it."
        ),
    }

