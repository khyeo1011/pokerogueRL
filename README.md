# pokerogueRL

Reinforcement learning agents for [PokéRogue](https://github.com/pagefaultgames/pokerogue).

The game runs headlessly in Node, one process per environment (the **bridge**). Python training code talks to each bridge over a local TCP socket via a Gymnasium env.

```
train.py ── SubprocVecEnv ──┬── PokeRogueEnv ──TCP:7700── bridge/server.ts
                            ├── PokeRogueEnv ──TCP:7701── bridge/server.ts
                            └── ...
```

> **Status:** the bridge serves the real game (`bridge/server.ts`, `bridge/session.ts`): the agent answers battle decisions (moves, targets, switches) and the greedy baseline answers the rest. Each episode is a run with a new random team. The reward is +1 per wave cleared plus HP shaping that cancels out over a run (`bridge/reward.ts`), so an episode's return is the waves it cleared. `train.py` trains MaskablePPO: the observation's ID slots (species, moves, items...) go through learned embeddings, then 2×256 policy and value MLPs (`src/pokerogue_rl/network.py`). A bridge that dies or hangs ends its episode as truncated, and training goes on once it restarts.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.14 (uv uses the system interpreter)
- Node ≥ 24.9 with corepack (pnpm 10.34.5 is fetched automatically from `pokerogue/package.json`)
- Optional: an NVIDIA GPU. The default torch wheel is built for CUDA 13.

## Setup

```bash
git clone --recurse-submodules <this repo>   # or: git submodule update --init --recursive
cd pokerogueRL
scripts/setup.sh
```

`setup.sh` initializes the `pokerogue` submodule (and its `assets`/`locales` submodules), runs `pnpm install` inside it, and runs `uv sync`. It is safe to re-run.

## Running

In one terminal, start N bridge processes on ports `7700 .. 7700+N-1` (each is the game in a vitest process; they listen after a few seconds):

```bash
scripts/start_server.sh 8
```

`start_server.sh` starts a bridge again whenever it exits. A bridge's heap grows by ~0.3 MB per run, so `train.py` restarts all bridges together every `--bridge-runs` runs per env (default 1,000): the restarts overlap in one ~9 s stall, and each env's episode in progress ends as truncated (`bridge_restart`). A bridge also exits after `BRIDGE_MAX_RUNS` runs (default 2,000; `0` never), as a backstop for clients other than `train.py`. Ctrl-C stops all bridges. Don't edit `bridge/` while a long run trains: a restarting bridge compiles it from disk.

In another terminal, train with the same N:

```bash
scripts/train.sh 8 --timesteps 1000000
```

Set `BASE_PORT` (in both terminals) to use a different port range. `scripts/train.sh N --help` lists all training flags:

| Flag | Default | What |
|---|---|---|
| `--timesteps` | 100,000 | Agent steps to train (added to the model's count with `--resume`) |
| `--seed` | 0 | Seeds the model and the runs: env i plays `train-(seed+i)`, `train-(seed+i+N)`, ... |
| `--n-steps` | 1024 | Steps per env per PPO update |
| `--batch-size` | 512 | PPO minibatch size |
| `--lr` | 1e-5 | Learning rate (see `notes/2026-12-02-ppo-sweep.md` and `notes/2026-12-03-lr-followup.md`) |
| `--gamma` | 0.999 | Discount: runs are long and the reward is +1 per wave |
| `--ent-coef` | 0.01 | Entropy bonus |
| `--target-kl` | none | Stop an update's epochs early once the approximate KL passes 1.5× this |
| `--checkpoint-every` | 100,000 | Agent steps between checkpoints |
| `--resume` | | A `model.zip` or checkpoint to continue from |
| `--step-timeout` | 60 | Seconds a bridge may take to answer before it counts as lost (above the driver's 15 s `phaseTimeout`) |
| `--bridge-runs` | 1,000 | Restart all bridges together after this many runs per env (`0`: never) |

Each run writes to `runs/<timestamp>/`:

| File | What |
|---|---|
| `args.json` | The flags and the hyperparameters used |
| `model.zip` | The final model |
| `checkpoints/model_<steps>_steps.zip` | Checkpoints |
| `episodes.csv` | One row per finished episode: timestep, env, seed, waves_cleared, outcome, reason |
| `tb_1/` | TensorBoard logs (`uv run tensorboard --logdir runs`): PPO stats, `rollout/ep_rew_mean` (= waves cleared), `waves/mean_100`, `waves/best` |

An episode whose bridge is lost mid-run ends as truncated (the last observation, reward 0) with reason `bridge_lost` (the connection closed: the bridge died), `bridge_timeout` (no answer within `--step-timeout`) or `bridge_restart` (`--bridge-runs`), and `waves_cleared` from the last wave it saw. It is a row of `episodes.csv` like any other, and the env logs a warning for a lost bridge. The next reset reconnects, waiting up to 120 s for the bridge to come back. A bridge whose client leaves during a request exits, so a hung one restarts too.

`--resume` starts a new run dir and keeps the model's timestep count, so TensorBoard shows both runs on one axis. Hyperparameters not given on the command line come from the model. Pass a new `--seed` to play runs the first one hasn't.

The observation's ID slots and vocabulary sizes are in `src/pokerogue_rl/obs_spec.json`, which `bridge/test/encoding.test.ts` writes from `bridge/encoding.ts`. That test fails when the file is stale; `scripts/test_bridge.sh encoding -u` rewrites it.

## Evaluation

Score a model or checkpoint on held-out runs, with the bridges running (same N):

```bash
uv run pokerogue-eval runs/<run>/model.zip --num-envs 8
```

Its deterministic policy plays `eval-0 .. eval-999` once each (`--episodes` for more; training never plays
`eval-*` seeds), and the result is compared per seed with the greedy bot's wave on the same seeds
(`notes/2026-10-19-greedy-baseline/waves.csv`): the mean wave with its 95% CI, and the paired difference.
`wave` is the wave a run ended on, the baseline's unit (`waves_cleared`, which training logs, is one less on
a defeat). One row per seed goes to `<model>_eval-<episodes>.csv` next to the model. 1,000 seeds take about
a minute on 16 bridges. The official comparison is `--episodes 10000` (greedy: 25.05).
`--stochastic` samples the model's actions instead of taking the argmax (seeded per run, so a rerun reproduces it)
and writes `<model>_eval-<episodes>-stochastic.csv`. `--temperature T` (with `--stochastic`) samples from the
logits divided by T, closer to the argmax for T < 1, and writes `<model>_eval-<episodes>-stochastic-t<T>.csv`.

To see how a run improved, score all its checkpoints in one call:

```bash
uv run pokerogue-eval runs/<run>/checkpoints/*.zip runs/<run>/model.zip --num-envs 16
```

The models are scored in order of training steps, each with its own CSV and summary. A table follows,
with one line per model (mean wave, wins, agent − greedy) and the first model that won a run.

## Batch runs

Play many runs of the real game (random starter teams, the scripted default policy, mystery encounters
on) to check that none hangs, here 160 runs in 4 processes:

```bash
scripts/run_games.sh 160 4
```

Each run writes one JSON line (seed, team, outcome, waves, turns, timings, the stall report if the driver
truncated it) to `runs/games-<timestamp>/runs.jsonl`, and a summary goes to `summary.json`. See
`notes/2026-10-17-stall-detection.md`.

Add `--level 100` to start the starters at level 100: runs then last ~90 waves instead of ~9.

Add `--policy random` to play uniformly random legal actions instead, seeded from the run's seed. It
switches, throws balls, runs, buys and rerolls, which the default policy never does, so it reaches game
states (and game bugs) the default policy can't. A truncated run's record also has every action taken, and
`scripts/replay_runs.sh runs/games-<timestamp>/runs.jsonl` replays those runs from their seeds and actions.

## Throughput

One bridge process plays the real game at about 170 env steps (decisions) per second, boot included:
~7,500 games per hour of today's short runs. Speed per process holds up to 16 processes on a 16-core
machine, so 8 processes give ~1,340 env steps/s, ~4.8 M per hour, before policy and TCP costs. See
`notes/2026-10-17-throughput.md`.

Through the env, 16 bridges take ~1,320 agent steps/s on random actions, and training on them runs at
~1,080 steps/s, the same after 500 runs per bridge as at the start. (A bridge used to slow down with
every wave it played: 4× slower after ~5,000. `notes/2026-11-30-bridge-recovery.md` has why.)

## Layout

| Path | What |
|---|---|
| `pokerogue/` | Upstream game (git submodule, pinned commit). Don't edit it; see `CLAUDE.md`. |
| `bridge/` | TypeScript bridge: runs a headless game and serves it over TCP |
| `bridge/test/` | Vitest tests on pokerogue's harness (`scripts/test_bridge.sh`) |
| `bridge/batch/` | Batch runner: many real-game runs per process (`scripts/run_games.sh`) |
| `bridge/serve/` | The server's vitest entry point (`scripts/start_server.sh`) |
| `src/pokerogue_rl/env.py` | Gymnasium env (client for one bridge) |
| `src/pokerogue_rl/train.py` | Training entry point (`pokerogue-train`) |
| `src/pokerogue_rl/evaluate.py` | Evaluation on held-out seeds against the greedy baseline (`pokerogue-eval`) |
| `src/pokerogue_rl/network.py` | Features extractor: embeds the ID slots listed in `obs_spec.json` |
| `src/pokerogue_rl/games.py` | Launches batch runs in parallel and summarizes them |
| `scripts/` | `setup.sh`, `start_server.sh`, `train.sh`, `test_bridge.sh`, `run_games.sh`, `replay_runs.sh` |
| `notes/` | Findings and investigation write-ups |
| `runs/` | Training and batch outputs (gitignored) |

## Updating PokéRogue

```bash
git -C pokerogue fetch origin main && git -C pokerogue checkout <commit>
git add pokerogue && git commit -m "Bump pokerogue"
scripts/setup.sh
```
