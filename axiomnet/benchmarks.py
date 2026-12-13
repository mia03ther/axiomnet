"""
Registry of the 15 built-in Lean 4 benchmark theorems (13 invariants + 2 red-team disproofs).

Each ``benchmarks/theorems/<id>.lean`` file holds the statement *and* a reference proof.
Challenges are produced by replacing the proof with ``sorry``. All reference proofs use core
Lean 4 only (no Mathlib) and are re-checked with the real kernel + axiom audit in CI
(``scripts/verify_benchmarks.py --require-lean``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Tuple

_THEOREMS_DIR = Path(__file__).resolve().parent.parent / "benchmarks" / "theorems"


@dataclass(frozen=True)
class BenchmarkTheorem:
    """Metadata and Lean 4 source for a benchmark invariant or red-team disproof."""

    id: str
    title: str
    category: str
    difficulty: str
    track_mode: str  # "prove" | "disproof"
    description: str
    lean_statement: str
    reference_proof: str


_CATALOG_META: Dict[str, Dict[str, str]] = {
    "erc4626_solvency": {
        "title": "ERC-4626 Vault Withdrawal Solvency",
        "category": "DeFi Vault",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves bounded user withdrawals preserve non-negative vault reserves and asset conservation.",
    },
    "amm_invariant": {
        "title": "AMM Reserve Floor Conservation",
        "category": "DeFi AMM",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves adding input liquidity with bounded output swap never breaches reserve floor.",
    },
    "amm_constant_product": {
        "title": "AMM Constant-Product Monotonicity (Non-Linear)",
        "category": "DeFi AMM",
        "difficulty": "hard",
        "track_mode": "prove",
        "description": "Proves non-linear product invariance x0*y0 <= x1*y1 via Nat.mul_le_mul when reserves grow.",
    },
    "erc20_supply_conservation": {
        "title": "ERC-20 Transfer Supply Conservation",
        "category": "DeFi Token",
        "difficulty": "easy",
        "track_mode": "prove",
        "description": "Proves token transfers bounded by sender balance strictly conserve totalSupply.",
    },
    "lending_ltv_guard": {
        "title": "Lending LTV Repayment Safety",
        "category": "DeFi Lending",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves debt repayment preserves health factor bounds under collateral limits.",
    },
    "reentrancy_lock_guard": {
        "title": "Reentrancy Mutex State Guard",
        "category": "Smart Contract Security",
        "difficulty": "easy",
        "track_mode": "prove",
        "description": "Proves critical-section entry transitions lock state away from false.",
    },
    "staking_slash_floor": {
        "title": "Validator Staking Slash Floor",
        "category": "Consensus Economics",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves bounded slashing preserves minimum floor solvency and exact stake accounting.",
    },
    "bridge_nonce_monotonicity": {
        "title": "Cross-Chain Bridge Nonce Replay Guard",
        "category": "Cross-Chain",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves monotonic bridge nonces strictly exceed and never collide with prior nonces.",
    },
    "timelock_delay_invariant": {
        "title": "drand / Governance Timelock Delay",
        "category": "Cryptography & Governance",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves timelock release enforces full waiting delay prior to reveal execution.",
    },
    "yuma_weight_norm": {
        "title": "Bittensor Yuma Weight BPS Conservation",
        "category": "Bittensor Consensus",
        "difficulty": "hard",
        "track_mode": "prove",
        "description": "Proves per-miner basis-point weights stay strictly bounded under Yuma normalization.",
    },
    "yuma_clipping_bound": {
        "title": "Bittensor Yuma Consensus Clipping Bound",
        "category": "Bittensor Consensus",
        "difficulty": "hard",
        "track_mode": "prove",
        "description": "Proves Yuma clipping min(w_ij, median) never exceeds either consensus clip or raw weight.",
    },
    "dtao_pool_bound": {
        "title": "dTAO Revenue Buyback Split Bound",
        "category": "Bittensor dTAO",
        "difficulty": "easy",
        "track_mode": "prove",
        "description": "Proves 70/30 Alpha buyback & miner bounty split never overdraws API fee revenue.",
    },
    "dtao_amm_slippage_guard": {
        "title": "dTAO Alpha AMM Slippage Execution Guard",
        "category": "Bittensor dTAO",
        "difficulty": "medium",
        "track_mode": "prove",
        "description": "Proves post-fee AMM output satisfies user slippage floor and fee accounting.",
    },
    "buggy_vault_disproof": {
        "title": "[RED-TEAM DISPROOF] Unchecked Vault Fee Underflow Bug",
        "category": "Red-Team Bug Catch",
        "difficulty": "hard",
        "track_mode": "disproof",
        "description": "Disproves a flawed unchecked vault subtraction formula by constructing a Lean 4 counterexample (bal=0, fee=1).",
    },
    "buggy_ltv_disproof": {
        "title": "[RED-TEAM DISPROOF] Broken Liquidation Grace Margin Bug",
        "category": "Red-Team Bug Catch",
        "difficulty": "hard",
        "track_mode": "disproof",
        "description": "Disproves a broken lending margin rule by proving a Lean 4 counterexample (debt=101, col=100).",
    },
}


def _strip_proof_to_sorry(full_lean_source: str) -> str:
    """Replace reference proof body after `:= by` with `sorry` to form a challenge prompt."""
    return re.sub(r":=\s*by\b[\s\S]*$", ":= by\n  sorry", full_lean_source).strip()


def load_benchmarks() -> List[BenchmarkTheorem]:
    """Load all benchmark `.lean` theorem specifications (cached after the first read)."""
    return list(_load_benchmarks_cached())


@lru_cache(maxsize=1)
def _load_benchmarks_cached() -> Tuple[BenchmarkTheorem, ...]:
    items: List[BenchmarkTheorem] = []
    missing: List[str] = []
    for theorem_id, meta in _CATALOG_META.items():
        path = _THEOREMS_DIR / f"{theorem_id}.lean"
        if not path.exists():
            missing.append(theorem_id)
            continue
        full_src = path.read_text(encoding="utf-8").strip()
        items.append(
            BenchmarkTheorem(
                id=theorem_id,
                title=meta["title"],
                category=meta["category"],
                difficulty=meta["difficulty"],
                track_mode=meta["track_mode"],
                description=meta["description"],
                lean_statement=_strip_proof_to_sorry(full_src),
                reference_proof=full_src,
            )
        )
    if missing:
        raise FileNotFoundError("Missing Lean benchmark files: " + ", ".join(missing))
    return tuple(items)


def get_benchmark(theorem_id: str) -> BenchmarkTheorem:
    """Return a single benchmark theorem by ID or raise KeyError."""
    for item in load_benchmarks():
        if item.id == theorem_id:
            return item
    raise KeyError(f"Unknown benchmark theorem: {theorem_id}")
