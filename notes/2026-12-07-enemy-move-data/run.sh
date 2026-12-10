#!/usr/bin/env bash
# How the warm start and runs of 2026-12-07-enemy-move-data.md were made. A record, not a pipeline: run dirs are
# named by start time. Runs on this branch's bridge (OBS_DIM 2670). The logs are 2026-12-07-train-seed-start's
# (runs/train-seed-start/*.npz, 2382 layout), converted by convert.py.
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
E=$R/runs/enemy-move-data
mkdir -p $E
cd $R

# The converter against the bridge: random play, each observation stripped to 2606 and converted back.
(cd notes/2026-12-07-enemy-move-data && uv run python check_convert.py 2000)

# Warm start E: T's recipe (spread 3, no move ID) on T's logs, in the 2670 layout.
uv run python notes/2026-12-07-enemy-move-data/warmstart.py --spread 3 --no-move-id $E/warm-s3-E.zip \
  runs/train-seed-start/*.npz

# PPO 2M from E, seeds 0 and 1000000, evals at 500k, 1M, 1.5M and the final.
for s in 0 1000000; do
  scripts/train.sh 16 --resume $E/warm-s3-E.zip --timesteps 2000000 --seed $s
  d=$(ls -d runs/2026* | tail -1)
  CK=($d/checkpoints/model_{500000,1000000,1500000}_steps.zip $d/model.zip)
  uv run pokerogue-eval --num-envs 16 "${CK[@]}" > $d/eval.txt
  uv run pokerogue-eval --num-envs 16 --stochastic "${CK[@]}" > $d/eval-stochastic.txt
done

# Against T's two seeds (main checkout's runs/20261207-171110 and runs/20261207-181645); arms.py is
# 2026-12-06-move-data's.
MAIN=${MAIN:?the main checkout, which holds T}
uv run python $MAIN/notes/2026-12-06-move-data/arms.py $MAIN/runs/20261207-171110 $MAIN/runs/20261207-181645 \
  runs/20261207-194034 runs/20261207-204535
