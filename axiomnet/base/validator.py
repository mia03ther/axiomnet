"""Base Validator lifecycle abstraction."""

from __future__ import annotations

import time
from typing import Callable

from axiomnet.base.neuron import BittensorBridge, HAS_BITTENSOR, NeuronConfig, bt


class BaseValidatorNeuron:
    """Manages Metagraph synchronization, epoch loop, and on-chain weight updates."""

    def __init__(self, config: NeuronConfig) -> None:
        self.config = config
        self.bridge = BittensorBridge(config)
        self.step = 0

    def run_loop(self, step_fn: Callable[[int], None]) -> None:
        """Continuously run validator evaluation steps and resync metagraph."""
        if self.config.local_demo or not HAS_BITTENSOR or not self.bridge.subtensor:
            raise RuntimeError("Live validator loop requires `bittensor` SDK and `local_demo=False`.")

        dendrite = bt.Dendrite(wallet=self.bridge.wallet)
        try:
            while True:
                self.step += 1
                self.bridge.metagraph = self.bridge.subtensor.metagraph(netuid=self.config.netuid)
                step_fn(self.step)
                time.sleep(self.config.epoch_length_sec)
        except KeyboardInterrupt:
            del dendrite
