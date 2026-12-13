#!/usr/bin/env bash
# Register AxiomNet on Bittensor testnet and start one miner plus one validator.
#
#   bash scripts/deploy_testnet.sh                       # step 1: create a subnet, note its netuid
#   NETUID=<id> bash scripts/deploy_testnet.sh          # step 2: register, stake, run both neurons
#   DRY_RUN=1 NETUID=<id> bash scripts/deploy_testnet.sh # print every command, call nothing
#
# The subnet id must be the value printed by `btcli subnet create`.
# This script does not invent a Testnet NetUID.
#
# Needs bittensor 9.x/10.x + btcli 9.x (pip install -e ".[bittensor]"), the pinned Lean
# toolchain (bash scripts/setup_lean4.sh) and a funded testnet coldkey with two hotkeys:
#   btcli wallet create --wallet.name axiomnet_owner --wallet.hotkey miner_hot
#   btcli wallet new_hotkey --wallet.name axiomnet_owner --wallet.hotkey val_hot
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

WALLET_NAME="${WALLET_NAME:-axiomnet_owner}"
MINER_HOTKEY="${MINER_HOTKEY:-miner_hot}"
VAL_HOTKEY="${VAL_HOTKEY:-val_hot}"
VAL_STAKE="${VAL_STAKE:-10}"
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
if ! [[ "$VAL_STAKE" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
  die "VAL_STAKE must be a number of TAO (use 0 to skip staking)."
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

MINER_CMD=("${PY}" neurons/miner.py --netuid "${NETUID}" --network test --wallet.name "${WALLET_NAME}"
  --wallet.hotkey "${MINER_HOTKEY}" --axon.port "${AXON_PORT}" --blacklist.no_force_validator_permit)
VALIDATOR_CMD=("${PY}" neurons/validator.py --netuid "${NETUID}" --network test
  --wallet.name "${WALLET_NAME}" --wallet.hotkey "${VAL_HOTKEY}")

print_owner_hints() {
  local id="$1"
  cat <<EOF
Owner follow-ups (run once, see 'btcli subnet --help' for your btcli version):
  btcli subnet start --netuid ${id} ${FLAG} test --wallet.name ${WALLET_NAME}
  btcli sudo set --netuid ${id} --param commit_reveal_weights_enabled --value true ${FLAG} test --wallet.name ${WALLET_NAME}
EOF
}

if [[ "$DRY_RUN" == "1" ]]; then
  echo "DRY_RUN: no btcli calls and no neuron processes."
  echo "AxiomNet does not invent a Testnet NetUID."
  echo "Live runs select --subtensor.network or --network from 'btcli subnet register --help'."
  if [[ -z "$NETUID" ]]; then
    echo "No NETUID is set. Create the subnet, copy the id btcli prints, then re-run."
    echo "btcli subnet create ${FLAG} test --wallet.name ${WALLET_NAME}"
    print_owner_hints "<id>"
    exit 0
  fi
  echo "Would register miner '${MINER_HOTKEY}' and validator '${VAL_HOTKEY}' on netuid ${NETUID}."
  echo "btcli subnet register ${FLAG} test --netuid ${NETUID} --wallet.name ${WALLET_NAME} --wallet.hotkey ${MINER_HOTKEY}"
  echo "btcli subnet register ${FLAG} test --netuid ${NETUID} --wallet.name ${WALLET_NAME} --wallet.hotkey ${VAL_HOTKEY}"
  if [[ "$VAL_STAKE" != "0" ]]; then
    echo "btcli stake add ${FLAG} test --netuid ${NETUID} --wallet.name ${WALLET_NAME} --wallet.hotkey ${VAL_HOTKEY} --amount ${VAL_STAKE}"
  fi
  echo "${MINER_CMD[*]} > logs/miner.log 2>&1 &"
  echo "${VALIDATOR_CMD[*]} | tee logs/validator.log"
  exit 0
fi

if ! command -v btcli >/dev/null 2>&1; then
  die "btcli is not installed. Run: pip install -e \".[bittensor]\" (bittensor>=9,<11, bittensor-cli>=9,<10)."
fi

if [[ -z "$NETUID" ]]; then
  echo "=== AxiomNet Testnet Deployment ==="
  echo "No NETUID is set. AxiomNet will not guess one."
  echo "Creating a subnet. When btcli prints the new NetUID, re-run:"
  echo "  NETUID=<assigned_id> bash scripts/deploy_testnet.sh"
  btcli subnet create "${FLAG}" test --wallet.name "${WALLET_NAME}"
  print_owner_hints "<id>"
  exit 0
fi

if ! command -v lean >/dev/null 2>&1 && [[ ! -x "$HOME/.elan/bin/lean" ]]; then
  die "lean is not installed. Run: bash scripts/setup_lean4.sh (live validators refuse to score without the Lean kernel)."
fi

echo "=== AxiomNet Testnet Deployment on NetUID=${NETUID} ==="
btcli subnet register "${FLAG}" test --netuid "${NETUID}" --wallet.name "${WALLET_NAME}" --wallet.hotkey "${MINER_HOTKEY}"
btcli subnet register "${FLAG}" test --netuid "${NETUID}" --wallet.name "${WALLET_NAME}" --wallet.hotkey "${VAL_HOTKEY}"
if [[ "$VAL_STAKE" != "0" ]]; then
  echo "Staking ${VAL_STAKE} TAO on the validator hotkey (needed for a validator permit)."
  btcli stake add "${FLAG}" test --netuid "${NETUID}" --wallet.name "${WALLET_NAME}" --wallet.hotkey "${VAL_HOTKEY}" --amount "${VAL_STAKE}"
fi

miner_pid=""
cleanup() {
  if [[ -n "$miner_pid" ]] && kill -0 "$miner_pid" 2>/dev/null; then
    kill "$miner_pid" 2>/dev/null || true
    wait "$miner_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

mkdir -p logs
# A fresh subnet assigns validator permits only at the next epoch, so the miner accepts
# registered callers without a permit here. Drop --blacklist.no_force_validator_permit later.
"${MINER_CMD[@]}" > logs/miner.log 2>&1 &
miner_pid=$!
sleep 2
if ! kill -0 "$miner_pid" 2>/dev/null; then
  tail -n 20 logs/miner.log >&2 || true
  die "Miner exited immediately (see logs/miner.log). Validator was not started."
fi
echo "Miner running in the background (pid ${miner_pid}, logs/miner.log)."
"${VALIDATOR_CMD[@]}" 2>&1 | tee logs/validator.log
