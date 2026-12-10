# Move data for the enemy's revealed moves

2026-12-07, a follow-up to `2026-12-06-move-data.md`, whose `Next` left it open. Our own moves have carried
their type, category, power and accuracy since #77. An enemy move slot held only whether it was revealed,
its move ID and PP used. This branch gives revealed enemy moves the same data.

**Result: not settled.** Warm start **E** (T's recipe and logs, `2026-12-07-train-seed-start.md`) trained
PPO 2M at two seeds. E's seed-0 run reaches **28.44 argmax**, the highest final so far. Its seed-1e6 run
reaches 26.66, level with T's best. Over both seeds, E − T at 2M is +1.43 ± 0.66 argmax and +0.35 ± 0.61
sampled. At 1M, though, E is behind (−1.71 ± 0.58). E's two seeds differ by 1.78 at the final, and those
±s cover only the eval seeds, not that run-to-run spread. With two runs per arm, one high run can make the
argmax gap. It would take more seeds to tell whether E is better. It costs nothing measurable, so it can
stay in.

## The encoding

`bridge/encoding.ts`: each enemy move slot (`ENEMY_MOVE_WIDTH` 3 → 11) appends what an own move slot has
after its ID. The data is written by one helper, `encodeMoveData`, used by both:

- the move's type ID, embedded like the other type slots;
- its category, one-hot (physical, special, status);
- has-power flag and power / 100;
- can-miss flag and accuracy / 100.

An enemy move carries its base type, `allMoves[id].type`. The shown type the client sees for our own moves
(after abilities, Hidden Power and the like) isn't fair information for the enemy. `ENEMY_WIDTH` 175 → 207,
`OBS_DIM` 2606 → 2670 (`bridge/server.ts`, `env.py`, `network.py`'s `ENEMY_WIDTH`), and `obs_spec.json`
regenerated (72 type slots). Encoding tests 17/17, pytest 38, ruff clean.

`convert.py` converts 2382 or 2606 observations to 2670 offline from the move table, and `strip()` undoes
it. `check_convert.py` plays random actions on the 2670 bridge, strips each observation to 2606 and converts
it back: **0 values differ** over 2,001 observations with 3,011 revealed enemy move slots.

## Warm start E

`warmstart.py` is `2026-12-06-move-data/warmstart.py` with this converter. It ran on T's 38,521 train-seed
states at spread 3, without the move ID: 97% train, 89% test best-move picks (T: 97%, 90%). The scorer reads
only our moves, so the enemy data reaches it only through the shared trunk, and the start is the same as T's.

## PPO 2M

Seeds 0 and 1e6, evaluated on `eval-0 .. eval-999` (mean wave; greedy 25.86). T is
`2026-12-07-train-seed-start.md`'s:

| ckpt | T s0 | T s1e6 | E s0 | E s1e6 | E − T (both seeds) |
|---|---|---|---|---|---|
| argmax 500k | 21.96 | 21.93 | 21.54 | 20.75 | −0.80 ± 0.42 |
| argmax 1M | 24.74 | 25.38 | 22.24 | 24.46 | −1.71 ± 0.58 |
| argmax 1.5M | 25.46 | 25.83 | 26.59 | 25.87 | +0.58 ± 0.63 |
| argmax final | 25.60 | 26.64 | **28.44** | 26.66 | +1.43 ± 0.66 |
| sampled 500k | 20.69 | 20.07 | 20.06 | 19.98 | −0.36 ± 0.49 |
| sampled 1M | 23.84 | 24.04 | 22.36 | 23.78 | −0.87 ± 0.57 |
| sampled 1.5M | 24.09 | 24.98 | 25.13 | 25.23 | +0.64 ± 0.60 |
| sampled final | 25.37 | 25.44 | 25.87 | 25.64 | +0.35 ± 0.61 |

- **E starts slower and finishes higher**, mostly through one run. E s0 went 22.24 → 26.59 → 28.44 argmax
  from 1M on, a climb no other run has made. Its sampled play is level with T's (25.87).
- E s0 vs greedy: +2.58 ± 0.95 argmax. As for T, that is on the headless game where every Poké Ball catches
  (`2026-12-07-ball-throws.md`), so it says nothing yet about the real game.
- Steps/s: 742 and 713 (T: 733 both). The 2.4% more values cost nothing visible next to the depth effect
  (`2026-12-07-training-speed.md`).

## Next

- More seeds for E and T, or E's s0 played on the catch-fixed bridge, before deciding.
- Whether E's 28.44 comes from reading enemy moves: compare its choices (switches, move picks) when an enemy
  threat is revealed with T's.

Scripts: `2026-12-07-enemy-move-data/convert.py`, `check_convert.py` (needs 16 bridges of this layout),
`warmstart.py`, `run.sh` (the record). Wave CSVs: `waves/`. Outputs: `runs/enemy-move-data/` of the main
checkout. The runs are in this worktree's `runs/20261207-194034` and `runs/20261207-204535`.
