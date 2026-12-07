#!/usr/bin/env bash
# How the models, runs and per-seed CSVs of 2026-12-05-move-head-init.md were made. A record, not a pipeline:
# run dirs are named by start time, and the runs need 16 bridges (scripts/start_server.sh 16).
set -euo pipefail
cd "$(dirname "$0")/../.."
LOGS=(runs/rival-fight/*.npz)  # wave-8 logs of 2026-12-05-rival-fight.md (not in git)
M=runs/move-head-init
mkdir -p $M

# Starting models (seed 0, as train.py --move-head makes them, then changed).
uv run python notes/2026-12-05-move-head-init/warmstart.py $M/warm.zip "${LOGS[@]}"               # spread ~30
uv run python notes/2026-12-05-move-head-init/warmstart.py --spread 3 $M/warm-s3.zip "${LOGS[@]}"
uv run python notes/2026-12-05-move-head-init/regain.py --gain 1 $M/gain1.zip "${LOGS[@]}"

# PPO from each, the baseline's settings; the cold run is a plain --move-head run. Then score every checkpoint.
scripts/train.sh 16 --move-head --timesteps 500000                        # runs/20261205-211912
scripts/train.sh 16 --resume $M/warm.zip --timesteps 500000               # runs/20261205-214212
scripts/train.sh 16 --resume $M/warm-s3.zip --timesteps 500000            # runs/20261205-221420
scripts/train.sh 16 --resume $M/gain1.zip --timesteps 500000              # runs/20261205-225600
scripts/train.sh 16 --resume $M/warm-s3.zip --timesteps 2000000           # runs/20261206-135622
for d in runs/20261205-211912 runs/20261205-214212 runs/20261205-221420 runs/20261205-225600 runs/20261206-135622; do
  uv run pokerogue-eval --num-envs 16 $d/checkpoints/*.zip $d/model.zip > $d/eval.txt
  uv run pokerogue-eval --num-envs 16 --stochastic $d/checkpoints/*.zip $d/model.zip > $d/eval-stochastic.txt
done

# The baseline's 500k checkpoint, per seed, for the paired comparisons at 500k.
B=runs/20261204-100000/checkpoints/model_500000_steps.zip
uv run pokerogue-eval --num-envs 16 --out $M/base500k_eval-1000.csv $B
uv run pokerogue-eval --num-envs 16 --stochastic --out $M/base500k_eval-1000-stochastic.csv $B

# Analyses (waves/ holds copies of the per-seed CSVs).
W=notes/2026-12-05-move-head-init/waves
for s in "" -stochastic; do
  uv run python notes/2026-12-05-move-head-init/paired.py $W/base-500k$s.csv \
    $W/{cold,gain1,warm-s30,warm-s3}-500k$s.csv
  uv run python notes/2026-12-05-move-head-init/paired.py $W/base-2m$s.csv $W/warm-s3-2m$s.csv
done
(cd notes/2026-12-05-rival-fight && uv run python pickq.py ../../runs/rival-fight/old-argmax.npz \
  ../../runs/20261205-*/model.zip ../../runs/20261206-135622/checkpoints/*.zip)
uv run python notes/2026-12-05-move-head-init/spread.py runs/rival-fight/old-argmax.npz \
  runs/20261205-211912/checkpoints/*.zip $M/warm-s3.zip runs/20261205-221420/model.zip
uv run python runs/handoff-scripts/pball.py runs/20261206-135622/model.zip $M/pball-2m.npz \
  runs/20261206-135622/checkpoints/*.zip runs/20261204-100000/checkpoints/model_1{6,7,8}00000_steps.zip \
  runs/20261204-100000/model.zip
