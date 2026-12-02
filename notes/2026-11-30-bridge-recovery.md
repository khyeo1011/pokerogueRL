# Bridge recovery, and why bridges slowed down

2026-11-30, for issue #20. pokerogue v1.12.1.1 (`bdfbef6`), Node 24.19, vitest 4.1.11, sb3-contrib 2.9.2,
Ryzen 9 9950X3D (16 cores), 60 GB RAM, RTX 5080.

**Result:** a bridge that dies or hangs ends its episode as truncated and training goes on: killing one
bridge's process group with `kill -9` during a 16-env run stalled every env for 5.6 s, then play went on.
The per-wave slowdown came from lists that grew with every wave and that the game searches on every
sprite added or removed. With those emptied between runs, a bridge's speed stays flat: the 16-env
random-action probe does **1,321 steps/s over 600 runs per bridge** (it was 1,018 fresh, 239 after
~500 runs), and `scripts/train.sh 16 --timesteps 500000 --seed 0` ran at **1,081 steps/s** on average,
flat from start to end, against 287 falling from 964 to 195 for `runs/20261129-160555` (7.8 minutes
instead of 29). A bridge's heap now grows ~0.3 MB per run (was ~1.6), and `train.py` restarts all bridges
together every 1,000 runs per env to bound it, in one ~9 s stall.

## A lost bridge

- `env.py` reads each answer with a timeout, `--step-timeout` (60 s by default). It must exceed the
  driver's own `phaseTimeout` (15 s), so the driver's truncation normally fires first.
- A closed connection or a timeout mid-episode ends the episode as truncated: the last observation,
  reward 0, `waves_cleared` from the last wave seen, reason `bridge_lost` or `bridge_timeout`. The env
  logs a warning. SB3 bootstraps the value from the last observation, as for any truncation.
- The next reset reconnects, retrying for up to 120 s while the bridge restarts. An exception in a
  `SubprocVecEnv` worker would end the whole run, so the env catches all of these.
- `scripts/start_server.sh` runs each bridge in a loop that starts it again when it exits, each run in
  its own process group (`setsid`, so killing the group also kills vitest's worker, which holds the
  port), and the trap still kills them all on exit (SIGINT or SIGTERM, checked: no process left, ports
  free). A bridge that failed (non-zero exit) waits 1 s before starting again.
- A hung bridge: when the env gives up on a request, it closes the connection, and the server, seeing
  its client leave with a request running, ends its test so the process exits and restarts. Without
  that, the session would still be busy with the old request when the env reconnects, and the two
  would interleave. A synchronous infinite loop in the game would block the event loop, so the server
  couldn't notice; the env would then keep timing out on reset, give up after 120 s, and training
  would stop. None has been
  seen: the driver already truncates loops between phases (`noProgress`).
- Tests: `tests/fake_bridge.py` can die mid-episode, hang, or reset a connection as soon as it is
  accepted, and `tests/test_bridge_loss.py` checks the env truncates and then plays on once it is back.

**`kill -9` during training**, 16 bridges, `--n-steps 64` (1,024 steps per update, ~1.3 s each): the
updates with a kill took 8 s and 7 s. From the kill to the bridge listening again: 5.4 s (1 s of it the
loop's wait after a failure); the env reconnected 0.2 s later. `episodes.csv` had the two runs as
`truncated,bridge_lost` among 1,030 defeats.

**A bug found later:** when a write to the socket fails, its bytes stay in the socket file's buffer, and
closing the file flushes them again and raises `BrokenPipeError`, which killed the worker. The kill test
lost its connections on reads, so it didn't show. `_disconnect()` now ignores that error.

## Why a bridge slowed down

A throwaway probe played runs the way the server does (one never-ending test, `Session.close()`'s cleanup
between runs), logged speed and heap per block of runs, and wrote heap snapshots
(`v8.writeHeapSnapshot`) after K and 2K waves. A script diffed them by constructor and listed the
retainer paths of what grew.

Per wave, three things grew, and the first two are lists the game searches with `indexOf` on every sprite
added or removed, so every step got slower:

- **Destroyed MockSprites on the field.** `restoreRealGame()` already made the mock containers drop a
  destroyed child (#9), but only a real Phaser object: a MockSprite wraps one and isn't one itself.
  31,681 destroyed MockSprites were on `scene.field` after 1,540 waves (~20 per wave).
- **Phaser sprites in the scene's update list.** Each sprite adds itself to `scene.sys.updateList`, which
  only the scene's update loop drains, and it never runs headless (11,462 after 1,540 waves).
- **vitest's spies.** vitest keeps every spy ever made in a module-level set (`REGISTERED_MOCKS`), with
  its calls and implementation: `restoreAllMocks()` only restores. Each run's GameManager makes about
  14, and their calls (`ui.setModeInternal`'s arguments) and implementations held each run's Pokémon
  and GameManager.

Per run, four more (found after the first fix, at 200 runs):

- The party screen's icon animator kept every icon it ever animated: nothing calls its `removeAll()`.
- Phaser never removes a timer with no callback (`Clock.update` removes one once it has dispatched, and
  only a callback dispatches), and MockClock updates every timer each millisecond.
- Mock texts and images stayed in the containers they were added to: their `destroy()` does nothing a
  container can hear.
- ReloadHelper spies on each run's `GameData`, and vitest keeps the spy, so every `GameData` stayed, with
  its per-species tables.

`restoreRealGame()` (start of each run) now drops destroyed MockSprites and wraps the other mocks'
`destroy()`, empties the update list, clears the icon animators, drops callback-less timers and empties
the last run's `GameData` tables. `Session.close()` resets all spies after restoring them. pokerogue/ is
untouched. `bridge/test/session.test.ts` checks each, and each check fails with its fix taken out.

One process, real levels, 500 runs with the greedy policy on all decisions (12,212 waves):

| Runs | Before: steps/s | heap (MB) | Per-wave fix: steps/s | heap (MB) |
|---|---|---|---|---|
| 50 | 226 | 363 | 257 | 316 |
| 150 | 100 | 645 | 184 | 485 |
| 250 | 112 | 920 | 245 | 647 |
| 350 | 87 | 1,210 | 240 | 825 |
| 500 | 61 | 1,617 | 231 | 1,086 |

With the per-run fixes too, 300 runs: 240–249 steps/s throughout, heap 256 → 333 MB (+0.31 MB per run;
was ~1.6). With the random policy: 231–240 steps/s, heap +0.2 MB per run.

## Restarting bridges

Even at 0.3 MB per run, a 10M-step run (~10,000 runs per bridge at 16 envs) would grow each heap by
~3 GB. Bridges have to restart now and then.

- **Exiting cleanly:** vitest intercepts `process.exit()` in a test (the test fails and vitest exits 1).
  Ending the never-ending test instead, by resolving it, makes vitest exit 0 right away, with the net
  server and timers still open, and frees the port. The server ends its test when the env sends
  `{"cmd": "restart"}` (after answering), or after `BRIDGE_MAX_RUNS` runs, and `start_server.sh` starts
  it again at once on exit code 0.
- **Cost:** from exit to listening ~4.5 s, then the first reset (~0.5 s). Envs step together, so every
  env waits.
- **Restarting at each env's next reset serializes the restarts:** an env waiting for its bridge holds up
  the step, so the other envs can't reach their own resets until it is done. Measured on 16 bridges,
  restarting every 20 runs per env: **77 s of stall per cycle of 16 restarts**, as much as restarting each
  bridge on its own (`BRIDGE_MAX_RUNS`).
- **Restarting all at once:** `train.py`'s `BridgeRestarts` callback calls `restart_bridge()` on every env
  through `env_method`, which runs in all workers together. Each bridge exits, each env's episode in
  progress ends at its next step as truncated (`bridge_restart`), and the resets that follow wait for the
  bridges together: **~9 s of stall per cycle**, measured the same way. The cost is 16 truncated runs per
  cycle, 0.1% of runs at 1,000 runs per env.
- A bridge's listening socket closes just after its answer to `restart`, so an env can still connect in
  that gap, and the connection is then reset. The env reconnects (logged at info level after a restart).

Expected speed over a long run, from the measurements above (bridges at 1,321 steps/s, ~1.34 runs per
second per env, so 1,000 runs per env take ~750 s):

| Scheme | Stall per cycle | Steps/s |
|---|---|---|
| No restarts | none | ~1,320, but each heap grows ~0.3 GB per 1,000 runs |
| Each bridge on its own, every 1,000 runs | ~77 s | ~1,200 |
| All together, every 1,000 runs (default) | ~9 s | ~1,305 |
| Warm spares (a booted bridge to switch to) | ~0.5 s | ~1,320, with 16 more processes (not built) |

Defaults: `--bridge-runs 1000`; `BRIDGE_MAX_RUNS=2000` in `start_server.sh` as a backstop for clients
other than `train.py`.

## Measurements

**Random masked actions, 16 envs, 600 runs per bridge** (`SubprocVecEnv`, `env_method("action_masks")`):

| Runs per bridge | Steps/s |
|---|---|
| 50 | 1,237 |
| 100–300 | 1,318–1,339 |
| 350–600 | 1,315–1,346 |

1,321 steps/s over 592,816 steps. Each bridge's worker ended at ~745 MB RSS.

**By number of envs** (2026-12-01), 100 runs per bridge, fresh bridges, with
`uv run python -m pokerogue_rl.probe --num-envs N --runs 100 --window 25`:

| N | Steps/s, runs 0–25 | runs 75–100 | Overall | Per env |
|---|---|---|---|---|
| 4 | 470 | 524 | 502 (24,332 steps in 48 s) | ~130 |
| 8 | 722 | 827 | 779 (49,424 steps in 63 s) | ~100 |
| 16 | 1,237 (runs 0–50) | 1,318–1,346 (runs 100–600) | 1,321 | ~83 |

Each doubling of N gives ~1.6× the steps/s, not 2×. This wasn't profiled. Likely causes: the envs step
in lockstep, so each step waits for the slowest env, and the 16 cores also run each bridge's vitest main process and each env's SubprocVecEnv
worker. Every run ended in defeat; no bridge was lost or timed out.

**Training**, `scripts/train.sh 16 --timesteps 500000 --seed 0` (`runs/20261130-162133`, not committed):

| Steps | Old run: s per update (16,384 steps) | steps/s | This run: s per update | steps/s |
|---|---|---|---|---|
| 16k | 17 | 964 | 16 | 1,024 |
| 98k | 25 | 655 | 15 | 1,092 |
| 262k | 48 | 341 | 15 | 1,092 |
| 426k | 74 | 221 | 15 | 1,092 |
| 508k | 84 | 195 | 16 | 1,024 |

507,904 steps in 470 s, 1,081 steps/s (old: 287). No bridge restarted (~513 runs per env, under
`--bridge-runs 1000`).

Waves cleared per run (the same seeds; PPO on the GPU isn't bit-reproducible, so the runs differ):

| Steps | Old: runs | mean | ≥ 10 | ≤ 5 | This run: runs | mean | ≥ 10 | ≤ 5 |
|---|---|---|---|---|---|---|---|---|
| 0–41k | 660 | 7.31 | 12.6% | 26.1% | 665 | 7.23 | 12.3% | 26.5% |
| 100k–200k | 1,634 | 8.41 | 20.4% | 19.0% | 1,635 | 8.56 | 22.1% | 14.7% |
| 400k–end | 1,653 | 10.10 | 33.0% | 11.9% | 1,679 | 9.84 | 31.6% | 12.9% |

The same learning curve, in a quarter of the time. The old run had 12 runs truncated by `phaseTimeout`;
this one had none, which suggests the aged bridges were slow enough to take 15 s on a phase.

## Open

- Each bridge's vitest main process holds ~650 MB besides its worker, a fixed cost per bridge.
- The 0.2–0.3 MB a run still leaves (vitest's spies themselves, among others) isn't tracked down.
- Memory, not speed, now sets how often bridges restart. 16 bridges at 600 runs each took ~25 GB
  (workers ~0.75 GB each, vitest main processes ~0.65 GB each).
