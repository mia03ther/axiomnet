"""Central registry for AxiomNet formal verification benchmark theorems."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

_THEOREMS_DIR = Path(__file__).resolve().parent.parent / "benchmarks" / "theorems"


@dataclass(frozen=True)
class BenchmarkTheorem:
    """Metadata and Lean 4 source for a benchmark invariant."""

    id: str
    title: str
    category: str
    difficulty: str
    description: str
    lean_statement: str
    reference_proof: str


_CATALOG_META: Dict[str, Dict[str, str]] = {
    "erc4626_solvency": {
        "title": "ERC-4626 Vault Withdrawal Solvency",
        "category": "DeFi Vault",
        "difficulty": "medium",
        "description": "Proves that bounded user withdrawals preserve non-negative vault reserves and asset conservation.",
    },
    "amm_invariant": {
        "title": "AMM Reserve Floor Conservation",
        "category": "DeFi AMM",
        "difficulty": "medium",
        "description": "Proves that adding input liquidity with bounded output swap never breaches the reserve floor.",
    },
    "lending_ltv_guard": {
        "title": "Lending LTV Repayment Safety",
        "category": "DeFi Lending",
        "difficulty": "medium",
        "description": "Proves that debt repayment preserves health factor bounds under collateral limits.",
    },
    "yuma_weight_norm": {
        "title": "Bittensor Yuma Weight BPS Conservation",
        "category": "Bittensor Consensus",
        "difficulty": "hard",
        "description": "Proves per-miner integer basis-point weights remain strictly bounded under Yuma normalization.",
    },
    "dtao_pool_bound": {
        "title": "dTAO Revenue Buyback Split Bound",
        "category": "Bittensor dTAO",
        "difficulty": "easy",
        "description": "Proves the 70/30 Alpha buyback & miner bounty split never overdraws API fee revenue.",
    },
}


def _strip_proof_to_sorry(full_lean_source: str) -> str:
    """Replace reference proof body after `:= by` with `sorry` to form a challenge prompt."""
    return re.sub(r":=\s*by\b[\s\S]*$", ":= by\n  sorry", full_lean_source).strip()


def load_benchmarks() -> List[BenchmarkTheorem]:
    """Load all benchmark `.lean` theorem specifications from disk."""
    items: List[BenchmarkTheorem] = []
    for theorem_id, meta in _CATALOG_META.items():
        path = _THEOREMS_DIR / f"{theorem_id}.lean"
        if not path.exists():
            continue
        full_src = path.read_text(encoding="utf-8").strip()
        items.append(
            BenchmarkTheorem(
                id=theorem_id,
                title=meta["title"],
                category=meta["category"],
                difficulty=meta["difficulty"],
                description=meta["description"],
                lean_statement=_strip_proof_to_sorry(full_src),
                reference_proof=full_src,
            )
        )
    return items


def get_benchmark(theorem_id: str) -> BenchmarkTheorem:
    """Return a single benchmark theorem by ID or raise KeyError."""
    for item in load_benchmarks():
        if item.id == theorem_id:
            return item
    raise KeyError(f"Unknown benchmark theorem: {theorem_id}")
