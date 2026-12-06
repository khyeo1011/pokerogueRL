# The wave-8 rival: hard seeds, and a policy that doesn't choose its moves

2026-12-05, following `2026-12-05-temperature.md`. That note found that about a fifth of runs end at the
wave-8 rival whatever the model, the temperature or the party size. This note looks at the fight itself:
who loses it, what the rival brings, and what the model does.

**Result:** the rival losses are mostly **the same seeds** in every model and mode. On 107 seeds the rival
wins in 9 or more of the 12 (model, mode) rows of the temperature note, and greedy loses there on 41% of
them (2% on the seeds no row loses). What makes a seed hard is our side: a weak team, low levels and low HP
when the fight starts. The rival is always the same: two Pokémon, led by a level-7 starter.

The traces also showed something bigger: **the 1e-5 models don't choose their moves.** At every command
decision they pick move slot 0, with probabilities that depend only on which slots are legal (P(slot 0) =
0.90 ± 0.007 across 2,909 states with four legal moves). The policy MLP's tanh units saturate during
training and its latent stops depending on the state. No model in the repo, at any learning rate, picks
moves better than "always slot 0". Replacing the model's move picks, and nothing else, with the legal move
of the highest rough damage scores **23.81 (+5.85 ± 0.77 over the argmax)**, 2.04 ± 0.81 behind greedy.

## Method

- **Seed overlap:** the 12 per-seed eval CSVs of the temperature note (three final models × argmax, T = 1,
  0.5, 0.3, on `eval-0 .. eval-999`), and greedy's `notes/2026-10-19-greedy-baseline/waves.csv`.
- **Wave-8 logs:** the three final models (`runs/20261204-100000` "old", `runs/20261204-192409` "0.1",
  `runs/20261205-014255` "0.5"), argmax and sampled at T = 1 (per-run generators, as `pokerogue-eval
  --stochastic`), on `eval-0 .. eval-999`. A wrapper like the catch-rule one keeps each run's first
  observation and, at every wave-8 decision, the observation, the action and the policy's probabilities.
  The argmax replays end on the same wave as the eval CSV on 995, 995 and 998 of 1,000 seeds, and the 0.5
  model's T = 1 replay on 998 (old's and 0.1's T = 1 CSVs come from the first, global-seed version).
- **Decoding:** fields read from the encoding (`bridge/encoding.ts` offsets, checked against
  `obs_spec.json`), named from pokerogue's enums. Move type, category and power come from
  `data/moves/move.ts`, and type effectiveness from `getTypeChartMultiplier` in `data/type.ts`.
- **Rough damage** of a move: power × type effectiveness × STAB (1.5) × our Atk or SpA, all of it visible to
  the policy. Status moves score 0 and variable-power moves 60. It ignores the foe's defences, accuracy,
  abilities and secondary effects, so it is cruder than greedy's `bridge/damage.ts`.
- **Move override:** the old final model, argmax. When it picks a move (action 0–3) at a `command`, the legal
  move of the highest rough damage replaces it. Switches, balls and runs stay the model's. Played on all waves,
  and on wave 8 only. This is a probe, not a proposal: the moves should be learned.
- **Network:** the policies' activations, logits and values on the 6,800 logged wave-8 observations of the
  old argmax pass (5,926 at a `command`).

Scripts and small outputs are in `notes/2026-12-05-rival-fight/`: `run.sh` (how the logs and override CSVs
were made), `log_rival.py`, `override.py`, `decode.py` (encoding offsets, enums, move table, type chart),
and the analyses `overlap.py` (writes `seed_hardness.csv`), `seeds.py`, `moves.py`, `trace.py`,
`collapse.py`, `saturation.py` and `pickq.py`. The wave-8 logs (`*.npz`, ~9 MB) are in `runs/rival-fight/`,
which is not in git.

## The rival losses are the same seeds

Of the 906 seeds on which all 12 rows reach wave 8:

| Rows (of 12) that lost at wave 8 | Seeds | Expected if each row lost independently (20.7%) |
|---|---|---|
| 0 | 566 | 56 |
| 1–4 | 146 | 775 |
| 5–8 | 87 | 74 |
| 9–12 | 107 | 0.1 |

The 107 seeds that lose in 9 or more rows hold 47% of all wave-8 losses. Greedy, which plays every battle
differently, loses at wave 8 on 41% of them, on 22% of the 233 in-between seeds and on 2% of the 566 that
never lose. This is why the temperature and the party size barely moved the wave-8 rate: on most seeds
the fight's result is set before it starts.

## What makes a seed hard

The rival is the same in all 945 old-argmax runs that reached it: two Pokémon (`RIVAL`), led by its
starter at level 7. Each of 27 starters leads on 27–44 seeds, and the lead's type (fire, water or grass,
about a third each) is in the same proportions on hard and easy seeds. The difference is our side, at
the first wave-8 decision (old, argmax):

| | Hard seeds (107) | Easy seeds (566) |
|---|---|---|
| Highest level | 7.09 | 7.74 |
| Sum of levels (not fainted) | 17.1 | 19.3 |
| Mean party HP (fainted = 0) | 0.68 | 0.87 |
| Highest base stat total | 411 | 501 |
| Best slot-0 move vs the rival's lead (power × eff. × STAB × level) | 387 | 616 |
| Best move vs the rival's lead, same score | 471 | 688 |

Wave-8 loss rates of the old argmax by each (945 runs that reached wave 8):

| | | | | | |
|---|---|---|---|---|---|
| Mean party HP | < 0.5: **70%** (82) | 0.5–0.7: 41% (143) | 0.7–0.9: 21% (294) | 0.9–0.99: 8% (250) | ≥ 0.99: 7% (176) |
| Highest level | < 7: **68%** (104) | 7: 23% (326) | 8: 14% (383) | 9: 12% (119) | |
| Highest BST | < 300: 75% (28) | 300–349: 40% (176) | 350–449: 26–27% (189) | ≥ 450: 13% (552) | |
| Best slot-0 move score | < 300: 64% (83) | 300–499: 28% (398) | 500–699: 13% (232) | 700–1199: 7–9% (208) | ≥ 1200: 0% (24) |

The 0.5 model sampled at T = 1 gives the same picture. These features are correlated, and the table doesn't
separate them. A team that arrives weak, damaged and with weak first moves loses to a level-7 starter.

## How the model picks moves

At wave 8 the old argmax picks slot 0 at 95% of its move decisions. Its probabilities over the four slots
barely change from one state to the next:

| Model | Legal slots | States | Mean P(slot 0..3) | Std across states |
|---|---|---|---|---|
| old | all four | 2,909 | 0.90 0.03 0.03 0.04 | 0.007 0.002 0.002 0.003 |
| old | 0–2 | 1,941 | 0.94 0.03 0.03 – | 0.004 0.002 0.002 |
| old | 1–3 (slot 0 out of PP) | 216 | – 0.31 0.27 0.43 | 0.002 0.001 0.002 |
| 0.1 | all four | 2,968 | 0.92 0.05 0.01 0.02 | 0.007 0.004 0.002 0.002 |
| 0.5 | all four | 2,914 | 0.83 0.06 0.03 0.09 | 0.010 0.003 0.002 0.004 |

So Galar Yamask keeps using Astonish (Ghost) on Pidove (×0) with Confusion in slot 1, Togedemaru uses
Nuzzle (×0.5, power 20) five times with Tackle in slot 1, and Absol uses Leer four times with Scratch
available. In lost runs the chosen move has 0.75 of the best legal move's rough damage (0.85 in won runs),
and 9% of picks are a status or immune move while a damaging one is legal (4% in won runs).

**Why:** SB3's default MLP uses tanh. In the policy branch the second layer saturates over training, and
the latent becomes nearly the same vector in every state. The value branch, which shares the features
extractor, does not:

| Checkpoint (old, 1e-5) | Policy layer 2: \|a\| > 0.95 | Policy latent std across states | Value latent std | Value std |
|---|---|---|---|---|
| 100k | 8% | 0.200 | 0.393 | 1.62 |
| 300k | 38% | 0.084 | 0.379 | |
| 500k | 54% | 0.058 | 0.368 | 3.79 |
| 1M | 68% | 0.042 | 0.362 | |
| 2M | 70% | 0.045 | 0.360 | 5.04 |

The 0.1 and 0.5 finals are the same (59–63% saturated, latent std 0.055–0.057). The move logits, relative
to each other, vary across states by 0.024–0.043 at all eight 1e-5 models measured (six checkpoints of old
from 100k, and the two other finals).

The runs at higher learning rates are not saturated and their move logits do vary with the state (std
0.65–1.24 against 0.02–0.04). But their picks are worse. On the same 5,664 logged `command` states with two
or more legal moves:

| Model | lr | Picks the best move (rough damage) | Damage / best | Picks slot 0 |
|---|---|---|---|---|
| always slot 0 | | 63% | 0.81 | 100% |
| old, 0.1, 0.5 finals | 1e-5 | 64–66% | 0.83–0.85 | 95% |
| `20261203-155941` (2M), `20261202-214448` | 3e-5 | 60–62% | 0.79–0.82 | 76–87% |
| `20261202-212505` | 1e-4 | 48% | 0.65 | 57% |
| `20261130-162133` | 3e-4 | 46% | 0.63 | 50% |

No model has learned to pick moves by matchup. The 1e-5 runs settled early on "slot 0", which is better
than anything the faster runs learned, and their tanh saturation and tiny updates keep them there. This
fits the 1e-5 runs scoring higher than the 3e-5 ones (`2026-12-03-lr-followup.md`) without playing better
in any other way.

## What better moves are worth

Old final model, argmax, its move picks replaced by the legal move of the highest rough damage:

| | Mean wave | − argmax, paired | − greedy, paired | Lost on 1–7 | 8 | 9–10 | 11–20 | 21+ | 50+ | Lost at 8, hard seeds |
|---|---|---|---|---|---|---|---|---|---|---|
| argmax | 17.97 ± 0.64 | | −7.89 ± 0.89 | 5.5% | 21.1% | 9.5% | 30.5% | 33.4% | 2.3% | 93% |
| sampled, T = 1 | 20.62 ± 0.74 | +2.65 ± 0.61 | −5.24 ± 0.91 | 1.2% | 19.3% | 5.8% | 32.5% | 41.2% | 4.7% | 64% |
| **override, all waves** | **23.81 ± 0.96** | **+5.85 ± 0.77** | **−2.04 ± 0.81** | 3.7% | 16.9% | 6.6% | 24.6% | 48.2% | 12.2% | 65% |
| override, wave 8 only | 18.26 ± 0.64 | +0.30 ± 0.29 | −7.59 ± 0.89 | 5.5% | 17.6% | 10.2% | 33.1% | 33.6% | 2.6% | 74% |
| greedy | 25.86 ± 1.01 | +7.89 ± 0.89 | | 2.6% | 13.7% | 7.0% | 23.3% | 53.4% | 14.8% | 41% |

The override changed 47% of the model's move picks (31% at wave 8). The hard seeds are selected on the
eval rows, so their argmax rate (93%) is high by construction; the other rows are fair comparisons.

- **Move choice is worth more than anything tuned so far:** +5.85 waves, against +2.65 for sampling (which
  adds catching). It closes three quarters of the gap to greedy and puts 12% of runs past wave 50.
- **The rival is mostly lost before wave 8.** Better moves at wave 8 alone gain +0.30 and cut wave-8 losses
  from 21.1% to 17.6%. Better moves from wave 1 cut them to 16.9% and gain much more later: the team arrives
  with more HP and levels, and every later battle is played better too.

## What this says

- The ~20% wave-8 rate is mostly a property of the seeds (weak teams against a level-7 starter), not of
  noise or party size. A better battle policy lowers it (greedy 13.7%, the override 16.9%) but doesn't
  remove it: greedy still loses 41% of the hard seeds.
- The policy has not learned the main battle skill, choosing a move by matchup, at any learning rate we
  tried. Its ~18 is "slot 0, plus switching, plus some catching when sampled". The catching and lr
  questions of the earlier notes were tuning around that.
- A likely reason it can't learn this: the action head is indexed by slot. Logit i is "use whatever is in
  slot i", and nothing ties it to the move in slot i except what the MLP learns, for every species and move
  set. This isn't tested here.

## Next

- Make the move choice learnable, so a run can be compared with "slot 0" (63% best, 0.81) on the logged
  states above. Options:
  - a move-aware head: score each legal move from its own features (its embedding, type, power, PP) together
    with the battle latent, so the logit of slot i sees the move in slot i;
  - keep the policy MLP from saturating: ReLU, LayerNorm, or a lower-gain init;
  - observation features per move slot: effectiveness against each foe on the field, and STAB. They are
    fair information (the game shows them) and the network wouldn't have to learn the type chart.
- Then score sampled at T = 1 as well as argmax, as the temperature note recommends.
