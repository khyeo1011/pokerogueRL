#!/usr/bin/env bash
# How the logs, warm start and runs of 2026-12-07-train-seed-start.md were made. A record, not a pipeline:
# run dirs are named by start time. The logs need the old bridge (OBS_DIM 2382, the models that play them are
# from before the move data): a git worktree of main at 5c486a6 in runs/wt-old, with pokerogue/ a symlink to
# this checkout's, and 16 bridges started from it. Everything else runs on main's bridge (2606).
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
L=$R/runs/train-seed-start
mkdir -p $L

# The same six model x mode pairs as the wave-8 logs (2026-12-05-rival-fight/run.sh), on train-3000000..3000999
# and every wave: 9% of the command decisions, about as many states as the wave-8 logs held.
(cd $R/runs/wt-old
for t in old:20261204-100000 p01:20261204-192409 p05:20261205-014255; do
  uv run python $R/notes/2026-12-07-train-seed-start/log_states.py "$R/runs/${t#*:}/model.zip" "$L/${t%%:*}-argmax.npz" --keep 0.09
  uv run python $R/notes/2026-12-07-train-seed-start/log_states.py "$R/runs/${t#*:}/model.zip" "$L/${t%%:*}-t1.npz" --keep 0.09 --sample
done)

# Warm start T: 2026-12-06-move-data's C (spread 3, no move ID) on these logs. Its picks against C's.
cd $R
uv run python notes/2026-12-06-move-data/warmstart.py --spread 3 --no-move-id $L/warm-s3-T.zip $L/*.npz
for logs in "runs/rival-fight/*.npz" "$L/*.npz"; do
  uv run python notes/2026-12-07-train-seed-start/picks.py --models runs/move-data/warm-s3-C.zip $L/warm-s3-T.zip --logs $logs
done

# PPO 2M from T, seeds 0 and 1000000, evals at 500k, 1M, 1.5M and the final; then against C's two seeds.
for s in 0 1000000; do
  scripts/train.sh 16 --resume $L/warm-s3-T.zip --timesteps 2000000 --seed $s
  d=$(ls -d runs/2026* | tail -1)
  CK=($d/checkpoints/model_{500000,1000000,1500000}_steps.zip $d/model.zip)
  uv run pokerogue-eval --num-envs 16 "${CK[@]}" > $d/eval.txt
  uv run pokerogue-eval --num-envs 16 --stochastic "${CK[@]}" > $d/eval-stochastic.txt
done
uv run python notes/2026-12-06-move-data/arms.py runs/20261207-004047 runs/20261207-100630 \
  runs/20261207-171110 runs/20261207-181645
