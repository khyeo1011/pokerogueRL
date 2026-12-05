# A fixed catch rule: how much catching is worth, and why

2026-12-04, for issue #28, following `2026-12-04-rival-flip.md`. That note found that the 1.7M and 1.8M
checkpoints of `runs/20261204-100000` (1e-5, 2M steps) score wave 21 instead of 18 because they throw Poké
Balls at wild Pokémon. This note puts fixed catch rules on top of the run's final model (`model.zip`, 2M
steps, which never throws) and scores them on `eval-0 .. eval-999`. The goals are the ceiling of catching for
this battle policy, and whether team size or team quality matters.

**Result:** catching accounts for most of 1.7M's gain, though not quite as expected. About 1.5 waves come from a
full party by wave 8, and team quality adds little (+0.55 ± 0.52 for the better half of the catches). Another
**+1.0 wave comes from throwing at wild Pokémon when the party is already full**. Then the catch is released,
and the ball just ends the battle with no damage taken. Together they reach 20.51, against 1.7M's 21.07.

## Method

- A one-off script (not in the repo) wraps the model's deterministic policy. At a `command` decision in a wild
  battle (`obs[1917] == 0`) on waves 1–7, with a ball legal and fewer than 6 Pokémon in the party, it throws the
  cheapest legal ball. Otherwise the model acts. Envs and seeds are as in `pokerogue_rl.evaluate.play` (env i
  of 16 plays `eval-i`, `eval-(i+16)`, ...), so the results pair per seed with the model's eval CSV.
- **Variants:** a BST threshold on the enemy's **final evolution**, the highest base stat total in its
  evolution line (dumped from `speciesDataRegistry` with `getEvolutionLevels()`). Also, all waves instead of
  1–7, and with a full party too.
- **Thresholds:** at the first ball-legal decision of each such wave in the 2M model's runs (5.7 per run), the
  final-evolution BST is 395 / 415 / **455** / 488 / 499 at the 10th / 25th / 50th / 75th / 90th percentile.
  ≥ 455 and < 455 split the encounters in half, which isolates quality: both end with the same party size.
- **Check:** the wrapper with no rule reproduced the model's stored eval CSV on 995 of 1,000 seeds (mean
  17.98 against 17.97). This is more than the ~1 in 1,000 game-side nondeterminism of
  `2026-12-01-evaluation.md`, but the wrapper doesn't change actions there, and the mean moved by 0.01.
- Paired differences are per seed, with `pokerogue_rl.evaluate.mean_ci`. Greedy is from
  `2026-10-19-greedy-baseline/waves.csv` on the same seeds.

## Results

| Rule on top of the 2M model | Mean wave (95% CI) | vs 2M (paired) | Balls per run | Party at wave 8 |
|---|---|---|---|---|
| none | 17.98 ± 0.64 | | 0 | 3.69 |
| waves 1–7, party has room | 19.47 ± 0.70 | +1.49 ± 0.54 | 2.97 | 6.00 |
| … only if final-evolution BST ≥ 455 | 19.88 ± 0.68 | +1.90 ± 0.52 | 2.41 | 5.64 |
| … only if final-evolution BST < 455 | 19.33 ± 0.68 | +1.35 ± 0.48 | 2.32 | 5.63 |
| … only if final-evolution BST ≥ 490 | 19.41 ± 0.68 | +1.43 ± 0.41 | 1.25 | 4.73 |
| every wave, party has room | 19.46 ± 0.69 | +1.48 ± 0.54 | 2.98 | 6.00 |
| **every wave, full party too** | **20.51 ± 0.69** | **+2.53 ± 0.59** | 7.42 | 6.00 |
| 1.7M checkpoint, no rule | 21.07 ± 0.70 | +3.09 ± 0.59 | 6.34 (its own) | 5.80 |
| greedy | 25.86 ± 1.01 | | 0 | |

Where runs end:

| Lost on wave | 2M | Waves 1–7, room | BST ≥ 455 | Every wave, full too | 1.7M | Greedy |
|---|---|---|---|---|---|---|
| 1–7 | 5.5% | 1.7% | 1.1% | 0.7% | 0.7% | 2.6% |
| 8 (rival) | 21.2% | 20.7% | 17.0% | 15.4% | 13.8% | 13.7% |
| 9–10 | 9.3% | 8.4% | 9.6% | 8.5% | 7.7% | 7.0% |
| 11–20 | 30.6% | 30.2% | 32.3% | 33.7% | 34.5% | 23.3% |
| 21 or later | 33.4% | 39.0% | 40.0% | 41.7% | 43.3% | 53.4% |
| 50 or later | 2.3% | 3.1% | 2.8% | 3.2% | 4.0% | 14.8% |

Paired differences between rules:

| | Difference |
|---|---|
| BST ≥ 455 − BST < 455 (same party size) | +0.55 ± 0.52 |
| BST ≥ 455 − waves 1–7, room | +0.41 ± 0.42 |
| every wave with full party − waves 1–7, room | **+1.04 ± 0.38** |
| 1.7M − every wave with full party | +0.56 ± 0.37 |

## What 1.7M does

Logged on the same seeds, 1.7M throws 6.34 balls per run (6,321 Poké Balls, 20 Great, 3 Ultra), about one per
wild wave it throws at, all run long: 4.6 per run on waves 1–7 and 1.7 on waves 9 and later. **61% of its
throws come with a full party.** The final-evolution BST of its targets has the same median as the
encounters overall (455), so it doesn't pick by quality.

With a full party a successful catch opens the `catch` stage. `greedyPolicy` answers it (only `command`,
`target`, `switch` and `checkSwitch` go to the network, `NETWORK_STAGES` in `bridge/session.ts`) with
`keepParty`, which releases the Pokémon. The battle ends at once: no HP, PP or status lost, and no XP gained.

## What this says

- **Team size is worth about 1.5 waves** to this policy, almost all of it on waves 1–7. Continuing to catch
  later adds nothing while the party is full anyway.
- **Quality is a small extra:** +0.55 ± 0.52 for the better half of the encounters, at equal party size. A
  reward on final-evolution BST would target a fraction of a wave; a party-size term targets the 1.5.
- **Catch-and-release as a battle skip is worth about 1 wave**, and it shows up as fewer early losses and
  fewer rival losses (15.4% against 20.7%). This is the agent's own `command` decision, so a party-size term
  won't teach it. In principle the HP shaping already pays for it (a caught enemy counts like a KO, and no
  HP is lost), but only when the ball hits, and the gain shows up later as more HP left for the next battles.
- **1.7M still has +0.56 ± 0.37** over the best rule: its other battle decisions differ too (654 seeds
  changed from 1.6M).
- **Greedy never catches.** Greedy plus this rule would be a stronger baseline, and probably a better
  target for the "beat greedy" milestones.

## Next

- A party-size term in Φ (`bridge/reward.ts`, e.g. 0.1 × party members; SHAPING is 0.2), trained 2M steps
  at 1e-5 and scored like `runs/20261204-100000`. It should make the 1.5 waves learnable. Watch whether
  P(ball) at full party moves too.
- Score greedy + catch rule on `eval-0..999` (and maybe the 10,000 seeds) as a second baseline.
- `--stochastic` for `pokerogue-eval`, still queued.
