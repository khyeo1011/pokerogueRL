# Real bridge server: findings

2026-11-28, for issues #17 (protocol) and #18 (reward). pokerogue v1.12.1.1 (`bdfbef6`), Node 24.19,
sb3-contrib 2.9.2, Ryzen 9 9950X3D, RTX 5080.

**Result:** `bridge/server.ts` serves the real game. MaskablePPO with the default MLP policy trained on
4 bridges for 40,960 steps: mean waves cleared per episode rose from 7.39 to 8.86. Throughput is the
problem: 4 envs give ~250 agent steps/s, 16 give ~416, because every reset (107 ms) stalls all envs.

## How it serves

- `bridge/session.ts` plays runs one at a time. The agent gets the `command`, `target`, `switch` and
  `checkSwitch` decisions (staged control 1, #22); `greedyPolicy` answers the rest inside `step()`.
- The game needs the test harness, so the server is one never-ending test (`bridge/serve/server.serve.ts`).
  vitest resets the game between tests, but every run here is in one test, so `Session.close()` does it:
  `vi.restoreAllMocks()` and clearing `PromptHandler.runInterval`. A new GameManager throws if the
  interval is left, which is how a missed cleanup shows up.
- Python CI has no submodule, so `tests/fake_bridge.py` stands in for the bridge there.
  `bridge/test/session.test.ts` tests the real one.

## Reward

+1 per wave cleared, plus potential-based shaping: each step earns Φ(next) - Φ(prev), with
Φ = 0.2 × (party HP fraction - mean enemy HP bar fill) and Φ = 0 at the end of a run. Both sides start
at full HP (Φ = 0), so the shaping cancels out over a run and **an episode's return equals its waves
cleared**: 4.0000 and 7.0000 on the first probe runs, and `session.test.ts` checks it to 9 digits.
A truncated run gets no shaping on its last step (no observation to compute Φ from), only its waves.

## Throughput

Random masked actions through `SubprocVecEnv`, fresh bridges, agent steps only (scripted decisions are
inside the steps):

| Envs | Steps/s | Per env |
|---|---|---|
| 1 | 147 | 147 |
| 4 | 246–252 | 62 |
| 8 | 326 | 41 |
| 16 | 416 | 26 |

One bridge alone, from 6,000 steps: a step takes 5.3 ms on average (p50 4.6, p99 22, max 66). A reset
takes **107 ms** (p50 107, max 114) and is 24% of the bridge's time, with ~63 agent steps per run.

Envs step in lockstep, so a reset in any env holds up all of them. At 16 envs, ~0.25 resets per step
× 107 ms plus the slowest env's step is ~40 ms per step, or ~400 steps/s, as measured. Speeding up
the boot would help more than adding envs. It likely goes through the harness's PhaseInterceptor
(`runToTitle`, `phaseInterceptor.to("EncounterPhase")`), which polls every 50 ms
(`2026-10-17-headless-driver.md`). It did: `2026-11-28-fast-boot.md` cuts a reset to 6.5 ms, and 16
envs to 1,072 steps/s.

The training run was slower than this probe (227 fps falling to 193 over 40k steps): fps includes
the PPO updates, and a bridge slows down as it plays more waves (`2026-10-17-throughput.md`). The same
bridges after that run did 85 steps/s for 1 env and 167 for 4, against 147 and 250 fresh.

## Gotchas

- **Killing `corepack pnpm exec vitest` leaves vitest's worker running**, holding the port. The worker
  gets reparented to init, and the next start fails with `EADDRINUSE`. `scripts/start_server.sh` now
  starts each bridge in its own process group (`setsid`) and kills the whole group on exit.
- **A test playing a session must `close()` it before the test ends.** vitest restores mocks after each
  test; if the driver's hooks are taken off after that, `dispose()` puts back a restored spy, and the
  next GameManager's spy wraps it and recurses (`Maximum call stack size exceeded`).
- `gymnasium`'s `check_env` steps with unmasked random actions, so the fake bridge accepts any action.
  The real one answers a masked action with an error.
