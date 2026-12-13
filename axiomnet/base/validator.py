"""Base validator lifecycle: one task per step, never crash on a transient error."""

from __future__ import annotations

import logging
import time
import traceback
from typing import Callable

from axiomnet.base.neuron import BITTENSOR_ERROR, HAS_BITTENSOR, BittensorBridge, NeuronConfig, bt

logger = logging.getLogger("axiomnet.validator")


class BaseValidatorNeuron:
    """Owns the Dendrite, resyncs the metagraph each step and keeps looping on errors."""

    def __init__(self, config: NeuronConfig) -> None:
        self.config = config
        self.bridge = BittensorBridge(config)
        self.step = 0
        self.dendrite = None

    def run_loop(self, step_fn: Callable[[int], None]) -> None:
        if self.config.local_demo or not HAS_BITTENSOR or not self.bridge.subtensor:
            raise RuntimeError(f"Live validator loop needs the Bittensor SDK and local_demo=False ({BITTENSOR_ERROR})")

        self.dendrite = bt.Dendrite(wallet=self.bridge.wallet)
        try:
            while True:
                self.step += 1
                started = time.time()
                try:
                    self.bridge.sync_metagraph()
                    step_fn(self.step)
                except KeyboardInterrupt:
                    raise
                except Exception:  # log and keep validating; one bad step must not stop the neuron
                    logger.error("step %d failed:\n%s", self.step, traceback.format_exc())
                elapsed = time.time() - started
                time.sleep(max(1.0, self.config.epoch_length_sec - elapsed))
        except KeyboardInterrupt:
            logger.info("validator stopped")
