# A warm start from every wave of training seeds

2026-12-07, a follow-up to `2026-12-06-move-data.md`. Its best scorer, C (spread 3, no move ID), learned its
supervised start from the wave-8 logs of `2026-12-05-rival-fight.md`. Those logs have two flaws: they hold
only wave-8 states, and they were played on `eval-0 .. eval-999`, the seeds every evaluation uses. Warm
start **T** is the same recipe on new logs that hold every wave of training seeds.

**Result:** T is the best policy so far. Over two seeds per arm, T − C at 2M is **+2.43 ± 0.64 waves
argmax** and **+1.54 ± 0.65 sampled**. The gap stands at every checkpoint, so it is not one lucky run. T's
seed-1e6 run reaches **26.64 argmax**, the first policy to score above greedy (25.86; +0.78 ± 0.94, so
level within noise), though only on the headless game where every ball catches (see the end). The supervised start explains it: on held-out states, T picks the best move on 90% of
them against C's 79%, and the gap widens with depth (waves 31+: 79% vs 61%).

## The logs

`log_states.py` plays the same six model × mode pairs as the wave-8 logs: the old, p01 and p05 policies
(`2026-12-05-rival-fight/run.sh`), each argmax and sampled at temperature 1. The runs are
`train-3000000 .. train-3000999`, on the old bridge (`OBS_DIM` 2382, which those models need). The logs keep
9% of command decisions from every wave. That gives 38,521 states, about as many as the wave-8 logs held.
They are labelled like C's states, with `override.rough()` scores rescaled to spread 3, and converted to
the 2606 layout. Runs 700 and up are held out.

Supervised fit: 97% train, 90% test best-move picks.
Picks on held-out states, by wave (`picks.py`):

| held-out states | all | 1–7 | 8 | 9–10 | 11–20 | 21–30 | 31+ |
|---|---|---|---|---|---|---|---|
| count | 11,456 | 3,340 | 1,047 | 715 | 3,651 | 1,678 | 1,025 |
| slot 0 | 53.7% | 69.9% | 61.8% | 68.3% | 51.3% | 33.9% | 22.8% |
| C | 79.3% | 86.1% | 94.1% | 84.8% | 76.6% | 71.6% | 60.7% |
| T | **90.3%** | 94.5% | 93.6% | 92.0% | 90.3% | 86.2% | 78.7% |

On the wave-8 logs' held-out states (the kind C learned from, on the eval seeds), T scores 95.6% to C's
93.1%. Wave 8 is no weakness for T, even though it never saw those seeds.

## PPO 2M from T

`scripts/train.sh 16 --resume warm-s3-T.zip --timesteps 2000000`, seeds 0 and 1e6, evaluated on
`eval-0 .. eval-999` (mean wave; greedy 25.86):

| ckpt | C s0 | C s1e6 | T s0 | T s1e6 | T − C (both seeds) |
|---|---|---|---|---|---|
| argmax 500k | 19.51 | 19.94 | 21.96 | 21.93 | +2.21 ± 0.52 |
| argmax 1M | 22.97 | 23.52 | 24.74 | 25.38 | +1.81 ± 0.60 |
| argmax 1.5M | 23.51 | 22.57 | 25.46 | 25.83 | +2.61 ± 0.61 |
| argmax final | 23.76 | 23.62 | 25.60 | **26.64** | **+2.43 ± 0.64** |
| sampled 500k | 20.60 | 19.27 | 20.69 | 20.07 | +0.44 ± 0.51 |
| sampled 1M | 23.58 | 22.94 | 23.84 | 24.04 | +0.68 ± 0.57 |
| sampled 1.5M | 23.45 | 23.71 | 24.09 | 24.98 | +0.96 ± 0.56 |
| sampled final | 23.80 | 23.93 | 25.37 | 25.44 | **+1.54 ± 0.65** |

- **Argmax gains first.** T is ahead by ~2 waves from 500k on. The better start shows directly in its
  greedy-action play, and PPO keeps the lead. Sampled play catches up more slowly: at 500k it is level with C.
- **T vs greedy:** T s0 −0.26 ± 0.95, T s1e6 +0.78 ± 0.94 (argmax). Every earlier policy was 2+ waves short.
- **Run-to-run noise is still ~1 wave.** T's two seeds differ by 1.04 at the final.
- Both runs trained at 733 steps/s, slower than C's 760, because T plays deeper
  (`2026-12-07-training-speed.md`).

## What this says

The scorer's data decides the warm start's quality. C learned from wave-8 states only, and its picks fall
off on states it never saw: deep waves, where slot 0 is right less than a third of the time and type and
power matter most. T's logs cover them. Training on the eval seeds didn't help C either: T beats C on the
wave-8 states C learned from.

Caveat: every ball caught in this headless game (`2026-12-07-ball-throws.md`). Greedy never throws, but T does:
with the shake checks restored, T s0 scores 23.93, not 25.63, and "above greedy" holds only for the game
with free catches. T − C is a fair comparison, because both played the same game.

Scripts: `2026-12-07-train-seed-start/log_states.py` (old bridge), `picks.py`, `run.sh` (the record).
The warm start uses `2026-12-06-move-data/warmstart.py`. Wave CSVs: `2026-12-07-train-seed-start/waves/`.
Outputs: `runs/train-seed-start/`.
