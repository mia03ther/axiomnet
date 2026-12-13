"""
Bittensor SDK bridge (wallet, subtensor, metagraph, weights) with an offline fallback.

Supported SDK: ``bittensor>=9,<11``. bittensor 11 merged SDK and CLI and removed
``Axon``/``Dendrite``/``Synapse``; the live neurons detect that and explain how to fix it,
while the local demo, API, MCP server and tests never need the SDK.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple

logger = logging.getLogger("axiomnet")

BITTENSOR_ERROR: Optional[str] = None
try:
    import bittensor as bt  # type: ignore

    _ = (bt.Wallet, bt.Subtensor, bt.Axon, bt.Dendrite)
    HAS_BITTENSOR = True
except ImportError:  # pragma: no cover - depends on the environment
    bt = None
    HAS_BITTENSOR = False
    BITTENSOR_ERROR = "bittensor is not installed (pip install -e \".[bittensor]\")"
except AttributeError:  # pragma: no cover - bittensor>=11
    bt = None
    HAS_BITTENSOR = False
    BITTENSOR_ERROR = (
        "installed bittensor has no Axon/Dendrite (bittensor>=11). "
        "Install the supported SDK: pip install \"bittensor>=9,<11\" \"bittensor-cli>=9,<10\""
    )


@dataclass
class NeuronConfig:
    """Runtime configuration for AxiomNet miners and validators."""

    netuid: Optional[int] = None
    network: str = "test"  # "test" | "finney" | "local" | ws:// endpoint
    wallet_name: str = "default"
    wallet_hotkey: str = "default"
    axon_port: int = 8091
    axon_external_ip: Optional[str] = None
    axon_external_port: Optional[int] = None
    epoch_length_sec: int = 12
    local_demo: bool = False
    query_timeout_sec: float = 20.0
    sample_size: int = 32
    weights_interval_sec: int = 300
    ema_alpha: float = 0.1
    max_compile_ms: int = 10000
    state_dir: str = "~/.axiomnet"
    allow_simulated_verifier: bool = False
    allow_non_registered: bool = False
    force_validator_permit: bool = True


def require_explicit_netuid(netuid: Optional[int], *, local_demo: bool) -> Optional[int]:
    """
    Reject live startup without a subnet id. AxiomNet does not invent a Testnet NetUID:
    use the id ``btcli subnet create`` printed. Local demos may omit it.
    """
    if local_demo:
        return netuid
    if netuid is None:
        raise ValueError(
            "Refusing to start without --netuid. Pass the Testnet NetUID assigned when the subnet was created. "
            "AxiomNet does not invent a Testnet NetUID."
        )
    if netuid < 0:
        raise ValueError(
            f"Invalid netuid {netuid}. NetUID must be the non-negative integer assigned at subnet creation."
        )
    return netuid


def normalize_extrinsic_result(result: Any) -> Tuple[bool, str]:
    """Accept SDK v9 ``(bool, str)`` tuples and SDK v10 ``ExtrinsicResponse`` objects."""
    if isinstance(result, tuple):
        ok = bool(result[0]) if result else False
        return ok, str(result[1]) if len(result) > 1 else ""
    if hasattr(result, "success"):
        message = getattr(result, "message", None) or getattr(result, "error", None) or ""
        return bool(getattr(result, "success")), str(message)
    return bool(result), ""


class BittensorBridge:
    """Thin wrapper around Wallet / Subtensor / Metagraph; inert in ``local_demo`` mode."""

    def __init__(self, config: NeuronConfig) -> None:
        self.config = config
        self.wallet = None
        self.subtensor = None
        self.metagraph = None
        self.uid: Optional[int] = None
        self._last_weights_ts = 0.0

        if config.local_demo:
            return
        require_explicit_netuid(config.netuid, local_demo=False)
        if not HAS_BITTENSOR:
            raise RuntimeError(f"Live mode needs the Bittensor SDK: {BITTENSOR_ERROR}")

        self.wallet = bt.Wallet(name=config.wallet_name, hotkey=config.wallet_hotkey)
        self.subtensor = bt.Subtensor(network=config.network)
        self.metagraph = self.subtensor.metagraph(netuid=config.netuid)
        hotkey_ss58 = self.wallet.hotkey.ss58_address
        if hotkey_ss58 not in list(self.metagraph.hotkeys):
            raise RuntimeError(
                f"Hotkey {hotkey_ss58} is not registered on netuid {config.netuid} ({config.network}). "
                f"Run: btcli subnet register --netuid {config.netuid} --network {config.network} "
                f"--wallet.name {config.wallet_name} --wallet.hotkey {config.wallet_hotkey}"
            )
        self.uid = list(self.metagraph.hotkeys).index(hotkey_ss58)

    def sync_metagraph(self) -> None:
        if self.config.local_demo or self.subtensor is None:
            return
        try:
            self.metagraph = self.subtensor.metagraph(netuid=self.config.netuid)
        except Exception as exc:  # keep the previous snapshot on transient RPC errors
            logger.warning("metagraph sync failed: %s", exc)

    def can_set_weights(self) -> bool:
        """Respect the chain's weights rate limit (falls back to a local timer)."""
        if self.config.local_demo or self.subtensor is None or self.uid is None:
            return False
        try:
            since = self.subtensor.blocks_since_last_update(netuid=self.config.netuid, uid=self.uid)
            limit = self.subtensor.weights_rate_limit(netuid=self.config.netuid)
            if since is not None and limit is not None:
                return int(since) > int(limit)
        except Exception as exc:
            logger.debug("rate-limit query unavailable (%s); using local timer", exc)
        return time.time() - self._last_weights_ts >= self.config.weights_interval_sec

    def set_weights(self, uids: Sequence[int], weights: Sequence[float]) -> Tuple[bool, str]:
        """
        Submit weights. On subnets with ``commit_reveal_weights_enabled`` the SDK/chain
        encrypts them with drand timelock automatically (commit-reveal v3/v4).
        """
        if self.config.local_demo or not self.subtensor or not self.wallet:
            return True, "local_demo: weights not submitted"

        uid_list: List[int] = [int(u) for u in uids]
        weight_list: List[float] = [float(w) for w in weights]
        try:  # respect min_allowed_weights / max_weight_limit when the helper exists
            import numpy as np
            from bittensor.utils.weight_utils import process_weights_for_netuid  # type: ignore

            p_uids, p_weights = process_weights_for_netuid(
                uids=np.array(uid_list, dtype=np.int64),
                weights=np.array(weight_list, dtype=np.float32),
                netuid=self.config.netuid,
                subtensor=self.subtensor,
                metagraph=self.metagraph,
            )
            uid_list = [int(u) for u in list(p_uids)]
            weight_list = [float(w) for w in list(p_weights)]
        except Exception as exc:
            logger.debug("process_weights_for_netuid unavailable (%s); sending raw weights", exc)

        if not uid_list:
            return False, "no weights to set"
        try:
            result = self.subtensor.set_weights(
                wallet=self.wallet,
                netuid=self.config.netuid,
                uids=uid_list,
                weights=weight_list,
                wait_for_inclusion=True,
                wait_for_finalization=False,
            )
        except Exception as exc:  # RPC hiccups: report and retry on the next step
            return False, f"set_weights raised {type(exc).__name__}: {exc}"
        ok, message = normalize_extrinsic_result(result)
        if ok:
            self._last_weights_ts = time.time()
        return ok, message

    # Backwards-compatible name used by older code.
    def commit_weights(self, uids: List[int], weights: List[float]) -> Tuple[bool, str]:
        return self.set_weights(uids, weights)
