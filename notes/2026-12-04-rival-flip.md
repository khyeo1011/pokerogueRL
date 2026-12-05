# What 1.7M and 1.8M did differently: they throw Poké Balls

2026-12-04, for issue #28, following `2026-12-03-lr-followup.md`. Run `runs/20261204-100000` (1e-5, 2M steps,
`--seed 0`), whose 1.7M and 1.8M checkpoints scored wave 21 on `eval-0 .. eval-999` while every other
checkpoint from 500k on scored about 18.

**Result:** the bump is not a rival decision. 1.7M and 1.8M throw a Poké Ball at wild Pokémon in the first
waves, and the other checkpoints attack. The deterministic policy decides this through an argmax that sits on a
near-tie (P(ball) about 0.42–0.48 against about 0.5 for the best move), and training never moves it far
from there. Catching grows the team from 3.7 to about 6 Pokémon by wave 8, and with a full team the wave-8 rival
loses. A single swapped ball throw gets 1.6M past the rival on 34–40% of the seeds where it lost there.

## Method

Seeds: from the per-seed eval CSVs, the 120 seeds where 1.6M lost on wave 8 and 1.7M got past it, and the 125
where 1.9M lost on wave 8 and 1.8M got past it (107 seeds are in both).

On each seed, one checkpoint played its deterministic policy while a second was asked at every decision what
it would pick (the "shadow"). The game is deterministic given the seed and the actions, so the two share the
trajectory up to the first decision they disagree on. Every replayed run ended on the same wave as in its eval
CSV (480 of 480), so the replays reproduce the eval.

A third replay played the losing checkpoint but took the winning one's action at the first disagreement only.

Last, the 35,160 decisions where a ball was legal in 1.6M's runs on all 1,000 eval seeds were scored by every
checkpoint: P(ball), and whether it is the argmax.

## The first disagreement

In all 245 seeds the first disagreement is the same decision: a `command` in a wild battle whose legal actions
include action 18 (Poké Ball) and 23 (run). The winning checkpoint throws the ball, and the losing one picks a
move. It comes on wave 1 in 89 of the 120 seeds, by wave 3 in 117, and never at the rival.

| Replay | Rival passed | Balls thrown per run | Party at start | Party at wave 8 | Mean wave |
|---|---|---|---|---|---|
| 1.6M | 0 / 120 | 0.11 | 3.68 | 3.78 | 8.00 |
| **1.7M** | **120 / 120** | **6.37** | 3.68 | **5.97** | 18.04 |
| 1.6M, 1.7M's action at the first disagreement | 41 / 120 | 1.28 | 3.68 | 4.79 | 11.36 |
| 1.9M | 0 / 125 | 0.10 | 3.71 | 3.81 | 8.00 |
| **1.8M** | **125 / 125** | **6.26** | 3.71 | **5.87** | 18.66 |
| 1.9M, 1.8M's action at the first disagreement | 50 / 125 | 1.28 | 3.71 | 4.83 | 11.90 |

The first two rows of each block pass the rival by construction (that is how the seeds were chosen). The
swap rows are the test: one Poké Ball, and the 1.6M or 1.9M policy for everything else, adds about one
Pokémon by wave 8 and gets past the rival on a third of the seeds.

## P(ball) over training

On the 35,160 ball-legal decisions of 1.6M's runs (margin: P(ball) minus the best other action's probability):

| Steps | Mean P(ball) | Ball is the argmax | Median margin | Eval mean wave |
|---|---|---|---|---|
| 100k | 0.21 | 0.0% | −0.05 | 12.53 |
| 300k | 0.28 | 0.5% | −0.10 | 17.00 |
| 500k | 0.42 | 1.8% | −0.04 | 17.92 |
| 700k–1.5M | 0.17–0.25 | 1.7–1.8% | −0.43 to −0.60 | 17.96–18.29 |
| 1.6M | 0.42 | 1.9% | −0.07 | 18.05 |
| **1.7M** | **0.48** | **91.0%** | **+0.06** | **21.07** |
| **1.8M** | **0.48** | **81.4%** | **+0.04** | **21.27** |
| 1.9M | 0.23 | 1.7% | −0.46 | 18.05 |
| 2M | 0.20 | 1.7% | −0.54 | 17.97 |

- P(ball) goes up and down between 0.17 and 0.48 with no trend. It came within a few points of the edge at
  500k and 1.6M before crossing it at 1.7M. 1.9M didn't just drop back across: P(ball) fell to 0.23.
- The eval wave follows the argmax, not the probability: 500k and 1.6M have P(ball) close to 1.7M's but
  never throw deterministically, and they score 18.
- The stochastic policy in training throws with probability 0.2–0.5 at each of these decisions all along,
  so it catches at every checkpoint. This explains why training's waves (`episodes.csv`) showed no bump at 1.7M,
  and probably part of why training waves run 1–2 above the deterministic eval.

## What this says

- **Catching is worth about 3 waves for this policy**, almost all of it at the rival: wave-8 losses fall from
  about 20% to 13%, which matches greedy's 13.7% (greedy never catches but plays everything else).
- **Training doesn't learn it.** Throwing a ball has no immediate payoff (a miss gives the enemy a free turn
  and costs HP shaping), and the payoff, a bigger team, comes about 7 waves and dozens of decisions later.
  This is a hypothesis that fits the oscillating P(ball). It hasn't been tested.
- **Which checkpoint scores best on the eval is partly a coin flip on this one preference.** Comparing
  checkpoints by eval wave mostly measures whether that coin came up "catch".

## Next

- Score the stochastic policy (`--stochastic`, seeded): it should land between the two deterministic levels
  if catching is most of the gap.
- Make catching learnable: e.g. shape the reward on party size, or count a caught Pokémon in the potential
  (`bridge/reward.ts`), so the benefit appears when it happens instead of 7 waves later.
- A fixed rule (always throw at wild Pokémon in waves 1–7 while the party has room) would show the ceiling of
  catching for the current battle policy.
