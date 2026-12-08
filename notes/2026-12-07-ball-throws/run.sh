#!/usr/bin/env bash
# How the throws of 2026-12-07-ball-throws.md were recorded. A record, not a pipeline. Each balls.py run needs
# 16 bridges of the model's layout: warm-s3 (OBS_DIM 2382) on the old bridge, from a git worktree of main at
# 5c486a6 in runs/wt-old; C and T on main's bridge; "fixed" on the bridge of fix/capture-shake-checks, from a
# worktree of it in runs/wt-catch. Both worktrees have pokerogue/ as a symlink to this checkout's.
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
B=$R/runs/balls
mkdir -p $B

(cd $R/runs/wt-old && uv run python $R/notes/2026-12-07-ball-throws/balls.py $R/runs/20261206-135622/model.zip $B/warm-s3-2m-s0.npz)

# main's bridges
cd $R
uv run python notes/2026-12-07-ball-throws/balls.py runs/20261207-004047/model.zip $B/C2m-s0.npz
uv run python notes/2026-12-07-ball-throws/balls.py runs/20261207-100630/model.zip $B/C2m-s1.npz
uv run python notes/2026-12-07-ball-throws/balls.py runs/20261207-171110/model.zip $B/T2m-s0.npz

# the fix's bridges (started from runs/wt-catch)
uv run python notes/2026-12-07-ball-throws/balls.py runs/20261207-171110/model.zip $B/T2m-s0-fixed.npz

uv run python notes/2026-12-07-ball-throws/analyze.py warm-s3=$B/warm-s3-2m-s0.npz C-s0=$B/C2m-s0.npz \
  C-s1=$B/C2m-s1.npz T=$B/T2m-s0.npz T-fixed=$B/T2m-s0-fixed.npz
