# Training on the real catch odds

2026-12-10, a follow-up to `2026-12-07-ball-throws.md`. Every policy so far trained on a headless game where
every Poké Ball caught (#80 fixes it; 57% of throws catch). That note's next step was to retrain on the fixed
game: a policy that learns the real odds should throw less, later and at weakened targets. It doesn't.

**Result:** on the fixed game no policy reaches greedy (25.86), and catching is not what holds them back.

- **Retraining is worse.** T's recipe (its warm start, 2M PPO) on the fixed game finishes **−1.45 ± 0.52
  waves** below old T, the same policy trained with free catches, both scored on the fixed game. It learns
  to throw less (1.51 and 0.39 throws per run against old T's 3.06), not better: its throws still catch 57%.
  It ends up with smaller parties.
- **Fine-tuning keeps old T's level.** Old T plus 1M on the fixed game: **+0.35 ± 0.48** (argmax), +0.48 ±
  0.55 (sampled), within run noise. Its finals, 24.61 and 24.78, are the best fixed-game models.
- **Catching is worth +2.1 to +2.6 waves to every model.** With the ball actions masked out, old T and the
  fine-tunes lose that much. So the gap to greedy is in battle play: **without balls they are 3.4 to 4.0
  waves behind greedy**, which never throws. Catching makes up about two thirds of it.

All runs here are on `OBS_DIM` 2606 (T's layout), with two seeds per arm. The CIs cover eval noise only;
run-to-run noise is about 1 wave (`2026-12-06-move-data.md`).

## The arms

| fixed game, eval-0..999 | | s0 | s1e6 | arm − old T | arm − greedy |
|---|---|---|---|---|---|
| **old T** (2M, every ball catching) | argmax | 23.91 | 24.78 | | −1.51 ± 0.80 |
| | sampled | 23.38 | 23.39 | | −2.47 ± 0.80 |
| **retrained** (T's warm start, 2M fixed) | argmax 1M | 21.71 | 22.12 | −2.43 ± 0.56 | −3.94 ± 0.79 |
| | argmax 2M | 23.14 | 22.66 | −1.45 ± 0.52 | −2.96 ± 0.79 |
| | sampled 2M | 22.82 | 21.63 | −1.16 ± 0.54 | −3.63 ± 0.79 |
| **fine-tuned** (old T + 1M fixed) | argmax +500k | 23.68 | 24.91 | −0.05 ± 0.43 | −1.56 ± 0.80 |
| | argmax +1M | 24.61 | 24.78 | +0.35 ± 0.48 | −1.16 ± 0.82 |
| | sampled +1M | 23.72 | 24.00 | +0.48 ± 0.55 | −2.00 ± 0.80 |
| old T, **balls masked** | argmax | 21.84 | 22.16 | −2.34 ± 0.46 | −3.86 ± 0.77 |
| fine-tuned, **balls masked** | argmax | 22.45 | 22.36 | −1.94 ± 0.52 (vs old T) | −3.45 ± 0.78 |

Old T (`runs/20261207-171110`, `runs/20261207-181645`) scored 25.60 and 26.64 on the free-catch game; on the
fixed game, 23.91 and 24.78. The retrained arm learns slower: −2.85 at 500k, closing by about 0.4–0.5 per
500k to −1.45 at 2M, still rising. The fine-tune ran 3M steps in all against the retrained arm's 2M, so
"free catches first" may be faster rather than better; the retrained arm at 3M would tell.

## How they throw

`balls.py` and `analyze.py` from `2026-12-07-ball-throws` (argmax, eval-0..999, all on the fixed game):

| | old T s0 | retrained s0 | retrained s1e6 | fine-tuned s0 | fine-tuned s1e6 |
|---|---|---|---|---|---|
| throws per run | 3.06 | 1.51 | 0.39 | 2.39 | 3.43 |
| share thrown, waves 1–7 | 14% | 9% | 2% | 7% | 13% |
| share thrown, party full | 21% | 7% | 5% | 23% | 19% |
| share thrown, enemy HP 100% | 15% | 7% | 2% | 10% | 15% |
| share thrown, enemy HP < 50% | 7% | 1% | 0% | 4% | 3% |
| throws that catch | 57% | 57% | 57% | 56% | 57% |
| party size after wave 8 | 3.90 | 3.81 | 3.54 | 3.70 | 3.94 |

No policy learned to weaken a target before throwing: every one throws most at full HP, and its throws catch
57%. The retrained policies throw less everywhere. The seed that almost stopped (0.39 per run) has the
smallest parties and the lowest score of the four trained arms' finals.

A likely reason is credit assignment. A failed throw costs a turn now, and the enemy hits back; a caught
Pokémon pays over the waves after. With free catches the throw also won the wave on the spot, an immediate
reward that taught the policy to throw. On the fixed game that signal is gone and PPO mostly learns the cost.

## Without balls

`noballs.py` plays a model's argmax with the five ball actions masked out (it then takes its next choice,
usually a move). These models never trained that way, so this is a little off their distribution, but only
at ball-legal decisions where they would have thrown:

| | with balls | balls masked | masked − with | masked − greedy |
|---|---|---|---|---|
| old T s0 | 23.91 | 21.84 | −2.07 ± 0.57 | −4.02 ± 0.86 |
| old T s1e6 | 24.78 | 22.16 | −2.62 ± 0.65 | −3.69 ± 0.85 |
| fine-tuned s0 | 24.61 | 22.45 | −2.16 ± 0.54 | −3.41 ± 0.85 |
| fine-tuned s1e6 | 24.78 | 22.36 | −2.43 ± 0.64 | −3.50 ± 0.84 |

Throwing at 57% is worth more than two waves to these policies, so the earlier picture is upside down: the
agents are not level with greedy because they catch; they catch, and still trail it, because greedy fights
better. A policy that fought as well as greedy and kept catching would be about 2 waves ahead of it.

## What this says

- Results since catching became legal overstated the agents by 1–2 waves (as `2026-12-07-ball-throws.md`
  said), and greedy is ahead of every policy on the real game.
- To retrain on the fixed game, start from a policy that already throws (fine-tune), or give it longer.
- The bigger lever is battle play: 3.5–4 waves against greedy with balls masked. Next: compare the
  policies' battle decisions with greedy's on the same states (moves, switches, targets, tera), to find
  where the waves go. The move scorer picks the best rough-damage move on ~88% of states, so switching and
  the rest are the first suspects.
- Main is now `OBS_DIM` 2670 (#79, enemy move data). Its policies (E) were also trained with free catches,
  and need the same check once #80 merges.

Scripts: `compare.py` (the tables above, from `waves/`), `noballs.py` (needs 16 bridges), `run.sh` (the
record). Outputs: `runs/catch-fixed/`, `runs/balls/`.
