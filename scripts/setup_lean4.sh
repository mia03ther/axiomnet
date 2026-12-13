#!/usr/bin/env bash
# Install elan + the pinned Lean 4 toolchain, then check every benchmark and the attack
# corpus with the real kernel (scripts/verify_benchmarks.py --require-lean).
set -euo pipefail
cd "$(dirname "$0")/.."

TOOLCHAIN="$(tr -d '[:space:]' < lean-toolchain)"
if ! command -v elan >/dev/null 2>&1; then
  echo "Installing elan (Lean toolchain manager) with ${TOOLCHAIN}..."
  curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh \
    | sh -s -- -y --default-toolchain "${TOOLCHAIN}"
fi
export PATH="$HOME/.elan/bin:$PATH"
if locale -a 2>/dev/null | grep -qiE '^c\.utf-?8$'; then
  export LANG="${LANG:-C.UTF-8}"
  export LC_ALL="${LC_ALL:-C.UTF-8}"
fi
elan toolchain install "${TOOLCHAIN}"
elan default "${TOOLCHAIN}"
lean --version

PY="$(command -v python3 || command -v python)"
"${PY}" scripts/verify_benchmarks.py --require-lean
