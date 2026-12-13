"""Base miner lifecycle: serve an Axon and keep the metagraph fresh."""

from __future__ import annotations

import logging
import time
from typing import Callable, Optional

from axiomnet.base.neuron import BITTENSOR_ERROR, HAS_BITTENSOR, BittensorBridge, NeuronConfig, bt

logger = logging.getLogger("axiomnet.miner")


class BaseMinerNeuron:
    """Registers the Axon on chain, serves requests and periodically resyncs the metagraph."""

    resync_every_sec = 120

    def __init__(self, config: NeuronConfig) -> None:
        self.config = config
        self.bridge = BittensorBridge(config)

    def serve(
        self,
        forward_fn: Callable,
        blacklist_fn: Optional[Callable] = None,
        priority_fn: Optional[Callable] = None,
    ) -> None:
        """Attach handlers to a live Bittensor Axon (testnet/mainnet only)."""
        if self.config.local_demo or not HAS_BITTENSOR or not self.bridge.wallet:
            raise RuntimeError(f"Live Axon serving needs the Bittensor SDK and local_demo=False ({BITTENSOR_ERROR})")

        axon = bt.Axon(
            wallet=self.bridge.wallet,
            port=self.config.axon_port,
            external_ip=self.config.axon_external_ip,
            external_port=self.config.axon_external_port,
        )
        axon.attach(forward_fn=forward_fn, blacklist_fn=blacklist_fn, priority_fn=priority_fn)
        axon.serve(netuid=self.config.netuid, subtensor=self.bridge.subtensor)
        axon.start()
        logger.info("Axon serving on port %s (netuid %s, uid %s)", self.config.axon_port, self.config.netuid, self.bridge.uid)

        try:
            while True:
                time.sleep(self.resync_every_sec)
                self.bridge.sync_metagraph()
                logger.info("heartbeat: metagraph synced (%d neurons)", len(self.bridge.metagraph.hotkeys))
        except KeyboardInterrupt:
            logger.info("stopping axon")
        finally:
            axon.stop()
