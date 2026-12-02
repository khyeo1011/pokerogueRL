"""Evaluates a model: its deterministic policy plays eval-0 .. eval-(K-1) once each on N bridges, and is
compared per seed with the greedy baseline (notes/2026-10-19-greedy-baseline/waves.csv).

Only battle decisions go to the model: bridge/session.ts plays the rest with greedyPolicy, so the
comparison isolates battle play. `wave` is the wave a run ended on, the baseline's unit; `waves_cleared`,
what training logs, is one less on a defeat. Writes one row per seed to a CSV next to the model and prints
a summary. Bridges must be running (scripts/start_server.sh N). Training never plays eval-* seeds.

    uv run pokerogue-eval runs/<run>/model.zip --num-envs 16
"""

import argparse
import csv
import math
import time
from collections import Counter
from pathlib import Path

import numpy as np
from sb3_contrib import MaskablePPO
from sb3_contrib.common.maskable.utils import get_action_masks
from stable_baselines3.common.vec_env import SubprocVecEnv, VecEnv

from pokerogue_rl.train import make_env

BASELINE = Path(__file__).resolve().parents[2] / "notes/2026-10-19-greedy-baseline/waves.csv"
FIELDS = ("seed", "wave", "waves_cleared", "outcome", "reason")


def play(model: MaskablePPO, env: VecEnv, episodes: int) -> list[dict]:
    """Plays eval-0 .. eval-(episodes-1) once each and returns their results in seed order.

    Env i of N must play eval-i, eval-(i+N), ... (prefix "eval", stride N), so the envs together cover
    each seed once. An env that has played its share goes on stepping with the others; its runs past
    the last seed are dropped.
    """
    env.seed(0)
    obs = env.reset()
    results = {}
    while len(results) < episodes:
        actions, _ = model.predict(obs, action_masks=get_action_masks(env), deterministic=True)
        obs, _, dones, infos = env.step(actions)
        for done, info in zip(dones, infos):
            run = int(info["seed"].removeprefix("eval-"))
            if done and run < episodes:
                results[run] = {k: info.get(k) for k in FIELDS}
    return [results[i] for i in range(episodes)]


def mean_ci(x: np.ndarray) -> tuple[float, float]:
    """The mean and the half-width of its 95% confidence interval."""
    return x.mean(), 1.96 * x.std(ddof=1) / math.sqrt(len(x))


def summary(rows: list[dict], baseline: dict[str, int]) -> list[str]:
    waves = np.array([r["wave"] for r in rows])
    cleared = np.array([r["waves_cleared"] for r in rows])
    best = rows[int(waves.argmax())]
    outcomes = Counter(r["outcome"] if r["reason"] is None else f"{r['outcome']} ({r['reason']})" for r in rows)
    m, ci = mean_ci(waves)
    lines = [
        f"{rows[0]['seed']} .. {rows[-1]['seed']}: {dict(outcomes)}",
        (f"agent:  mean wave {m:.2f} ± {ci:.2f} (95% CI), median {np.median(waves):g}, "
         f"best {best['wave']} ({best['seed']}); mean waves cleared {cleared.mean():.2f}"),
    ]
    paired = np.array([(r["wave"], baseline[r["seed"]]) for r in rows if r["seed"] in baseline])
    if len(paired):
        agent, greedy = paired.T
        d = agent - greedy
        dm, dci = mean_ci(d)
        lines += [
            f"greedy: mean wave {greedy.mean():.2f} on the same {len(paired)} seeds",
            (f"agent - greedy: {dm:+.2f} ± {dci:.2f} waves (paired 95% CI); agent ahead on {(d > 0).sum()} "
             f"seeds, level on {(d == 0).sum()}, behind on {(d < 0).sum()}"),
        ]
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path, help="model.zip or checkpoint")
    parser.add_argument("--num-envs", type=int, default=4)
    parser.add_argument("--base-port", type=int, default=7700)
    parser.add_argument("--episodes", type=int, default=1000, help="play eval-0 .. eval-(episodes-1)")
    parser.add_argument("--step-timeout", type=float, default=60.0,
                        help="seconds without an answer before a bridge counts as lost (above its 15 s phaseTimeout)")
    parser.add_argument("--baseline", type=Path, default=BASELINE, help="the greedy bot's wave per seed")
    parser.add_argument("--out", type=Path, help="per-seed CSV (default: <model>_eval-<episodes>.csv beside it)")
    args = parser.parse_args()

    model = MaskablePPO.load(args.model)
    n = args.num_envs
    env = SubprocVecEnv([make_env(args.base_port + i, n, args.step_timeout, "eval") for i in range(n)])
    start = time.monotonic()
    rows = play(model, env, args.episodes)
    seconds = time.monotonic() - start
    env.close()

    out = args.out or args.model.with_name(f"{args.model.stem}_eval-{args.episodes}.csv")
    with out.open("w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with args.baseline.open() as f:
        baseline = {r["seed"]: int(r["wave"]) for r in csv.DictReader(f)}
    print(f"{len(rows)} runs in {seconds:.0f} s, written to {out}")
    print("\n".join(summary(rows, baseline)))


if __name__ == "__main__":
    main()
