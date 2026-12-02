"""Env throughput: random masked actions on N bridges through SubprocVecEnv, as train.py steps them.

Prints steps/s and the slowest step per window of runs per bridge, then the total and the outcomes.
Bridges must be running (scripts/start_server.sh N).

    uv run python -m pokerogue_rl.probe --num-envs 8 --runs 100
"""

import argparse
import time
from collections import Counter

import numpy as np
from stable_baselines3.common.vec_env import SubprocVecEnv

from pokerogue_rl.train import make_env


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--num-envs", type=int, default=4)
    parser.add_argument("--base-port", type=int, default=7700)
    parser.add_argument("--runs", type=int, default=100, help="runs per bridge")
    parser.add_argument("--window", type=int, default=50, help="runs per bridge between reports")
    parser.add_argument("--seed", type=int, default=0, help="env i plays train-(seed+i), train-(seed+i+N), ...")
    args = parser.parse_args()

    n = args.num_envs
    env = SubprocVecEnv([make_env(args.base_port + i, n, 60.0) for i in range(n)])
    env.seed(args.seed)
    env.reset()
    rng = np.random.default_rng(args.seed)
    episodes = steps = w_steps = 0
    w_max = 0.0
    outcomes = Counter()
    mark = n * args.window
    t_start = w_start = time.monotonic()
    while episodes < n * args.runs:
        masks = env.env_method("action_masks")
        actions = [rng.choice(np.flatnonzero(m)) for m in masks]
        t = time.monotonic()
        _, _, dones, infos = env.step(np.array(actions))
        w_max = max(w_max, time.monotonic() - t)
        steps += n
        w_steps += n
        for done, info in zip(dones, infos):
            if done:
                episodes += 1
                outcomes[(info["outcome"], info.get("reason"))] += 1
        if episodes >= mark:
            now = time.monotonic()
            print(f"{episodes / n:5.0f} runs/bridge  {w_steps / (now - w_start):6.0f} steps/s  "
                  f"slowest step {w_max:5.2f} s", flush=True)
            w_start, w_steps, w_max = now, 0, 0.0
            mark += n * args.window
    total = time.monotonic() - t_start
    print(f"total: {steps} steps in {total:.0f} s = {steps / total:.0f} steps/s, {episodes} runs, {dict(outcomes)}")
    env.close()


if __name__ == "__main__":
    main()
