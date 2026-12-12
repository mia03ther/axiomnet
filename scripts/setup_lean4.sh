#!/usr/bin/env bash
set -euo pipefail

# Install elan + Lean 4 toolchain for deterministic --trust=0 kernel verification
if ! command -v elan >/dev/null 2>&1; then
  echo "Installing elan (Lean 4 toolchain manager)..."
  curl https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh -sSf | sh -s -- -y --default-toolchain leanprover/lean4:stable
fi

export PATH="$HOME/.elan/bin:$PATH"
if locale -a 2>/dev/null | grep -qiE '^c\.utf-?8$'; then
  export LANG="${LANG:-C.UTF-8}"
  export LC_ALL="${LC_ALL:-C.UTF-8}"
fi
lean --version
echo "Verifying built-in Lean 4 benchmark theorems..."
for f in benchmarks/theorems/*.lean; do
  echo "Checking $f..."
  lean --trust=0 "$f"
done
echo "All Lean 4 theorems verified cleanly!"
