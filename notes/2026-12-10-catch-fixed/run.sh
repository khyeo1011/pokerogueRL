#!/usr/bin/env bash
# How the runs of 2026-12-10-catch-fixed.md were made. A record, not a pipeline: run dirs are named by start time.
# Every step needs 16 bridges of the catch fix at OBS_DIM 2606 (fix/capture-shake-checks before its rebase onto
# #79), started from a git worktree in runs/wt-catch with pokerogue/ a symlink to this checkout's. Check that no
# bridge is listening before starting them: two clients on one bridge share its session (#81).
set -euo pipefail
R=$(cd "$(dirname "$0")/../.." && pwd)
F=$R/runs/catch-fixed
mkdir -p $F $R/runs/balls
cd $R
OLD0=runs/20261207-171110  # T 2M seed 0 (2026-12-07-train-seed-start.md), trained with every ball catching
OLD1=runs/20261207-181645  # T 2M seed 1e6

# Old T on the fixed game. pokerogue-eval writes its CSV beside the model: move it away so the free-catch
# CSVs stay where 2026-12-07-train-seed-start.md left them.
uv run pokerogue-eval --num-envs 16 $OLD0/model.zip $OLD1/model.zip
uv run pokerogue-eval --num-envs 16 --stochastic $OLD0/model.zip $OLD1/model.zip

# Retrained: T's warm start, 2M on the fixed game, seeds 0 and 1e6.
for s in 0 1000000; do
  scripts/train.sh 16 --resume runs/train-seed-start/warm-s3-T.zip --timesteps 2000000 --seed $s
  d=$(ls -d runs/2026* | tail -1)
  CK=($d/checkpoints/model_{500000,1000000,1500000}_steps.zip $d/model.zip)
  uv run pokerogue-eval --num-envs 16 "${CK[@]}"
  uv run pokerogue-eval --num-envs 16 --stochastic "${CK[@]}"
  uv run python notes/2026-12-07-ball-throws/balls.py $d/model.zip runs/balls/T2m-retrained-s$s.npz
done

# Fine-tuned: old T, 1M more on the fixed game, on new train seeds.
for pair in "s0 $OLD0 4000000" "s1 $OLD1 5000000"; do
  set -- $pair
  scripts/train.sh 16 --resume $2/model.zip --timesteps 1000000 --seed $3
  d=$(ls -d runs/2026* | tail -1)
  CK=($d/checkpoints/model_2515232_steps.zip $d/model.zip)
  uv run pokerogue-eval --num-envs 16 "${CK[@]}"
  uv run pokerogue-eval --num-envs 16 --stochastic "${CK[@]}"
  uv run python notes/2026-12-07-ball-throws/balls.py $d/model.zip runs/balls/T-finetune-$1.npz
done

# Old T and the fine-tunes with the ball actions masked out.
uv run python notes/2026-12-10-catch-fixed/noballs.py $OLD0/model.zip $F/noballs-old-final-s0.csv
uv run python notes/2026-12-10-catch-fixed/noballs.py $OLD1/model.zip $F/noballs-old-final-s1.csv
# ... and the two fine-tunes' model.zip, as noballs-finetune-final-s{0,1}.csv.

# The CSVs are copied into waves/ as ARM-CKPT-sN[-stochastic].csv; then:
uv run python notes/2026-12-10-catch-fixed/compare.py
uv run python notes/2026-12-07-ball-throws/analyze.py old=runs/balls/T2m-s0-fixed.npz \
  retrained-s0=runs/balls/T2m-retrained-s0.npz retrained-s1=runs/balls/T2m-retrained-s1000000.npz \
  finetune-s0=runs/balls/T-finetune-s0.npz finetune-s1=runs/balls/T-finetune-s1.npz
