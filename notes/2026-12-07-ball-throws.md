# Where the models throw balls, and why every throw caught

2026-12-07, a follow-up to `2026-12-06-move-data.md`, which puts part of C's argmax gain over the baseline
down to catching. Where do the 2M models throw Poké Balls, and does throwing pay?

**Result:** in the headless game **every Poké Ball caught.** pokerogue's test harness mocks
`tweens.addCounter` to call only `onComplete`. The capture's shake checks run in `onRepeat`, so they never
ran, and `onComplete` is the catch. The models learned that, and throw most where a free Pokémon helps most:
early waves, the first decision of a wave, and a full enemy HP bar. With the shake checks restored (branch
`fix/capture-shake-checks`), 57% of throws catch. The same T policy then scores **−1.70 ± 0.56 waves**
lower on the same seeds: 25.63 → 23.93. Greedy never throws, so its 25.86 stands. On the real game, T is
~1.9 waves short of greedy, not level with it. Every result since catching became legal was measured on
this easier game.

## The bug

`AttemptCapturePhase` (pokerogue `src/phases/attempt-capture-phase.ts`) plays the shakes as a counter tween,
`repeat: 4, repeatDelay: 500`. Each `onRepeat` makes one shake check (`randBattleSeedInt(65536) <
shakeProbability`) and on a miss calls `shakeCounter.stop()` and `failCatch()`. `onComplete` calls
`catch()`. The harness's mock (`test/framework/game-wrapper.ts`) is

```ts
addCounter: data => { if (data.onComplete) data.onComplete(); },
```

so the checks were skipped and the catch always ran. The mystery-encounter catch
(`encounter-pokemon-utils.ts`) has the same shape.

The fix, in `bridge/run.ts` with the harness's other changes undone by `restoreRealGame()`, wraps
`addCounter`. A counter with `repeatDelay` and `onRepeat` (only the two shake counters have them) runs its
repeats and then `onComplete` in a microtask, unless `stop()` was called. Other counters keep the mock. The
microtask is needed: `onRepeat` calls `shakeCounter.stop()`, and `shakeCounter` is only assigned once
`addCounter` returns. The bridge tests (392) pass.

One `balls.py` pass on the fix's bridges failed: a bridge answered "step called with no run in progress".
It was not the fix. Two scripts (`runs/phase3.sh` and its corrected copy `phase3b.sh`) were running at
once. The first's bridges never started (a relative log path after a `cd`), its ports-listening check saw
the second's, and two `balls.py` processes played on the same 16 bridges. A bridge's clients share its one
session, so a step of one landed on a run the other had ended; both failed within 2 s. The passes with
one client ran clean. A bridge now refuses a second client (`fix/one-client-per-bridge`).

## Where they throw (every throw catching)

`balls.py` plays each model's argmax on `eval-0 .. eval-999` and records every decision where a ball is
legal. `analyze.py` splits them. Throws per run and share of ball-legal decisions thrown:

| | warm-s3 2M | C 2M s0 | C 2M s1e6 | T 2M s0 |
|---|---|---|---|---|
| all | 4.53, 20% | 3.70, 14% | 3.67, 13% | 2.80, 8% |
| waves 1–7 | 2.57, 28% | 2.12, 21% | 2.19, 22% | 1.28, 11% |
| waves 11–20 | 1.04, 16% | 0.95, 13% | 0.90, 11% | 0.95, 11% |
| waves 21+ | 0.49, 9% | 0.25, 3% | 0.18, 2% | 0.25, 2% |
| party full, waves 1–7 | 65% | 49% | 50% | 37% |
| first decision of a wave | 29% | 21% | 20% | 13% |
| later decisions | 8% | 6% | 5% | 4% |
| enemy HP 100% | 28% | 18% | 19% | 12% |

- **Early, and on sight.** About half of all throws (46–57%) are on waves 1–7, mostly at the first decision,
  against a full-HP enemy. With every throw catching there is no reason to weaken the target first.
- **A full party still throws.** On waves 1–7 a full party throws at half its chances (C). A catch with a
  full party asks greedy to keep the party, so the throw only ends the battle. It is a free win of the
  wave, with no damage taken.
- **Better policies throw less.** warm-s3 → C → T: 4.5 → 3.7 → 2.8 throws per run, mostly fewer on waves
  1–7. A policy that wins its fights needs fewer free wins.

## With the shake checks (T 2M s0)

| | unfixed | fixed |
|---|---|---|
| mean wave (eval-0..999) | 25.63 | 23.93 |
| throws per run | 2.80 | 3.06 |
| throws that catch | 100% | 57% |
| share thrown, first decision of a wave | 13% | 10% |
| share thrown, later decisions | 4% | 10% |
| party size at the first ball-legal decision after wave 8 | 4.16 | 3.90 |

The policy was trained where throws can't fail, and now 43% fail. A failed throw costs the turn, and the
enemy hits back. It also throws again more often: later decisions are 4% → 10%. The paired difference over
the same 1000 seeds is −1.70 ± 0.56 waves. On 73% of seeds the final wave is the same.

## What this says

- Catching has been worth more to the agent than it is in the real game. The fix changes the game the agent
  trains on. Earlier results were measured with free catches: `2026-12-04-catch-rule.md`,
  `2026-12-05-sampled-eval.md` and `2026-12-05-temperature.md` among them, and every comparison with
  greedy. The catch-rule note's "+1.0 wave from throwing when the party is already full" is this bug: a ball
  that always catches is a free win of the wave. Comparisons between models stay fair, because all were evaluated on the same
  game, but absolute waves are inflated by ~1–2 for policies that throw.
- Next: retrain on the fixed game. A policy that learns real catch odds should throw
  less, later and at weakened targets, or not at all, as greedy does.

Scripts: `2026-12-07-ball-throws/balls.py` (needs 16 bridges), `analyze.py`, `run.sh` (the record).
Outputs: `runs/balls/`.
