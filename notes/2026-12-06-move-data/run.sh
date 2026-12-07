#!/usr/bin/env bash
# How the models and runs of 2026-12-06-move-data were made. A record, not a pipeline: run dirs are named by
# start time, and the runs need 16 bridges (scripts/start_server.sh 16) on the move-data bridge (OBS_DIM 2606).
set -euo pipefail
cd "$(dirname "$0")/../.."
LOGS=(runs/rival-fight/*.npz)  # wave-8 logs of 2026-12-05-rival-fight.md (not in git), converted by convert.py
M=runs/move-data
mkdir -p $M

# Starting models: A, the scorer sees the move embedding (trained too); C, it doesn't (only the scorer trains).
uv run python notes/2026-12-06-move-data/warmstart.py --spread 3 $M/warm-s3-A.zip "${LOGS[@]}"
uv run python notes/2026-12-06-move-data/warmstart.py --spread 3 --no-move-id $M/warm-s3-C.zip "${LOGS[@]}"

# PPO from each for 500k steps (the baseline's settings), then argmax and sampled evals of the final model.
for n in A C; do
  scripts/train.sh 16 --resume $M/warm-s3-$n.zip --timesteps 500000 2>&1 | tee $M/train-$n.log
  d=$(ls -d runs/2026* | tail -1)
  echo "$d" > $M/$n.rundir
  uv run pokerogue-eval --num-envs 16 $d/model.zip > $d/eval.txt
  uv run pokerogue-eval --num-envs 16 --stochastic $d/model.zip > $d/eval-stochastic.txt
done

# Paired against the baseline at 500k, and against the warm start without move data at 500k.
B=notes/2026-12-05-move-head-init/waves
for s in "" -stochastic; do
  runs=$(for n in A C; do echo "$(cat $M/$n.rundir)/model_eval-1000$s.csv"; done)
  uv run python notes/2026-12-05-move-head-init/paired.py $B/base-500k$s.csv $runs
  uv run python notes/2026-12-05-move-head-init/paired.py $B/warm-s3-500k$s.csv $runs
done

# C for 2M steps; argmax and sampled evals every 500k and of the final model, paired with the 2M runs before.
scripts/train.sh 16 --resume $M/warm-s3-C.zip --timesteps 2000000 2>&1 | tee $M/train-C2m.log
d=$(ls -d runs/2026* | tail -1)
echo "$d" > $M/C2m.rundir
CK=($d/checkpoints/model_{500000,1000000,1500000}_steps.zip $d/model.zip)
uv run pokerogue-eval --num-envs 16 "${CK[@]}" > $d/eval.txt
uv run pokerogue-eval --num-envs 16 --stochastic "${CK[@]}" > $d/eval-stochastic.txt
for s in "" -stochastic; do
  uv run python notes/2026-12-05-move-head-init/paired.py $B/base-2m$s.csv $B/warm-s3-2m$s.csv $d/model_eval-1000$s.csv
  uv run python notes/2026-12-05-move-head-init/paired.py $B/warm-s3-2m$s.csv $d/model_eval-1000$s.csv
done

# Run-to-run noise: the 2M run's 500k checkpoint against the 500k run; then both 2M runs at matched checkpoints.
O=runs/20261206-135622  # the previous note's warm-s3 2M run
uv run python notes/2026-12-05-move-head-init/paired.py $(cat $M/C.rundir)/model_eval-1000.csv \
  $d/checkpoints/model_500000_steps_eval-1000.csv
for k in 500000 1000000 1500000; do for s in "" -stochastic; do
  uv run python notes/2026-12-05-move-head-init/paired.py $O/checkpoints/model_${k}_steps_eval-1000$s.csv \
    $d/checkpoints/model_${k}_steps_eval-1000$s.csv
done; done

# A second seed of C at 2M (games train-1000000.., disjoint from seed 0's), the same evals, paired with seed 0.
scripts/train.sh 16 --resume $M/warm-s3-C.zip --timesteps 2000000 --seed 1000000 2>&1 | tee $M/train-C2m-s1.log
e=$(ls -d runs/2026* | tail -1)
echo "$e" > $M/C2m-s1.rundir
CK=($e/checkpoints/model_{500000,1000000,1500000}_steps.zip $e/model.zip)
uv run pokerogue-eval --num-envs 16 "${CK[@]}" > $e/eval.txt
uv run pokerogue-eval --num-envs 16 --stochastic "${CK[@]}" > $e/eval-stochastic.txt
for k in 500000 1000000 1500000; do for s in "" -stochastic; do
  uv run python notes/2026-12-05-move-head-init/paired.py $d/checkpoints/model_${k}_steps_eval-1000$s.csv \
    $e/checkpoints/model_${k}_steps_eval-1000$s.csv
  uv run python notes/2026-12-05-move-head-init/paired.py $O/checkpoints/model_${k}_steps_eval-1000$s.csv \
    $e/checkpoints/model_${k}_steps_eval-1000$s.csv
done; done
for s in "" -stochastic; do
  uv run python notes/2026-12-05-move-head-init/paired.py $d/model_eval-1000$s.csv $e/model_eval-1000$s.csv
  uv run python notes/2026-12-05-move-head-init/paired.py $B/warm-s3-2m$s.csv $e/model_eval-1000$s.csv
done
