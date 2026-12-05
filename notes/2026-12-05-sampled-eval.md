# Sampled evaluation, and two party-size shaping runs

2026-12-05, for issue #28, following `2026-12-04-catch-rule.md`. That note found that catching is worth
1.5–2.5 waves to the 2M model of `runs/20261204-100000`, and that the model never catches. This note tries
to make catching learnable with a party-size term in the shaping, at 0.1 and at 0.5 per Pokémon. It also
scores every model with sampled actions (`pokerogue-eval --stochastic`, PR #71) as well as with the
argmax.

**Result:** the argmax was hiding what the policy learned. From about 900k steps on, the sampled policy scores
20–20.6 in all three runs, against a flat ~18 for the argmax. It throws about 5.4 balls per run and reaches
wave 8 with 5.4 Pokémon, much as the 1.7M checkpoint did under argmax. The **1.7M/1.8M bump of
`2026-12-04-rival-flip.md` is an argmax artifact**: sampled, those checkpoints are no better than their
neighbours. The party term only speeds up the first 500k steps (+2.1 waves at 300k at 0.5, sampled). It
doesn't change where training levels off or how often the policy throws.

## Runs

All three: 2M steps, lr 1e-5, `--seed 0`, 16 envs, defaults otherwise (`gamma` 0.999, `ent_coef` 0.01,
`n_steps` 1024, `batch_size` 512). Only the reward differs (`bridge/reward.ts` on branch
`feature/party-shaping`, not merged):

| Run | Reward |
|---|---|
| `runs/20261204-100000` ("old") | main: +1 per wave, HP shaping (SHAPING 0.2) |
| `runs/20261204-192409` ("0.1") | plus 0.1 × (party size − starting party size) in the potential |
| `runs/20261205-014255` ("0.5") | the same at 0.5 |

The party term is measured from the starting party, so the potential is 0 at the first decision and a run's
return is still the waves it cleared. At 0.5 the potential reaches 2.7, more than a wave partway through a
run; a defeat takes it back.

## Method

- Every checkpoint and `model.zip` of each run is scored on `eval-0 .. eval-999` twice: argmax (as before)
  and sampled (`--stochastic`). Paired differences are per seed, with `pokerogue_rl.evaluate.mean_ci`.
- **Sampling seed.** In the first version of `--stochastic`, torch was seeded once per model. A rerun on real
  bridges then matched on only 668 of 1,000 seeds. One run that played out differently changed which draws
  every later run on its env got. The merged version seeds a generator per run from (seed, run) through
  `SeedSequence`, because torch's CPU generator keeps only the low 32 bits of a seed. A rerun of
  `runs/20261204-192409`'s 2M checkpoint then matches on 998 of 1,000 seeds (20.60 against 20.59), like
  argmax. The old and 0.1 sampled scores below come from the first version; their means are valid samples
  of the policy, but rerunning the current code would give different per-seed values. The 0.5 scores use the
  per-run version.
- **Throws under sampling:** the catch-rule wrapper of `2026-12-04-catch-rule.md`, with no rule and the model
  sampling (torch seeded once). It logs the model's own throws and its party at wave 8.
- **P(ball):** the mean probability of the ball action (Poké Ball, action 18) on the 35,052 ball-legal
  decisions along the 0.5 final model's argmax runs, split by whether the party has room.

## Results

### Argmax against sampled

| Steps | old argmax | old sampled | sampled − argmax | 0.1 argmax | 0.1 sampled | sampled − argmax |
|---|---|---|---|---|---|---|
| 100k | 12.53 | 10.97 | −1.56 ± 0.52 | 16.99 | 11.37 | −5.63 ± 0.56 |
| 300k | 17.00 | 14.93 | −2.08 ± 0.52 | 17.90 | 17.44 | −0.46 ± 0.57 |
| 500k | 17.92 | 17.79 | −0.13 ± 0.58 | 18.05 | 19.40 | +1.35 ± 0.57 |
| 700k | 18.16 | 19.38 | +1.22 ± 0.62 | 18.14 | 19.59 | +1.45 ± 0.60 |
| 1M | 17.96 | 20.16 | +2.20 ± 0.63 | 18.29 | 19.80 | +1.50 ± 0.64 |
| 1.2M | 18.15 | 20.45 | +2.30 ± 0.67 | 18.32 | 19.73 | +1.42 ± 0.60 |
| 1.4M | 18.15 | 20.56 | +2.41 ± 0.61 | 18.32 | 20.48 | +2.17 ± 0.61 |
| 1.6M | 18.05 | 20.06 | +2.01 ± 0.61 | 18.46 | 19.92 | +1.46 ± 0.62 |
| 1.7M | **21.07** | 19.63 | −1.44 ± 0.55 | 18.27 | 20.34 | +2.07 ± 0.61 |
| 1.8M | **21.27** | 20.04 | −1.23 ± 0.61 | 18.30 | 20.29 | +2.00 ± 0.59 |
| 1.9M | 18.05 | 20.23 | +2.18 ± 0.62 | 18.30 | 20.20 | +1.89 ± 0.60 |
| 2M | 17.97 | 20.41 | +2.44 ± 0.59 | 18.30 | 20.20 | +1.90 ± 0.59 |
| model.zip | 17.97 | 20.62 | +2.65 ± 0.61 | 18.30 | 20.44 | +2.14 ± 0.57 |

`model.zip` is one rollout past the 2M checkpoint (2,015,232 steps), not the same weights.

Below 500k steps the sampled policy is still too random and the argmax scores higher. From 900k on, sampled
play leads by about 2 waves at every checkpoint except 1.7M and 1.8M of the old run. Those two have the
argmax tipped over the ball/attack tie, and lose to sampling by 1.2–1.4.

### The party term

| Steps | 0.5 argmax | 0.5 sampled | old sampled | 0.1 sampled | 0.5 − old, sampled | 0.5 − 0.1, sampled |
|---|---|---|---|---|---|---|
| 100k | 17.99 | 11.28 | 10.97 | 11.37 | +0.31 ± 0.36 | −0.08 ± 0.37 |
| 200k | 17.76 | 14.77 | 13.50 | 14.21 | +1.27 ± 0.44 | +0.56 ± 0.48 |
| 300k | 17.97 | 17.04 | 14.93 | 17.44 | **+2.11 ± 0.52** | −0.40 ± 0.54 |
| 400k | 17.77 | 18.45 | 16.26 | 18.58 | **+2.20 ± 0.54** | −0.13 ± 0.57 |
| 500k | 17.77 | 18.82 | 17.79 | 19.40 | +1.03 ± 0.56 | −0.58 ± 0.58 |
| 700k | 18.00 | 19.52 | 19.38 | 19.59 | +0.15 ± 0.60 | −0.07 ± 0.59 |
| 1M | 18.22 | 20.36 | 20.16 | 19.80 | +0.20 ± 0.60 | +0.56 ± 0.59 |
| 1.3M | 18.23 | 20.34 | 19.36 | 19.91 | +0.98 ± 0.60 | +0.42 ± 0.60 |
| 1.5M | 17.92 | 20.10 | 20.31 | 19.87 | −0.21 ± 0.60 | +0.23 ± 0.57 |
| 1.8M | 18.44 | 19.11 | 20.04 | 20.29 | −0.92 ± 0.59 | −1.18 ± 0.63 |
| 2M | 17.83 | 19.72 | 20.41 | 20.20 | −0.69 ± 0.63 | −0.49 ± 0.61 |
| model.zip | 17.95 | 20.01 | 20.62 | 20.44 | −0.60 ± 0.62 | −0.43 ± 0.64 |

0.1 and 0.5 learn alike: both are about 2 waves ahead of the old reward at 300k–400k, sampled, and level
with it from 700k. At the end 0.5 is a little behind, but no single gap is significant. Training waves
cleared per 100k steps (sampled, training seeds) tell the same story:

| Run | 100k | 200k | 300k | 400k | 500k | 600k | 700k | … 2M |
|---|---|---|---|---|---|---|---|---|
| old | 8.2 | 11.0 | 12.9 | 14.8 | 16.3 | 17.5 | 18.3 | 18.5–19.6 |
| 0.1 | 8.0 | 11.4 | 14.6 | 17.7 | 17.9 | 18.8 | 19.3 | 18.5–19.4 |
| 0.5 | 8.2 | 11.6 | 14.3 | 17.0 | 18.6 | 18.4 | 19.4 | 18.0–19.7 |

PPO diagnostics of the 0.5 run, median over its second half: approx_kl 0.002, clip_fraction 0.18%,
entropy_loss −0.57, explained variance 0.77, as in the old run.

### P(ball)

Along the 0.5 final model's runs (the party is full at 7.9% of the ball-legal decisions):

| Model | P(ball), party has room | P(ball), full party | Argmax is the ball (room / full) |
|---|---|---|---|
| 0.5 300k | 0.22 | 0.22 | 1.4% / 5.5% |
| 0.5 500k | 0.17 | 0.18 | 1.4% / 5.5% |
| 0.5 1M | 0.21 | 0.23 | 1.4% / 5.5% |
| 0.5 1.5M | 0.37 | 0.41 | 1.4% / 5.5% |
| 0.5 2M | 0.22 | 0.29 | 1.3% / 5.5% |
| 0.5 model.zip | 0.25 | 0.32 | 1.3% / 5.5% |
| 0.1 model.zip | 0.18 | 0.27 | 1.3% / 5.4% |
| old model.zip | 0.21 | 0.27 | 1.3% / 5.4% |

The 0.5 term moves P(ball) with room from 0.21 to 0.25 in the final models. That is within the swing between
the 0.5 run's own checkpoints (0.17–0.37). The argmax picks the ball at the same 1.3–1.4% of decisions in
every model, as in the 0.1 run. These are probably decisions where the ball is the only sensible action.

### What sampled play does

The final models with sampled actions, model's own throws (eval-0..999):

| Final model, sampled | Mean wave | Throws per run | Waves 1–7 / 9+ | With a full party | Party at wave 8 |
|---|---|---|---|---|---|
| old | 20.62 | 5.38 | 2.73 / 2.65 | 56% | 5.39 |
| 0.1 | 20.44 | 5.00 | 2.28 / 2.72 | 54% | 5.18 |
| 0.5 | 19.78 | 5.43 | 3.00 / 2.43 | 56% | 5.49 |
| old, argmax | 17.97 | 0 | | | 3.69 |
| old 1.7M, argmax | 21.07 | 6.34 | 4.6 / 1.7 | 61% | 5.80 |

Nearly all throws are Poké Balls at wild Pokémon (none in trainer battles). Under sampling the final models
catch much as 1.7M did under argmax, including catch-and-release with a full party. (0.5's 19.78 here
against 20.01 above: the wrapper seeds torch once, the eval seeds per run.)

Where runs end, final models:

| | 1–7 | 8 (rival) | 9–10 | 11–20 | 21+ | 50+ | Mean |
|---|---|---|---|---|---|---|---|
| old, argmax | 5.5% | 21.1% | 9.5% | 30.5% | 33.4% | 2.3% | 17.97 |
| old, sampled | 1.2% | 19.3% | 5.8% | 32.5% | 41.2% | 4.7% | 20.62 |
| 0.1, argmax | 4.4% | 20.2% | 9.2% | 33.3% | 32.9% | 3.1% | 18.30 |
| 0.1, sampled | 1.4% | 20.3% | 5.4% | 30.8% | 42.1% | 4.7% | 20.44 |
| 0.5, argmax | 5.3% | 21.0% | 9.5% | 31.5% | 32.7% | 2.3% | 17.95 |
| 0.5, sampled | 1.8% | 21.5% | 5.6% | 32.4% | 38.7% | 4.3% | 20.01 |

Every run ends in defeat in both modes (no truncations), so sampling isn't escaping a stuck argmax.
Sampling cuts losses on waves 1–7, as every catch rule did, and on waves 9–10. Unlike 1.7M (13.8% rival losses)
and the catch rule that also throws with a full party (15.4%), **sampling doesn't cut losses at the wave-8
rival** (19–22%). A likely reason, untested: sampling also
plays random weak moves in the hardest fight, which offsets the bigger team.

## What this says

- **Evaluate with sampled actions.** The argmax hid a learned behaviour worth about 2.5 waves. Its ball/attack
  near-tie turned a small change in P(ball) into a 3-wave jump (1.7M, 1.8M). Conclusions drawn from
  argmax checkpoint curves (`2026-12-03-lr-followup.md`: "levels off at about wave 18";
  `2026-12-04-rival-flip.md`) describe the argmax, not what the policy learned. Below about 500k steps the
  argmax is still the better score.
- **The policy has learned to catch, at about P(ball) 0.2–0.3**, enough that sampling throws 5 balls per run.
  It hasn't learned to commit: the argmax still attacks.
- **Party-size shaping doesn't help.** At 0.1 and 0.5 it speeds up the first 500k steps and changes nothing
  after. That is what potential-based shaping should do (Ng, Harada & Russell 1999). It can't change
  which policy is best, only how fast a learner gets there, and the plateau is not a missing reward signal.
  The full-party throw (+1.0 wave per the catch-rule note) isn't rewarded by a party-size term anyway.
- **No model won a run**, sampled or argmax.

## Memory

16 bridges hold about 25 GB right after start (about 1.55 GB each), more than the 650 MB each assumed before. They
grow to about 42 GB over one 21-model scoring call (about 1,400 runs per bridge). The first sampled scoring
was stopped for memory pressure at that size. With 16 GB more swap the 0.5 run completed; its lowest
MemAvailable was 2.2 GB. Restart bridges between scoring calls.

## Next

- Make sampled scoring the default for checkpoint curves (or score both), and report the sampled final.
- Sampling at a lower temperature, or a policy that samples only the ball/attack choice, might keep the
  catching without the random moves at the rival.
- If the plateau is optimizer-side: approx_kl stays about 0.002 and P(ball) wanders between checkpoints. A
  longer run, or an lr between 1e-5 and 3e-5, scored sampled, would show whether PPO sharpens it.
