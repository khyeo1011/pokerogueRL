#!/usr/bin/env bash
# Start N headless bridge processes on BASE_PORT .. BASE_PORT+N-1. Ctrl-C stops all.
# Usage: scripts/start_server.sh [NUM_ENVS]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NUM_ENVS="${1:-4}"
BASE_PORT="${BASE_PORT:-7700}"

# corepack picks the pnpm version from the cwd's package.json, so run it from inside pokerogue.
cd "$ROOT/pokerogue"
# Each bridge runs in its own process group, killed whole on exit: killing only the pnpm process
# would leave vitest's worker, which holds the port, running.
groups=()
trap 'for g in "${groups[@]}"; do kill -- "-$g" 2>/dev/null || true; done' EXIT
for ((i = 0; i < NUM_ENVS; i++)); do
  BRIDGE_PORT="$((BASE_PORT + i))" COREPACK_ENABLE_DOWNLOAD_PROMPT=0 setsid corepack pnpm exec vitest run \
    --configLoader native --config "$ROOT/bridge/serve/vitest.config.ts" --silent &
  groups+=("$!")
done
wait
