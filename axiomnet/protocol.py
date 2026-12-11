"""Wire protocol definitions for AxiomNet (compatible with bittensor.Synapse)."""

from __future__ import annotations

from typing import Dict, List, Optional

try:
    import bittensor as bt  # type: ignore

    _BaseSynapse = bt.Synapse
    BITTENSOR_AVAILABLE = True
except ImportError:  # pragma: no cover - standalone fallback when bittensor SDK isn't installed
    from pydantic import BaseModel

    class _FallbackSynapse(BaseModel):
        """Lightweight standalone Synapse drop-in for local simulation and CI tests."""

        model_config = {"extra": "allow"}

    _BaseSynapse = _FallbackSynapse
    BITTENSOR_AVAILABLE = False


class FormalTheoremSynapse(_BaseSynapse):
    """
    Protocol packet broadcast by Validators to Miners and returned with formal proofs.

    Supports two-phase Commit-Reveal to prevent miner front-running / proof copying:
      - Phase 1 (Commit): Miner sets `proof_commitment = SHA256(normalized_proof + hotkey + salt)`
      - Phase 2 (Reveal): Miner sets `proof_code`, `salt`, and `miner_hotkey`
    """

    # Validator -> Miner inputs
    task_id: str = ""
    theorem_name: str = ""
    lean_statement: str = ""
    difficulty: str = "medium"
    max_compile_ms: int = 3000
    phase: str = "reveal"  # "commit" | "reveal"
    epoch: int = 1

    # Miner -> Validator outputs
    proof_commitment: Optional[str] = None
    proof_code: Optional[str] = None
    salt: Optional[str] = None
    miner_hotkey: Optional[str] = None
    search_strategy: Optional[str] = None
    declared_tactics: List[str] = []

    def deserialize(self) -> Dict[str, Optional[str]]:
        """Extract miner response payload for validator verification."""
        return {
            "task_id": self.task_id,
            "theorem_name": self.theorem_name,
            "proof_commitment": self.proof_commitment,
            "proof_code": self.proof_code,
            "salt": self.salt,
            "miner_hotkey": self.miner_hotkey,
            "search_strategy": self.search_strategy,
        }
