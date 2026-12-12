#!/usr/bin/env bash
# Register AxiomNet on Bittensor testnet and start one miner plus one validator.
# The subnet id must be the value printed by `btcli subnet create`.
# This script does not invent a Testnet NetUID.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WALLET_NAME="${WALLET_NAME:-axiomnet_owner}"
MINER_HOTKEY="${MINER_HOTKEY:-miner_hot}"
VAL_HOTKEY="${VAL_HOTKEY:-val_hot}"
NETUID="${NETUID:-}"
DRY_RUN="${DRY_RUN:-0}"
AXON_PORT="${AXON_PORT:-8091}"

if [[ -n "${PYTHON:-}" ]]; then
  PY="$PYTHON"
elif command -v python3 >/dev/null 2>&1; then
  PY="python3"
else
  PY="python"
fi

die() {
  echo "error: $*" >&2
  exit 1
}

if [[ -n "$NETUID" ]]; then
  if ! [[ "$NETUID" =~ ^[0-9]+$ ]]; then
    die "NETUID must be the non-negative integer assigned by 'btcli subnet create'. Refusing '$NETUID'. AxiomNet does not invent a Testnet NetUID."
  fi
  # Force base 10 so values such as 08 are not parsed as octal.
  NETUID="$((10#$NETUID))"
fi

network_flag() {
  local help_text
  help_text="$(btcli subnet register --help 2>&1 || true)"
  if grep -q -- "--subtensor.network" <<<"$help_text"; then
    printf '%s\n' "--subtensor.network"
  else
    printf '%s\n' "--network"
  fi
}

if [[ "$DRY_RUN" == "1" || ! -x "$(command -v btcli || true)" ]]; then
  FLAG="--subtensor.network"
else
  FLAG="$(network_flag)"
fi

if [[ "$DRY_RUN" == "1" ]]; then
  echo "DRY_RUN: no btcli calls and no neuron processes."
  echo "AxiomNet does not invent a Testnet NetUID."
  echo "Live runs select --subtensor.network or --network from 'btcli subnet register --help'."
  if [[ -z "$NETUID" ]]; then
    echo "No NETUID is set. Create the subnet, copy the id btcli prints, then re-run."
    echo "btcli subnet create ${FLAG} test --wallet.name ${WALLET_NAME}"
    exit 0
  fi
  echo "Would register miner '${MINER_HOTKEY}' and validator '${VAL_HOTKEY}' on netuid ${NETUID}."
  echo "btcli subnet register ${FLAG} test --netuid ${NETUID} --wallet.name ${WALLET_NAME} --wallet.hotkey ${MINER_HOTKEY}"
  echo "btcli subnet register ${FLAG} test --netuid ${NETUID} --wallet.name ${WALLET_NAME} --wallet.hotkey ${VAL_HOTKEY}"
  echo "${PY} neurons/miner.py --netuid ${NETUID} --network test --wallet.name ${WALLET_NAME} --wallet.hotkey ${MINER_HOTKEY} --axon.port ${AXON_PORT}"
  echo "${PY} neurons/validator.py --netuid ${NETUID} --network test --wallet.name ${WALLET_NAME} --wallet.hotkey ${VAL_HOTKEY}"
  exit 0
fi

if ! command -v btcli >/dev/null 2>&1; then
  die "btcli is not installed. Install the Bittensor CLI, create the subnet, then re-run with NETUID set to the assigned id."
fi

if [[ -z "$NETUID" ]]; then
  echo "=== AxiomNet Testnet Deployment ==="
  echo "No NETUID is set. AxiomNet will not guess one."
  echo "Creating a subnet. When btcli prints the new NetUID, re-run:"
  echo "  NETUID=<assigned_id> bash scripts/deploy_testnet.sh"
  btcli subnet create "${FLAG}" test --wallet.name "${WALLET_NAME}"
  exit 0
fi

echo "=== AxiomNet Testnet Deployment on NetUID=${NETUID} ==="
btcli subnet register "${FLAG}" test --netuid "${NETUID}" --wallet.name "${WALLET_NAME}" --wallet.hotkey "${MINER_HOTKEY}"
btcli subnet register "${FLAG}" test --netuid "${NETUID}" --wallet.name "${WALLET_NAME}" --wallet.hotkey "${VAL_HOTKEY}"

miner_pid=""
cleanup() {
  if [[ -n "$miner_pid" ]] && kill -0 "$miner_pid" 2>/dev/null; then
    kill "$miner_pid" 2>/dev/null || true
    wait "$miner_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

"${PY}" neurons/miner.py --netuid "${NETUID}" --network test --wallet.name "${WALLET_NAME}" --wallet.hotkey "${MINER_HOTKEY}" --axon.port "${AXON_PORT}" &
miner_pid=$!
sleep 1
if ! kill -0 "$miner_pid" 2>/dev/null; then
  die "Miner exited immediately. Validator was not started."
fi
"${PY}" neurons/validator.py --netuid "${NETUID}" --network test --wallet.name "${WALLET_NAME}" --wallet.hotkey "${VAL_HOTKEY}"
