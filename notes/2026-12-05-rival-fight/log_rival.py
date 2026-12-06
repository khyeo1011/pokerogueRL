"""Play a model on eval-0..N-1 as pokerogue-eval does (argmax, or --sample [--temperature T] with the same
per-run generators), and keep the raw observations of each run's first decision and of every decision on
wave 8 (the rival), with the action taken and the policy's probabilities.

    uv run --project REPO python log_rival.py MODEL.zip OUT.npz [--sample] [--temperature T] [--num-envs 16]

OUT.npz: start_obs (runs x OBS), wave (runs), outcome (runs), and per wave-8 decision: run, obs, action, probs.
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO
from sb3_contrib.common.maskable.utils import get_action_masks
from stable_baselines3.common.vec_env import SubprocVecEnv

from pokerogue_rl.train import make_env

RIVAL = 8


def seed_of(run: int) -> int:
    """The sampling seed of run n, as pokerogue-eval --stochastic."""
    return int(np.random.SeedSequence([0, run]).generate_state(1)[0])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--num-envs", type=int, default=16)
    p.add_argument("--episodes", type=int, default=1000)
    p.add_argument("--sample", action="store_true")
    p.add_argument("--temperature", type=float, default=1.0)
    args = p.parse_args()

    model = MaskablePPO.load(args.model)
    n = args.num_envs
    env = SubprocVecEnv([make_env(7700 + i, n, 60.0, "eval") for i in range(n)])
    env.seed(0)
    obs = env.reset()
    wave = [1] * n
    run = list(range(n))
    gens = [torch.Generator().manual_seed(seed_of(i)) for i in range(n)] if args.sample else None
    start_obs: dict[int, np.ndarray] = {i: obs[i].copy() for i in range(n)}
    results: dict[int, tuple[int, str]] = {}
    d_run, d_obs, d_act, d_probs = [], [], [], []
    while len(results) < args.episodes:
        masks = get_action_masks(env)
        with torch.no_grad():
            dist = model.policy.get_distribution(model.policy.obs_to_tensor(obs)[0], masks)
        logits = dist.distribution.logits.cpu()
        if gens is None:
            actions = logits.argmax(-1).numpy()
            probs = torch.softmax(logits, -1)
        else:
            probs = torch.softmax(logits / args.temperature, -1)
            actions = np.array([torch.multinomial(q, 1, generator=g).item() for q, g in zip(probs, gens)])
        for i in range(n):
            if wave[i] == RIVAL and run[i] < args.episodes:
                d_run.append(run[i])
                d_obs.append(obs[i].astype(np.float32))
                d_act.append(int(actions[i]))
                d_probs.append(probs[i].numpy().astype(np.float16))
        obs, _, dones, infos = env.step(actions)
        for i, (done, info) in enumerate(zip(dones, infos)):
            assert info["seed"] == f"eval-{run[i]}", (info["seed"], run[i])
            if done:
                if run[i] < args.episodes:
                    results[run[i]] = (info["wave"], info.get("outcome", ""))
                run[i] += n
                if gens is not None:
                    gens[i].manual_seed(seed_of(run[i]))
                wave[i] = 1
                start_obs[run[i]] = obs[i].copy()  # SubprocVecEnv auto-resets: obs is the next run's first
            else:
                wave[i] = info["wave"]
    env.close()

    runs = range(args.episodes)
    np.savez_compressed(
        args.out,
        start_obs=np.stack([start_obs[r] for r in runs]).astype(np.float32),
        wave=np.array([results[r][0] for r in runs]),
        outcome=np.array([results[r][1] for r in runs]),
        run=np.array(d_run),
        obs=np.stack(d_obs),
        action=np.array(d_act),
        probs=np.stack(d_probs),
    )
    w = np.array([results[r][0] for r in runs])
    print(f"{args.out.name}: mean wave {w.mean():.2f}, lost at 8 {np.mean(w == 8):.1%}, "
          f"{len(d_run)} wave-8 decisions")


if __name__ == "__main__":
    main()
