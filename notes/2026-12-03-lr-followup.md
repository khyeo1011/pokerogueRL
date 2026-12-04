# Sweep follow-up: 1e-5, and 3e-5 to 2M steps

2026-12-03, for issue #28, following `2026-12-02-ppo-sweep.md`. Same setup: pokerogue v1.12.1.1 (`bdfbef6`),
16 envs, `--seed 0`, the other hyperparameters at their defaults, fresh bridges for each training run and for
each scoring pass. Each model was scored with `pokerogue-eval` on `eval-0 .. eval-999` (greedy: 25.86).

**Result:** 3e-5 levels off at about **wave 16.5–17 from 500k steps on**. Four times the training adds
+0.45 ± 0.60 over its own 500k checkpoint, and 1M to 2M adds nothing (−0.00 ± 0.52). A **1e-5** run reaches
**18.07** in 500k steps. That is +1.93 ± 0.60 over the 3e-5 sweep run, +1.40 ± 0.62 over this run's 500k
checkpoint, and +0.95 ± 0.62 over its 2M model. Still no model wins a run: the best is 7.8 waves behind greedy.

**Update 2026-12-04:** a 2M-step 1e-5 run reproduces 18 at 500k and stays there, except for two checkpoints
(1.7M, 1.8M) at wave 21 that training then lost. See the last section.

## Checkpoints of the 2M run at 3e-5

`runs/20261203-155941`, scored with `pokerogue-eval runs/<run>/checkpoints/*.zip runs/<run>/model.zip`
(the new multi-model form, which ends with this table):

| Steps | Mean wave (95% CI) | Agent − greedy (paired) |
|---|---|---|
| 100k | 12.94 ± 0.48 | −12.92 ± 0.96 |
| 200k | 14.32 ± 0.58 | −11.54 ± 0.96 |
| 300k | 15.88 ± 0.59 | −9.98 ± 0.95 |
| 400k | 16.29 ± 0.60 | −9.57 ± 0.95 |
| 500k | 16.67 ± 0.63 | −9.19 ± 0.92 |
| 600k–1.9M | 16.17 – 17.31 | −9.69 – −8.55 |
| 2M (`model.zip`, 2,015,232) | 17.12 ± 0.56 | −8.74 ± 0.95 |

No checkpoint won a run. Its 500k checkpoint lands +0.53 ± 0.60 from the sweep's 3e-5 run (16.14), a fourth
replicate pair within the ~0.5-wave training noise of the sweep note. All bridges restarted together once,
at 1,000 runs per env (16 `bridge_restart` truncations among 30,921 training episodes).

PPO diagnostics stay small: approx_kl 0.007 → 0.010 and clip_fraction 0.05 → 0.07 from 500k to 2M, with
explained_variance 0.66 → 0.68. The entropy falls (1.04 → 0.73), but the evaluated play stops improving.

## 1e-5 at 500k

`runs/20261203-154852`: 18.07 ± 0.63, median 17, best wave 69. Agent − greedy −7.79 ± 0.91, ahead on 165 seeds.

| Lost on wave | 3e-5 sweep (500k) | 3e-5 (2M) | **1e-5 (500k)** | Greedy |
|---|---|---|---|---|
| 1–7 | 5.3% | 6.2% | 4.4% | 2.6% |
| 8 (rival) | 29.5% | 22.3% | **20.4%** | 13.7% |
| 9–10 | 6.4% | 5.7% | 9.2% | 7.0% |
| 11–20 | 33.9% | 36.2% | 33.2% | 23.3% |
| 21 or later | 24.9% | 29.6% | **32.8%** | 53.4% |
| 50 or later | 0.8% | 0.7% | 2.4% | 14.8% |

- The longer 3e-5 run's whole gain is the wave-8 rival (29.5% → 22.3%). 1e-5 gets the same in a quarter of
  the steps and also reaches wave 21 more often.
- Its updates are tiny: approx_kl 0.007 → 0.003 and clip_fraction 0.012 → 0.002. Yet its entropy fell
  *faster* than 3e-5's (0.68 against 1.04 at 500k), and its training waves/mean_100 at 500k was 16.9
  against 3e-5's 14.8.
- This is one run. The gap to every 3e-5 model is two to three times the replicate noise, but a single run
  can't show whether 1e-5 keeps improving or levels off like 3e-5 did.

## 1e-5 to 2M steps (2026-12-04)

`runs/20261204-100000`, the same config as above but with `--timesteps 2000000`, scored like the 3e-5 run:

| Steps | Mean wave (95% CI) | Agent − greedy (paired) | Seeds changed from the previous checkpoint |
|---|---|---|---|
| 100k | 12.53 ± 0.56 | −13.33 ± 0.97 | |
| 200k | 16.92 ± 0.59 | −8.94 ± 0.90 | 557 |
| 500k | 17.92 ± 0.62 | −7.94 ± 0.90 | 334 |
| 600k–1.6M | 17.84 – 18.29 | −8.01 – −7.56 | 0–446 (1.3M and 1.4M: 0) |
| **1.7M** | **21.07 ± 0.70** | **−4.79 ± 0.88** | 654 |
| **1.8M** | **21.27 ± 0.70** | **−4.59 ± 0.91** | 262 |
| 1.9M | 18.05 ± 0.63 | −7.81 ± 0.90 | 649 |
| 2M (`model.zip`) | 17.97 ± 0.64 | −7.89 ± 0.89 | 90 |

- **The 500k result replicates.** This run's 500k checkpoint is −0.15 ± 0.13 from yesterday's 1e-5 run. At
  1e-5 two runs with the same seed agree much more closely than at 3e-4 or 3e-5 (sweep note: r ≈ 0.33–0.40).
- **1e-5 levels off higher than 3e-5, at about wave 18** from 500k on. The final model is +0.05 ± 0.44 from
  the 500k checkpoint and +0.85 ± 0.63 from the 3e-5 2M model. No model won a run.
- **The deterministic policy barely moves.** Checkpoints 1.2M, 1.3M and 1.4M differ as files but play all
  1,000 seeds identically, as do 2M and `model.zip`. approx_kl is 0.001–0.004 and clip_fraction under
  0.005. The updates are too small to change the argmax anywhere these runs go.
- **1.7M and 1.8M are a brief, better deterministic policy that training then lost.** +3.02 ± 0.58 over
  1.6M, then −3.22 ± 0.58 at 1.9M, with each jump changing about 650 seeds. The gain is at the rival: wave-8
  losses fall to 13.8% and 12.9% (greedy 13.7%), losses on waves 1–7 to 0.7–1.0% (greedy 2.6%), and 43–45%
  of runs reach wave 21 (33% at 1.6M and 1.9M). The 1.8M checkpoint is +4.15 ± 0.66 over the 3e-5 2M model,
  the best model so far.
- **The stochastic policy in training shows no such bump.** On its train-* seeds, mean waves cleared per
  100k steps from 1.3M to 2M was 18.7, 19.4, 19.6, 17.8, 18.8, 18.5, 19.1, with wave-8 losses of 18–21%
  throughout. The flip at 1.7M is therefore in the argmax, probably a near-tie on a common decision at the
  rival that changed sides and then changed back. Which checkpoint scores best on the eval seeds is partly
  luck on that knife edge.
- Training waves (stochastic, train-* seeds) run about 1–2 waves above the deterministic eval's. The seed
  sets differ, so this is a hint, not a comparison.

## Next

- Find what 1.7M/1.8M do differently at the wave-8 rival: replay the seeds that flipped and compare the
  decisions with 1.6M's. If it's one decision, that says what the network fails to learn reliably.
- Score the stochastic policy (`deterministic=False`) on eval-0..999, to see whether the argmax costs waves.
- The default learning rate is now 1e-5 (`HYPERPARAMS` in `train.py`, README): two runs agree at 500k, and it levels off higher than 3e-5.
- Maybe try 3e-6 at 500k to find where lower stops helping.
