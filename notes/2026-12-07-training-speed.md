# Why training slowed from ~980 to 546–783 steps/s

2026-12-07, an open question of `2026-12-06-move-data.md`: its runs trained at 546–783 steps/s, against ~980
in `2026-12-05-move-head-init.md`, and the move data (`OBS_DIM` 2382 → 2606) was the suspect.

**Result:** mostly not the move data. **A run's steps/s falls as its policy plays deeper**, and every run
does it: the cold baseline goes from 1020 to ~820, the warm starts from ~900 to ~760. The ~980 was the cold
run's first 500k steps, when it still lost early; the 546–783 were warm-started runs that play deeper from
the start. The envs step together, so each step waits for the slowest of the 16 bridges, and deeper runs
have more slow steps (new waves, shops, biome changes). The move data does cost **about 7% per bridge step**
at the same wave; the PPO update is unchanged. The 546 of C's 500k run stays unexplained (see the end).

## Steps/s follows depth

Each 2M run's steps/s from its 100k to its 2M checkpoint (checkpoint file times), against the mean waves
cleared by its training episodes over the same steps:

| run | layout | steps/s | mean waves cleared |
|---|---|---|---|
| baseline, cold (`runs/20261204-100000`) | 2382 | 847 | 17.38 |
| warm-s3 seed 0 (`runs/20261206-135622`) | 2382 | 782 | 19.67 |
| warm-s3 seed 1e6 (`runs/wt-old/runs/20261207-153748`) | 2382 | 790 | 19.35 |
| C seed 0 (`runs/20261207-004047`) | 2606 | 763 | 20.92 |
| C seed 1e6 (`runs/20261207-100630`) | 2606 | 760 | 20.76 |
| T seed 0 (`runs/20261207-171110`, `2026-12-07-train-seed-start.md`) | 2606 | 733 | 21.73 |

Within a run it is the same: per 100k steps, the warm-s3 seed 1e6 run went 917, 862, 847, 826, 806, ... 769,
757 while its mean waves cleared rose from 9.3 to 21.9. At equal depth (~18–19 waves cleared) the cold
baseline, warm-s3 and C all ran at ~790–830.

**Not the bridges' age.** `--bridge-runs 1000` restarts every bridge once in a 2M run (at 1.37–1.56M
steps, the one slow 100k of each run: 650–690 steps/s while 16 bridges boot), and steps/s stays at its level
after it on fresh bridges.

## The bridge side: `bench.py`

A fixed model plays argmax for 240 s on 16 fresh bridges, one worker process per bridge, and every step's
bridge latency (request to answer) is logged with its wave. No PPO update runs. Each model's 100k
checkpoint (shallow) and final (deep), on the old bridge (`runs/wt-old`, a worktree at `5c486a6`) and on
main's:

| model | mean wave played | mean latency | p50 | p99 | E[slowest of 16] | → steps/s |
|---|---|---|---|---|---|---|
| warm-s3 seed 1e6, 100k (2382) | 12.4 | 6.00 ms | 5.3 | 21.9 | 16.9 ms | 947 |
| warm-s3 seed 1e6, final (2382) | 17.9 | 6.79 ms | 5.7 | 27.4 | 20.9 ms | 766 |
| C seed 0, 100k (2606) | 13.8 | 6.40 ms | 5.7 | 23.9 | 18.5 ms | 865 |
| C seed 0, final (2606) | 17.5 | 7.31 ms | 6.0 | 30.4 | 23.0 ms | 697 |

- **The tail sets the pace.** `SubprocVecEnv` steps all envs and waits for all: a step costs the slowest
  of 16 latencies, not the mean. E[slowest of 16], drawn from each bridge's own latencies, predicts
  947 → 766 steps/s for the old model's shallow and deep policies; its training ran at 917 → ~765. The
  median step barely moves with depth (5.3 → 5.7 ms); the p99 does (21.9 → 27.4).
- **The move data's cost:** at the same wave, the 2606 bridge answers 0.4–0.8 ms slower in every 5-wave
  bucket (waves 1–5: 6.0 vs 5.6 ms for the 100k models, 7.0 vs 6.5 for the finals), about 7%. It sends 9%
  more values as JSON and calls `getMoveType` for every move of the party at every step. Not split further.
- These are relative numbers: the bench's 16 workers also run their model on the CPU next to the bridges,
  which training does on the GPU.

## The update side: `update.py`

One `train()` call (10 epochs of a 16 × 1024 rollout, batch 512) on the RTX 5080: **1.38 s** for the 2382
network (warm-s3 2M) and **1.41 s** for the 2606 one (C 2M), after a first call of ~3 s. A rollout of
16,384 steps takes ~21 s at 770 steps/s, so the update is ~7% of training time either way.

## Open

- C's 500k run (`runs/20261206-222043`) ran at 436–534 steps/s, far below the C 2M runs at the same depth.
  Nothing else ran at the time (A's evals had ended), but its bridges had already played A's training and
  evals. The restart result above says bridge age doesn't slow training, so that doesn't explain it either.
- More envs per step would help: E[slowest of N] grows slowly with N. The limit is memory per bridge
  (~1.5–2.6 GB), not CPU.

Scripts: `2026-12-07-training-speed/bench.py` (needs 16 bridges), `latency.py` (the table above),
`update.py`, `run.sh` (the record). Outputs: `runs/speed/`.
