# The move-aware head needs a supervised start

2026-12-05 to 12-06, following `2026-12-05-rival-fight.md`. That note found that the 1e-5 policies pick move
slot 0 whatever the state, and #75 added a move-aware action head (`train.py --move-head`): each move slot is
scored by one small MLP from the move in it and the matchup. This note trains it with PPO.

**Result:** trained from scratch, the head **does worse** than the plain one: at 500k, −3.49 ± 0.61 waves
argmax and −5.66 ± 0.53 sampled, paired against the baseline's 500k checkpoint. It no longer always picks
slot 0, but it picks the best move less often than "always slot 0" does. A larger output gain doesn't fix
it. What works is **starting the scorer from supervised learning**: train it to pick the rough-best move on
the logged wave-8 states, scale its output down so PPO still explores, then run PPO. At 500k that is
**+1.47 ± 0.62 argmax and +2.33 ± 0.71 sampled**. Run to 2M it scores **23.08 argmax and 22.89 sampled,
+5.11 ± 0.75 and +2.27 ± 0.76 over the baseline's 2M final**, 2.78 ± 0.92 behind greedy. Part of the argmax
gain is catching: this model throws Poké Balls under argmax, and the baseline's final doesn't.

## Method

- **Baseline:** `runs/20261204-100000`, the plain head at lr 1e-5, 2M steps. Every run here uses its settings
  (16 envs, n_steps 1024, batch 512, lr 1e-5, gamma 0.999, ent_coef 0.01, seed 0), with `--move-head`.
- **Starting models:** the `--move-head` model `train.py` makes at seed 0, built in a script, changed, saved,
  and continued with `scripts/train.sh 16 --resume`. Apart from the change, each starts from the same
  weights as the cold run.
  - **Warm start** (`warmstart.py`): the scorer and the move embedding are trained with cross-entropy to
    pick the move of the highest rough damage (`2026-12-05-rival-fight/override.py`: power × effectiveness
    × STAB × Atk/SpA, status moves 0). The data is the 38,042 logged wave-8 command states with 2+ legal
    moves (the six `runs/rival-fight/*.npz` logs). It trains on runs eval-0..699 and tests on eval-700..999:
    Adam 3e-4, batch 256, 30 epochs. Only those parameters go in the optimizer. The shared attack logit
    cancels in the softmax over the four moves, so the rest of the network gets no gradient, and Adam would
    turn rounding noise there into full-size steps.
  - **Spread:** trained to convergence, the scorer's median spread between a state's best and worst legal
    move is 30 logits, so the policy plays the heuristic's move with probability ~1. `--spread 3` scales the
    scorer's output layer so the median spread is 3. Its picks stay the same; only its confidence changes.
    (The layer's bias is the same for every slot and cancels.)
  - **Gain** (`regain.py`): the scorer's output layer at orthogonal gain 1 instead of 0.01. Starting spread
    0.67, so the top move gets 40% instead of 33%: a mild random preference.
- **Scoring:** `pokerogue-eval` on eval-0..999, argmax and sampled at T = 1, every 100k checkpoint. Paired
  per-seed differences come from `paired.py` and the per-seed CSVs in `waves/`. The baseline's 500k checkpoint
  was re-scored per seed for this: 17.99 argmax, 17.74 sampled (the earlier table has 17.92 and 17.79).
- **Move choice:** `2026-12-05-rival-fight/pickq.py`: on the 5,664 command states of the old argmax log, how
  often the model's argmax move is the rough-best, and its damage relative to the best. Slot 0 is the best in
  63%. **Caveat:** runs 0..699 of that log are warm-start training states, so warm-start rows are high by
  construction. The fair comparison is with the eval scores.
- **Scorer strength** (`spread.py`): the median spread between the best and worst legal slot's score, the
  median probability of the top move among the moves, and the norm of the scorer's output layer.
- **Leak check:** the warm start learns from eval seeds 0..699, so `paired.py` also splits every comparison
  into 0..699 and the unseen 700..999.

Scripts are in `notes/2026-12-05-move-head-init/`: `run.sh` (how everything was made), `warmstart.py`,
`regain.py`, `paired.py`, `spread.py`, and `waves/` (per-seed eval CSVs). Models and runs are in
`runs/move-head-init/` and the run dirs named below, which are not in git. 500k steps take about 9 minutes
at ~980 steps/s.

## From scratch, the head is worse

`runs/20261205-211912`, the cold run, 500k steps:

| ckpt | argmax | sampled | baseline argmax | baseline sampled |
|---|---|---|---|---|
| 100k | 9.70 | 9.50 | 12.53 | 10.97 |
| 300k | 9.84 | 11.21 | 17.00 | 14.93 |
| 500k | 14.47 | 11.96 | 17.92 | 17.79 |

- **It no longer collapses to slot 0**, picking it in 50–56% of the states (the baseline: 95%). But it picks
  the best move in **58–59%**, below always-slot-0 (63%), at 0.77 of the best damage.
- **The scorer learns, slowly.** From 100k to the end, its output-layer norm grows from 0.027 to 0.130 and
  its median slot spread from 0.035 to 0.37 logits, both still rising linearly. At 0.37 the top move gets 36%.
- **The rest of the policy is slower too.** Training-episode waves at 100–200k are 8.36 against the
  baseline's 10.96, before the scorer could matter. Taking away "always slot 0", which is right 63% of the
  time, costs more than the scorer gives back.

A larger output gain (`runs/20261205-225600`, gain 1) gives the scorer full-size gradients from the start.
It ends at −3.31 ± 0.62 argmax and −4.29 ± 0.56 sampled vs the baseline at 500k, level with the cold run.
Its best-move picks climb from 42% at 100k (a random start, worse than cold) to 59%, still below slot 0.
**The problem is PPO's signal about which move was right, not the scale of the output layer.** A move's
advantage is one noisy number from a ~60-step episode, shared with the switches and the catching.

## A supervised start works

The supervised scorer reaches 72% best-move picks on unseen runs after one epoch, 84% after 3 and 91% after
30 (99% on train). Then 500k steps of PPO from each start:

| run (500k), paired vs the baseline at 500k | argmax | sampled | best move | spread |
|---|---|---|---|---|
| cold (`20261205-211912`) | −3.49 ± 0.61 | −5.66 ± 0.53 | 58% | 0.37 |
| gain 1 (`20261205-225600`) | −3.31 ± 0.62 | −4.29 ± 0.56 | 59% | 1.47 |
| warm, spread 30 (`20261205-214212`) | +0.83 ± 0.67 | +0.15 ± 0.65 | 96% | 30.2 |
| **warm, spread 3** (`20261205-221420`) | **+1.47 ± 0.62** | **+2.33 ± 0.71** | 92% | 4.51 |

- **Spread 30 freezes the scorer.** PPO never samples another move, so it can't improve the move choice
  (97% at the start, 96% at the end), and the result is about level with the baseline.
- **At spread 3 PPO keeps and sharpens the scorer:** spread 3.0 → 4.5 (top move 66% → 80%). It moves off the
  heuristic in about 5% of the logged states (97% → 92%) while scoring better. That fits it learning where
  rough damage is wrong (status moves, defences, accuracy), but this note doesn't check it.
- **No sign of the leak.** For spread 3, the gain on unseen seeds 700..999 (+1.59 argmax, +2.71 sampled) is
  at least as large as on 0..699 (+1.41, +2.16), and the same holds in every warm row.

## Spread 3 to 2M

`runs/20261206-135622`, from the same `warm-s3.zip`, 2M steps:

| ckpt | argmax | sampled | baseline argmax | baseline sampled |
|---|---|---|---|---|
| 100k | 17.30 | 12.60 | 12.53 | 10.97 |
| 500k | 20.15 | 19.60 | 17.92 | 17.79 |
| 1M | 22.62 | 21.86 | 17.96 | |
| 1.5M | 22.52 | 22.63 | 18.14 | |
| 1.7M | 22.22 | 22.50 | 21.07 | |
| 2M | 23.28 | 23.10 | 17.97 | |
| final | **23.08** | **22.89** | 17.97 | 20.62 |

Paired against the baseline's 2M final: **+5.11 ± 0.75 argmax** (+5.30 on unseen seeds) and **+2.27 ± 0.76
sampled** (+2.86). Against greedy: −2.78 ± 0.92 argmax, ahead on 343 seeds and behind on 401.

- **It keeps improving after 500k**, to about 22.6 at 1M, then 22.0–23.3. The baseline was flat at ~18
  from 700k on, apart from 1.7–1.8M, when it threw Poké Balls (`2026-12-04-rival-flip.md`).
- **The move choice holds:** 87–88% best-move picks and 0.96 of the best damage at every checkpoint from
  500k to the final.
- **It catches under argmax.** On the 22,288 ball-legal decisions of its own argmax games
  (`runs/handoff-scripts/pball.py`):

  | model | mean P(ball) | ball is the argmax |
  |---|---|---|
  | this run, 500k | 0.10 | 3% |
  | this run, 1M | 0.27 | 22% |
  | this run, 1.5M / 1.7M / 1.8M | 0.20 / 0.19 / 0.23 | 14% / 13% / 16% |
  | this run, final | 0.28 | 20% |
  | baseline 1.7M / 1.8M | 0.49 / 0.48 | 92% / 84% |
  | baseline final | 0.22 | 0.6% |

  The baseline's catching was all or nothing: argmax throws at 92% of chances at 1.7M, 0.6% at the end. This
  run's sits at 13–22% from 1M on, which looks more like a choice by situation. So part of the +5.11 argmax
  lead is catching the baseline's final doesn't do under argmax. **The sampled gap (+2.27), where both
  models catch, is the cleaner measure of the move head.** The 500k checkpoint, which barely catches (3%),
  already scores 20.15 argmax against the baseline's 17.99 at 500k.

## What this says

- A move-aware head is learnable, but not by PPO from scratch at lr 1e-5. A supervised start on a rough
  heuristic, made unsure enough for PPO to explore, gives a policy that chooses its moves (87–88% vs 63% for
  slot 0), learns faster, and keeps improving where the plain head was flat.
- The confidence of the start matters as much as its accuracy: the same 91% scorer at spread 30 is level
  with the baseline, at spread 3 it is +2.33 sampled at 500k.
- The supervised data is from eval seeds. The per-split numbers show no leak, but a clean version would log
  the wave-8 states on train seeds.

## Next

- Log warm-start states on train seeds (and other waves than 8), so the start doesn't touch eval seeds.
- Static move data in the observation (type, power, category per move slot). In the supervised check it took
  a narrow scorer from 90% to 95–96%. Needs a bridge and `OBS_DIM` change and `scripts/test_bridge.sh
  encoding -u`.
- Look at where this model throws balls, to separate catching from the move head in the argmax gain.
