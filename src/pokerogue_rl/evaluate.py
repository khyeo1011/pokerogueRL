"""Evaluates a model: its deterministic policy plays eval-0 .. eval-(K-1) once each on N bridges, and is
compared per seed with the greedy baseline (notes/2026-10-19-greedy-baseline/waves.csv).

Only battle decisions go to the model: bridge/session.ts plays the rest with greedyPolicy, so the
comparison isolates battle play. `wave` is the wave a run ended on, the baseline's unit; `waves_cleared`,
what training logs, is one less on a defeat. Writes one row per seed to a CSV next to the model and prints
a summary. Bridges must be running (scripts/start_server.sh N). Training never plays eval-* seeds.

Given several models (a run's checkpoints), it scores each in order of training steps on the same envs,
then prints one line per model and the first that won a run (issue #28).

With --stochastic the model samples its actions instead of taking the argmax, from a generator per run seeded
by the run's seed, so a rerun reproduces it; the CSV is <model>_eval-<episodes>-stochastic.csv. With
--temperature T it samples from the policy's logits divided by T (T < 1: closer to the argmax), and the CSV is
<model>_eval-<episodes>-stochastic-t<T>.csv.

    uv run pokerogue-eval runs/<run>/model.zip --num-envs 16
    uv run pokerogue-eval runs/<run>/checkpoints/*.zip runs/<run>/model.zip --num-envs 16
"""

import argparse
import csv
import math
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO
from sb3_contrib.common.maskable.utils import get_action_masks
from stable_baselines3.common.vec_env import SubprocVecEnv, VecEnv

from pokerogue_rl.train import make_env

BASELINE = Path(__file__).resolve().parents[2] / "notes/2026-10-19-greedy-baseline/waves.csv"
FIELDS = ("seed", "wave", "waves_cleared", "outcome", "reason")


def play(model: MaskablePPO, env: VecEnv, episodes: int, sample_seed: int | None = None,
         temperature: float = 1.0) -> list[dict]:
    """Plays eval-0 .. eval-(episodes-1) once each and returns their results in seed order.

    The model takes its argmax action, or with `sample_seed` samples its actions. Then each run samples from
    its own generator, seeded by (sample_seed, run), so its actions don't depend on how the env's earlier
    runs went: a run that plays out differently doesn't change the ones after it. Sampling draws from
    softmax(logits / temperature); masked actions keep a logit of -1e8, so they stay out at any temperature.

    Env i of N must play eval-i, eval-(i+N), ... (prefix "eval", stride N), so the envs together cover
    each seed once. An env that has played its share goes on stepping with the others; its runs past
    the last seed are dropped.
    """
    n = env.num_envs
    seed_of = lambda run: int(np.random.SeedSequence([sample_seed, run]).generate_state(1)[0])
    gens = None if sample_seed is None else [torch.Generator().manual_seed(seed_of(i)) for i in range(n)]
    env.seed(0)
    obs = env.reset()
    results = {}
    while len(results) < episodes:
        masks = get_action_masks(env)
        if gens is None:
            actions, _ = model.predict(obs, action_masks=masks, deterministic=True)
        else:
            with torch.no_grad():
                dist = model.policy.get_distribution(model.policy.obs_to_tensor(obs)[0], masks)
            probs = torch.softmax(dist.distribution.logits / temperature, dim=-1).cpu()
            actions = np.array([torch.multinomial(p, 1, generator=g).item() for p, g in zip(probs, gens)])
        obs, _, dones, infos = env.step(actions)
        for i, (done, info) in enumerate(zip(dones, infos)):
            run = int(info["seed"].removeprefix("eval-"))
            if done and run < episodes:
                results[run] = {k: info.get(k) for k in FIELDS}
            if done and gens is not None:
                gens[i].manual_seed(seed_of(run + n))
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


def progress(scored: list[tuple[str, int, list[dict]]], baseline: dict[str, int]) -> list[str]:
    """One line per (name, training steps, rows), in the given order, and the first model that won a run."""
    lines = [f"{'steps':>10}  {'mean wave':>13}  {'wins':>5}  {'agent - greedy':>15}  model"]
    first_win = None
    for name, steps, rows in scored:
        waves = np.array([r["wave"] for r in rows])
        wins = sum(r["outcome"] == "victory" for r in rows)
        m, ci = mean_ci(waves)
        d = np.array([r["wave"] - baseline[r["seed"]] for r in rows if r["seed"] in baseline])
        vs = "{:+.2f} ± {:.2f}".format(*mean_ci(d)) if len(d) > 1 else ""
        lines.append(f"{steps:>10}  {m:>6.2f} ± {ci:>4.2f}  {wins:>5}  {vs:>15}  {name}")
        if wins and first_win is None:
            first_win = f"first model with a win: {name} ({steps} steps), {wins} of {len(rows)} runs won"
    lines.append(first_win or "no model won a run")
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("models", type=Path, nargs="+", help="model.zip or checkpoints, scored in order of steps")
    parser.add_argument("--num-envs", type=int, default=4)
    parser.add_argument("--base-port", type=int, default=7700)
    parser.add_argument("--episodes", type=int, default=1000, help="play eval-0 .. eval-(episodes-1)")
    parser.add_argument("--step-timeout", type=float, default=60.0,
                        help="seconds without an answer before a bridge counts as lost (above its 15 s phaseTimeout)")
    parser.add_argument("--stochastic", action="store_true",
                        help="sample the model's actions (seeded) instead of taking the argmax")
    parser.add_argument("--temperature", type=float, default=1.0,
                        help="with --stochastic, sample from softmax(logits / T)")
    parser.add_argument("--baseline", type=Path, default=BASELINE, help="the greedy bot's wave per seed")
    parser.add_argument("--out", type=Path,
                        help="per-seed CSV, with one model only (default: <model>_eval-<episodes>.csv beside it)")
    args = parser.parse_args()
    if args.out and len(args.models) > 1:
        parser.error("--out takes one model")
    if args.temperature <= 0 or (args.temperature != 1 and not args.stochastic):
        parser.error("--temperature takes a positive T, with --stochastic")

    with args.baseline.open() as f:
        baseline = {r["seed"]: int(r["wave"]) for r in csv.DictReader(f)}
    models = sorted(((path, MaskablePPO.load(path)) for path in args.models), key=lambda pm: pm[1].num_timesteps)
    n = args.num_envs
    env = SubprocVecEnv([make_env(args.base_port + i, n, args.step_timeout, "eval") for i in range(n)])
    scored = []
    for path, model in models:
        start = time.monotonic()
        rows = play(model, env, args.episodes, 0 if args.stochastic else None, args.temperature)
        seconds = time.monotonic() - start
        suffix = "-stochastic" if args.stochastic else ""
        if args.temperature != 1:
            suffix += f"-t{args.temperature:g}"
        out = args.out or path.with_name(f"{path.stem}_eval-{args.episodes}{suffix}.csv")
        with out.open("w", newline="") as f:
            writer = csv.DictWriter(f, FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"{path} ({model.num_timesteps} steps): {len(rows)} runs in {seconds:.0f} s, written to {out}")
        print("\n".join(summary(rows, baseline)), flush=True)
        scored.append((str(path), model.num_timesteps, rows))
    env.close()
    if len(scored) > 1:
        print()
        print("\n".join(progress(scored, baseline)))


if __name__ == "__main__":
    main()
