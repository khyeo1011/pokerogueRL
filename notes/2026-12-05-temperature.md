# Sampling at a lower temperature

2026-12-05, following `2026-12-05-sampled-eval.md`. That note found that the final models score about 2.5
waves higher when they sample their actions than with the argmax, because sampling throws Poké Balls
(about 5 per run). It also found that sampling doesn't cut losses at the wave-8 rival (19–22%), unlike the 1.7M
checkpoint under argmax (13.8%). Its guess: sampling also plays random weak moves in the hardest fight. If
so, sampling at a temperature below 1 should keep some of the catching and lose fewer rival fights.

**Result:** no. Lowering the temperature trades catching for less random play, and the two cancel at
T = 0.5. At T = 0.3 the catching is mostly gone and the score falls back toward the argmax. Wave-8 losses
stay at 18–21% in every mode, from the argmax to T = 1, whatever the party size at wave 8 (3.7 to 5.5). The
rival losses of these models don't depend on how noisy their moves are or on how many Pokémon they bring.

## Method

- `pokerogue-eval --stochastic --temperature T` samples from softmax(logits / T), with the same per-run
  generators as `--stochastic`. T = 1 is `--stochastic`. As T goes to 0 it becomes the argmax.
  Masked actions keep their −1e8 logit at any T.
- The three final models of `2026-12-05-sampled-eval.md` (`runs/20261204-100000` "old",
  `runs/20261204-192409` "0.1", `runs/20261205-014255` "0.5"; `model.zip`, 2,015,232 steps) are scored on
  `eval-0 .. eval-999` at T = 0.5 and 0.3. The argmax and T = 1 scores are those of the earlier note. Old
  and 0.1 at T = 1 come from the first version of `--stochastic`, with torch seeded once per model. The
  pairing per seed holds; the draws differ.
- **Throws:** the catch-rule wrapper of `2026-12-04-catch-rule.md` with no rule, sampling with the same
  per-run seeding and temperature as the eval, at T = 1, 0.5 and 0.3. It logs the model's own throws and its
  party at wave 8. Its waves match the eval CSVs of the same model and T on 989–999 of 1,000 seeds.

## Results

| Model | Mode | Mean wave | − T = 1, paired | − argmax, paired |
|---|---|---|---|---|
| old | argmax | 17.97 ± 0.64 | −2.65 ± 0.61 | |
| old | T = 1 | 20.62 ± 0.74 | | +2.65 ± 0.61 |
| old | T = 0.5 | 20.64 ± 0.75 | +0.02 ± 0.62 | +2.67 ± 0.52 |
| old | T = 0.3 | 18.94 ± 0.68 | −1.68 ± 0.61 | +0.97 ± 0.33 |
| 0.1 | argmax | 18.30 ± 0.67 | −2.14 ± 0.57 | |
| 0.1 | T = 1 | 20.44 ± 0.72 | | +2.14 ± 0.57 |
| 0.1 | T = 0.5 | 20.14 ± 0.74 | −0.30 ± 0.59 | +1.84 ± 0.48 |
| 0.1 | T = 0.3 | 18.84 ± 0.68 | −1.60 ± 0.57 | +0.54 ± 0.27 |
| 0.5 | argmax | 17.95 ± 0.65 | −2.06 ± 0.65 | |
| 0.5 | T = 1 | 20.01 ± 0.75 | | +2.06 ± 0.65 |
| 0.5 | T = 0.5 | 20.79 ± 0.74 | +0.78 ± 0.63 | +2.84 ± 0.55 |
| 0.5 | T = 0.3 | 19.59 ± 0.74 | −0.43 ± 0.67 | +1.63 ± 0.50 |

T = 0.5 is level with T = 1 for old and 0.1. For 0.5 it is ahead by +0.78 ± 0.63, which is only just
significant. T = 0.3 is behind T = 1 by about 1.6 for old and 0.1, but still ahead of the argmax.

### Throws and party size

The model's own throws, from the wrapper (its T = 1 rows use the per-run seeding, so they differ a little
from the eval's T = 1 means above):

| Model | T | Mean wave | Throws per run | Waves 1–7 / 9+ | With a full party | Party at wave 8 |
|---|---|---|---|---|---|---|
| old | 1 | 20.38 | 5.20 | 2.69 / 2.51 | 54% | 5.38 |
| old | 0.5 | 20.75 | 3.50 | 1.21 / 2.28 | 45% | 4.48 |
| old | 0.3 | 18.95 | 1.35 | 0.44 / 0.91 | 30% | 3.87 |
| 0.1 | 1 | 20.53 | 5.04 | 2.20 / 2.84 | 55% | 5.11 |
| 0.1 | 0.5 | 20.11 | 2.75 | 0.83 / 1.92 | 45% | 4.16 |
| 0.1 | 0.3 | 18.82 | 1.14 | 0.35 / 0.80 | 35% | 3.80 |
| 0.5 | 1 | 20.06 | 5.38 | 2.96 / 2.42 | 55% | 5.48 |
| 0.5 | 0.5 | 20.81 | 4.41 | 1.66 / 2.75 | 52% | 4.77 |
| 0.5 | 0.3 | 19.59 | 2.22 | 0.66 / 1.55 | 41% | 4.04 |
| old | argmax | 17.97 | 0 | | | 3.69 |

No throw was at a trainer's Pokémon. Throws fall off quickly as T goes down: the ball is a minority
action (P ≈ 0.2–0.3), so dividing the logits by T suppresses it faster than it removes the occasional bad
move. The 0.5 model, which had the highest P(ball), keeps the most throws at low T.

### Where runs end

| Model | Mode | 1–7 | 8 (rival) | 9–10 | 11–20 | 21+ | 50+ |
|---|---|---|---|---|---|---|---|
| old | argmax | 5.5% | 21.1% | 9.5% | 30.5% | 33.4% | 2.3% |
| old | T = 1 | 1.2% | 19.3% | 5.8% | 32.5% | 41.2% | 4.7% |
| old | T = 0.5 | 2.8% | 19.7% | 7.3% | 27.0% | 43.2% | 4.8% |
| old | T = 0.3 | 5.2% | 20.1% | 7.8% | 29.7% | 37.2% | 3.4% |
| 0.1 | argmax | 4.4% | 20.2% | 9.2% | 33.3% | 32.9% | 3.1% |
| 0.1 | T = 1 | 1.4% | 20.3% | 5.4% | 30.8% | 42.1% | 4.7% |
| 0.1 | T = 0.5 | 3.4% | 18.7% | 8.4% | 29.3% | 40.2% | 5.1% |
| 0.1 | T = 0.3 | 4.3% | 19.7% | 8.4% | 31.8% | 35.8% | 3.2% |
| 0.5 | argmax | 5.3% | 21.0% | 9.5% | 31.5% | 32.7% | 2.3% |
| 0.5 | T = 1 | 1.8% | 21.5% | 5.6% | 32.4% | 38.7% | 4.3% |
| 0.5 | T = 0.5 | 2.7% | 18.4% | 6.0% | 29.0% | 43.9% | 5.6% |
| 0.5 | T = 0.3 | 4.4% | 19.6% | 8.1% | 29.2% | 38.7% | 4.0% |

Losses on waves 1–7 follow the throws on waves 1–7: 1.2–1.8% at T = 1, back to 4–5% at T = 0.3. Wave-8 losses
don't follow anything: 18–22% in all twelve rows.

## What this says

- **Temperature isn't a lever.** One knob sets both how often the policy catches and how noisy its moves
  are. At T = 0.5 the two cancel; below that, the lost catching costs more than the steadier moves gain.
  Report sampled scores at T = 1.
- **The rival losses aren't about move noise or party size** for these models. With 3.7 or 5.5 Pokémon
  at wave 8, argmax or sampled, about a fifth of runs end there. The 1.7M checkpoint's 13.8% (argmax, 5.8
  Pokémon at wave 8) and the full-party catch rule's 15.4% came from different play, not from team size
  alone. The guess in `2026-12-05-sampled-eval.md` (random weak moves at the rival) doesn't hold.
- Getting both the catching and sharp fights needs a policy that puts more probability on the ball where it
  helps. That is a training question, not an eval setting.

## Next

- Look at the wave-8 fight itself: what the rival brings, what the model does, and why it loses about a fifth
  of the time whatever its team.
- The optimizer-side questions of `2026-12-05-sampled-eval.md` (a longer run, or an lr between 1e-5 and
  3e-5, scored sampled at T = 1) still stand.
