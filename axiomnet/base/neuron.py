"""Shared Bittensor SDK connection and configuration helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

try:
    import bittensor as bt  # type: ignore

    HAS_BITTENSOR = True
except ImportError:  # pragma: no cover
    bt = None
    HAS_BITTENSOR = False


@dataclass
class NeuronConfig:
    """Runtime configuration for AxiomNet Miner or Validator neurons."""

    netuid: Optional[int] = None
    network: str = "test"  # "test" | "finney" | "local"
    wallet_name: str = "default"
    wallet_hotkey: str = "default"
    axon_port: int = 8091
    epoch_length_sec: int = 12
    local_demo: bool = False


def require_explicit_netuid(netuid: Optional[int], *, local_demo: bool) -> Optional[int]:
    """Reject live startup when no subnet id was provided.

    AxiomNet does not invent a Testnet NetUID. Local demos may omit it.
    Callers that already know the id assigned by ``btcli subnet create`` pass it through.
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


class BittensorBridge:
    """
    Thin wrapper around Bittensor's Wallet, Subtensor, and Metagraph primitives.

    Falls back gracefully when running offline tests or local simulation mode without a
    funded wallet or subtensor node.
    """

    def __init__(self, config: NeuronConfig) -> None:
        self.config = config
        self.wallet = None
        self.subtensor = None
        self.metagraph = None
        self.uid: Optional[int] = None

        if not config.local_demo and HAS_BITTENSOR:
            if config.netuid is None:
                raise ValueError(
                    "Refusing to connect without a NetUID. Pass the id assigned when the subnet was created. "
                    "AxiomNet does not invent a Testnet NetUID."
                )
            self.wallet = bt.Wallet(name=config.wallet_name, hotkey=config.wallet_hotkey)
            self.subtensor = bt.Subtensor(network=config.network)
            self.metagraph = self.subtensor.metagraph(netuid=config.netuid)
            hotkey_ss58 = self.wallet.hotkey.ss58_address
            if hotkey_ss58 in self.metagraph.hotkeys:
                self.uid = self.metagraph.hotkeys.index(hotkey_ss58)

    def commit_weights(self, uids: List[int], weights: List[float]) -> tuple[bool, str]:
        """
        Submit normalized weights to Subtensor.

        On modern Bittensor SDK / Subtensor subnets with commit-reveal enabled,
        `subtensor.set_weights` automatically encrypts the weight vector with `drand`
        timelock encryption (`commit_timelocked_weights`).
        """
        if self.config.local_demo or not self.subtensor or not self.wallet:
            return True, "local_sim_drand_commit_ok"

        return self.subtensor.set_weights(
            wallet=self.wallet,
            netuid=self.config.netuid,
            uids=uids,
            weights=weights,
            wait_for_inclusion=True,
        )
