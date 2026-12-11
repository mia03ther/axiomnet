"""Base Miner lifecycle abstraction."""

from __future__ import annotations

import time
from typing import Callable

from axiomnet.base.neuron import BittensorBridge, HAS_BITTENSOR, NeuronConfig, bt
from axiomnet.protocol import FormalTheoremSynapse


class BaseMinerNeuron:
    """Manages Axon server registration and continuous Miner heartbeats."""

    def __init__(self, config: NeuronConfig) -> None:
        self.config = config
        self.bridge = BittensorBridge(config)

    def serve(self, forward_fn: Callable[[FormalTheoremSynapse], FormalTheoremSynapse]) -> None:
        """Attach `forward_fn` to a live Bittensor Axon when configured for Testnet/Mainnet."""
        if self.config.local_demo or not HAS_BITTENSOR or not self.bridge.wallet:
            raise RuntimeError("Live Axon serving requires `bittensor` SDK and `local_demo=False`.")

        axon = bt.Axon(wallet=self.bridge.wallet, port=self.config.axon_port)
        axon.attach(forward_fn=forward_fn)
        axon.serve(netuid=self.config.netuid, subtensor=self.bridge.subtensor)
        axon.start()

        try:
            while True:
                time.sleep(self.config.epoch_length_sec)
        except KeyboardInterrupt:
            axon.stop()
