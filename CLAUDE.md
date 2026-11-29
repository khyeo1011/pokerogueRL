# CLAUDE.md

RL agents for PokéRogue. Setup and usage are in README.md.

## Where things go

- `pokerogue/`: upstream game, a git submodule. Treat it as read-only: no edits, no commits. Game-side code we write goes in `bridge/`.
- `bridge/`: TypeScript, one headless game per process, on `pokerogue/`'s vitest harness (jsdom + `test/setup/*` + `#alias` paths in its `tsconfig.json`). `driver.ts` steps the real game and raises decisions (`decisions.ts`), `observation.ts` is the fair-information view a policy gets, and `policy.ts` holds the policies. `session.ts` plays runs for the agent (battle decisions to the network, the rest to `greedyPolicy`), `reward.ts` is the reward, and `server.ts` serves a session as newline-delimited JSON over TCP; it runs inside vitest through `serve/server.serve.ts`.
- `src/pokerogue_rl/`: Python package. `env.py` is the Gymnasium env (bridge client), `train.py` is the training entry point. New modules (observation encoding, policies, eval) go here.
- `bridge/test/`: vitest tests on pokerogue's harness, run by `scripts/test_bridge.sh` (CI: `.github/workflows/bridge.yml`). `bridge/tsconfig.json` and the `bridge/node_modules` symlink make `#alias` and bare imports resolve from outside `pokerogue/`; see `notes/2026-10-16-headless-classic-run.md`.
- `scripts/`: shell entry points only (setup, start bridges, train, test bridge). Keep the logic in Python/TS.
- `notes/`: dated findings from investigations.
- `tests/`: pytest (`uv run pytest`). CI (`.github/workflows/ci.yml`) runs ruff and pytest with CPU torch, without the submodule.
- `runs/`: training outputs, gitignored.

## Conventions

- Python deps: `uv add <pkg>`. Run with `uv run ...`. Never use pip.
- Node deps for the bridge come from `pokerogue/` (`corepack pnpm`, run from inside `pokerogue/`).
- `OBS_DIM` (and the action count) are defined in both `bridge/server.ts` and `src/pokerogue_rl/env.py`. Change both together.
- After changing the observation encoding (`bridge/encoding.ts`), regenerate `src/pokerogue_rl/obs_spec.json` (the ID slots Python embeds) with `scripts/test_bridge.sh encoding -u`.

## Git

- Branch from `main` as `<type>/<short-kebab-name>`:
  - `feature/`: new functionality
  - `fix/`: bug fixes
  - `docs/`: documentation and `notes/` only
  - `chore/`: tooling, CI, tests, dependencies, refactors without behavior changes
- Never commit directly to `main`.
