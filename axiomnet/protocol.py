"""
Wire protocol for AxiomNet.

``FormalTheoremSynapse`` subclasses ``bittensor.Synapse`` when a compatible SDK
(bittensor 9.x / 10.x) is installed and falls back to a plain pydantic model otherwise,
so local demos and tests never need the SDK.

NOTE: this module intentionally does not use ``from __future__ import annotations``;
bittensor's Axon inspects real (non-string) type annotations.
"""

from typing import Dict, List, Optional

BITTENSOR_IMPORT_ERROR: Optional[str] = None
try:
    import bittensor as bt  # type: ignore

    _BaseSynapse = bt.Synapse
    BITTENSOR_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on the environment
    _BaseSynapse = None
    BITTENSOR_AVAILABLE = False
    BITTENSOR_IMPORT_ERROR = "bittensor is not installed"
except AttributeError:  # pragma: no cover - bittensor>=11 removed Synapse/Axon/Dendrite
    _BaseSynapse = None
    BITTENSOR_AVAILABLE = False
    BITTENSOR_IMPORT_ERROR = (
        "the installed bittensor has no Synapse/Axon/Dendrite (bittensor>=11); "
        "install the supported SDK with: pip install \"bittensor>=9,<11\""
    )

if _BaseSynapse is None:
    from pydantic import BaseModel

    class _FallbackSynapse(BaseModel):
        """Standalone Synapse stand-in for local simulation and CI."""

        model_config = {"extra": "allow"}

    _BaseSynapse = _FallbackSynapse


class FormalTheoremSynapse(_BaseSynapse):
    """
    Validator -> miner challenge and miner -> validator answer.

    Two-phase commit-reveal (both phases carry the same ``task_id``):

    * ``phase="commit"``: the miner solves the theorem and returns only
      ``proof_commitment = SHA256("axiomnet-commit-v1" | task_id | SHA256(body) | hotkey | salt)``.
    * ``phase="reveal"`` (sent only to miners that committed in time): the miner returns
      ``proof_code`` and ``salt``. The validator recomputes the commitment with the miner's
      *registered* hotkey; any mismatch scores 0.

    ``proof_code`` must be a single ``theorem ... := by <tactics>`` declaration. The
    validator re-attaches the tactic body to its own copy of ``lean_statement`` before
    running the Lean kernel, so changing the statement never helps.
    """

    # Validator -> Miner inputs
    task_id: str = ""
    theorem_name: str = ""
    lean_statement: str = ""
    difficulty: str = "medium"
    max_compile_ms: int = 10000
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
        """Miner response payload as a dict (validators query with ``deserialize=False``)."""
        return {
            "task_id": self.task_id,
            "theorem_name": self.theorem_name,
            "proof_commitment": self.proof_commitment,
            "proof_code": self.proof_code,
            "salt": self.salt,
            "miner_hotkey": self.miner_hotkey,
            "search_strategy": self.search_strategy,
        }
