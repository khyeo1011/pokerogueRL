# Evaluation on held-out seeds

2026-12-01, for issues #22 and #28. pokerogue v1.12.1.1 (`bdfbef6`), Node 24.19, Python 3.14.10, sb3-contrib
2.9.2, Ryzen 9 9950X3D, RTX 5080.

**Result:** `pokerogue-eval` plays a model's deterministic policy on `eval-0 .. eval-999` and compares it per
seed with the greedy bot. The final model of `runs/20261130-162133` (500k steps, the run in
`2026-11-30-bridge-recovery.md`) reaches a mean wave of **11.24** (95% CI 10.83–11.65), against greedy's
**25.86** on the same seeds: **−14.61 ± 0.96 waves** paired. It is ahead on 71 seeds, level on 110 and behind on
819. All 1,000 runs ended in defeat (win rate 0, #28). 1,000 seeds take about a minute on 16 bridges.

## Method

- `src/pokerogue_rl/evaluate.py`: env i of N plays `eval-i`, `eval-(i+N)`, ... (`PokeRogueEnv(prefix="eval")`,
  stride N), so the envs together cover `eval-0 .. eval-(K-1)` once each. Envs step together and
  auto-reset, so an env that has played its share goes on stepping. Its runs past `eval-(K-1)` are
  dropped. Counting finished episodes would instead let runs from the fastest envs stand in for the
  slowest ones' seeds. That favours seeds whose runs end early, and `tests/test_evaluate.py` checks it.
- `model.predict(obs, action_masks=..., deterministic=True)` picks each battle decision. `bridge/session.ts`
  plays the rest (shop, rewards, mystery encounters) with `greedyPolicy`, so the comparison isolates battle
  play.
- `wave` is the wave a run ended on, the baseline's unit. Training's `waves_cleared` is one less on a
  defeat. Both go in the per-seed CSV (`<model>_eval-<K>.csv` beside the model).
- The paired difference is per seed against `notes/2026-10-19-greedy-baseline/waves.csv`. On these seeds the
  greedy mean is 25.86 (its row in the baseline note). Pairing narrows the CI only a little for now (±0.96,
  against ±1.0 on the greedy mean alone): the agent's waves vary much less than greedy's (SD 6.6 against
  16.3) and correlate only weakly with them per seed (r = 0.32). It will help more as the agent gets
  closer to greedy.

## Checkpoints of `runs/20261130-162133`

| Model | Mean wave (95% CI) | Median | Best | Agent − greedy (paired) | Ahead / level / behind |
|---|---|---|---|---|---|
| 100k steps | 9.58 ± 0.34 | 8 | 50 | −16.28 ± 0.97 | 44 / 92 / 864 |
| 200k | 10.47 ± 0.36 | 8 | 50 | −15.39 ± 0.96 | 58 / 123 / 819 |
| 300k | 10.96 ± 0.36 | 8 | 49 | −14.90 ± 0.95 | 69 / 129 / 802 |
| 400k | 10.91 ± 0.38 | 8 | 50 | −14.95 ± 0.96 | 60 / 126 / 814 |
| 500k | 11.00 ± 0.40 | 8 | 50 | −14.86 ± 0.96 | 71 / 112 / 817 |
| `model.zip` (end) | 11.24 ± 0.41 | 8 | 50 | −14.61 ± 0.96 | 71 / 110 / 819 |

- Most of the gain is in the first 300k steps. After that, the checkpoints' means are within each other's CIs.
- Deterministic play does about as well as the stochastic policy in training: 10.24 waves cleared on
  `eval-*`, against 9.84 for training runs (`train-*`) after 400k steps.
- Where runs end, on the same seeds:

  | Lost on wave | Agent | Greedy |
  |---|---|---|
  | 1–7 | 20.6% | 2.6% |
  | 8 (rival) | 37.0% | 13.7% |
  | 9–10 | 7.0% | 7.0% |
  | 11–20 | 27.8% | 23.3% |
  | 21 or later | 7.6% | 53.4% |
  | 50 or later | 0.2% | 14.8% |

  The agent loses one run in five in the early wild battles, where greedy almost never does, and nearly
  three times as often to the wave-8 rival. Greedy's battle play (best damage move) is the bar to clear
  first.

## Rare nondeterminism

Three passes of the final model on the same 1,000 seeds gave the same wave for 998 of them. One seed
differed in each of the later passes: `eval-964` lost on wave 22, 10, then 22; `eval-661` on 35, 35, then 32.
The mean moved by 0.01. Replayed alone, `eval-964` played the same 150 actions to wave 22 six times: on CUDA
and on CPU, on the bridge it first ran on (after ~450 runs) and on another. The smallest gap between the
two best legal logits on that path was 0.0014, and CUDA and CPU logits differ by about 5e-7, so float
noise in the policy can't flip it. The likely cause is game-side and depends on timing, under the load
of 16 bridges. It isn't investigated here: at ~1 seed in 1,000 per pass it is far below the CI.

## Environment

The machine moved to Fedora 45, whose system Python is 3.15, and `/usr/bin/python3.14` is gone. `uv python
install 3.14` gave uv a managed 3.14.10, and `uv sync` rebuilt `.venv` on it. The project still requires
3.14 or later. Moving to 3.15 would need torch wheels for it and a re-lock.
