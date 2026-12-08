#!/usr/bin/env bash
# How the numbers of 2026-12-07-training-speed.md were made. A record, not a pipeline. Each bench needs 16 fresh
# bridges of the model's layout: the old bridge (OBS_DIM 2382) from a git worktree of main at 5c486a6 in
# runs/wt-old, with pokerogue/ a symlink to this checkout's; main's bridge (2606) from this checkout.
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
S=$R/runs/speed
mkdir -p $S

# On the old bridges: warm-s3 seed 1e6 (runs/wt-old/runs/20261207-153748), final and 100k.
(cd $R/runs/wt-old
d=runs/20261207-153748
uv run python $R/notes/2026-12-07-training-speed/bench.py $d/model.zip $S/old-final.npz --seconds 240
uv run python $R/notes/2026-12-07-training-speed/bench.py $d/checkpoints/model_100000_steps.zip $S/old-100k.npz --seconds 240
uv run python $R/notes/2026-12-07-training-speed/update.py $R/runs/20261206-135622/model.zip)

# On main's bridges: C seed 0, final and 100k, and the update time of its network.
cd $R
d=runs/20261207-004047
uv run python notes/2026-12-07-training-speed/bench.py $d/model.zip $S/new-final.npz --seconds 240
uv run python notes/2026-12-07-training-speed/bench.py $d/checkpoints/model_100000_steps.zip $S/new-100k.npz --seconds 240
uv run python notes/2026-12-07-training-speed/update.py $d/model.zip
