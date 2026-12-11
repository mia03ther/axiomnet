#!/usr/bin/env bash
set -euo pipefail

# Deploy AxiomNet to Bittensor Testnet (requires Python 3.11/3.12 + funded test TAO wallet)
WALLET_NAME="${WALLET_NAME:-axiomnet_owner}"
MINER_HOTKEY="${MINER_HOTKEY:-miner_hot}"
VAL_HOTKEY="${VAL_HOTKEY:-val_hot}"
NETUID="${NETUID:-}"

echo "=== AxiomNet Testnet Deployment Script ==="
if [ -z "$NETUID" ]; then
  echo "Step 1: Registering new Subnet on Bittensor Testnet..."
  btcli subnet create --network test --wallet.name "$WALLET_NAME"
  echo "Update NETUID=<assigned_id> and re-run to register neurons and start loops."
  exit 0
fi

echo "Step 2: Registering Miner and Validator hotkeys on NetUID=$NETUID..."
btcli subnet register --network test --netuid "$NETUID" --wallet.name "$WALLET_NAME" --wallet.hotkey "$MINER_HOTKEY"
btcli subnet register --network test --netuid "$NETUID" --wallet.name "$WALLET_NAME" --wallet.hotkey "$VAL_HOTKEY"

echo "Step 3: Starting Miner and Validator processes..."
python neurons/miner.py --netuid "$NETUID" --network test --wallet.name "$WALLET_NAME" --wallet.hotkey "$MINER_HOTKEY" --axon.port 8091 &
python neurons/validator.py --netuid "$NETUID" --network test --wallet.name "$WALLET_NAME" --wallet.hotkey "$VAL_HOTKEY"
