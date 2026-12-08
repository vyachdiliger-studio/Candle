#!/usr/bin/env bash
# Forced command for the restricted CI deploy key. The Python entry point locks
# the Docker daemon BEFORE updating the checkout, then pins both release images.
set -euo pipefail
SHA="${SSH_ORIGINAL_COMMAND:-${1:-}}"
if [[ ! "$SHA" =~ ^[0-9a-f]{40}$ ]]; then
  echo "usage: candle-deploy <full commit sha>" >&2
  exit 2
fi
cd /srv/candle/Candle
exec python3 deploy/ops.py deploy "$SHA"
