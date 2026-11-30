#!/usr/bin/env bash
# Start N headless bridge processes on BASE_PORT .. BASE_PORT+N-1, restarting any that exits. Ctrl-C stops all.
# Each bridge exits after BRIDGE_MAX_RUNS runs (0: never) and starts again, which bounds its heap.
# Usage: scripts/start_server.sh [NUM_ENVS]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NUM_ENVS="${1:-4}"
BASE_PORT="${BASE_PORT:-7700}"
export BRIDGE_MAX_RUNS="${BRIDGE_MAX_RUNS:-1000}"

# corepack picks the pnpm version from the cwd's package.json, so run it from inside pokerogue.
cd "$ROOT/pokerogue"

# Run the bridge on port $1, and start it again whenever it exits. Each bridge runs in its own process
# group, killed whole on SIGTERM: killing only the pnpm process would leave vitest's worker, which holds
# the port, running.
bridge() {
  local port="$1" group=""
  trap '[[ -n $group ]] && kill -- "-$group" 2>/dev/null; exit 0' TERM
  while true; do
    BRIDGE_PORT="$port" COREPACK_ENABLE_DOWNLOAD_PROMPT=0 setsid corepack pnpm exec vitest run \
      --configLoader native --config "$ROOT/bridge/serve/vitest.config.ts" --silent &
    group="$!"
    local status=0
    wait "$group" || status=$?
    echo "bridge on port $port exited ($status), restarting" >&2
    # 0 is a bridge that played BRIDGE_MAX_RUNS runs. Anything else failed: don't restart in a tight loop.
    [[ $status == 0 ]] || sleep 1
  done
}

loops=()
trap 'kill "${loops[@]}" 2>/dev/null || true; wait' EXIT
for ((i = 0; i < NUM_ENVS; i++)); do
  bridge "$((BASE_PORT + i))" &
  loops+=("$!")
done
wait
