"""Summarizes bench.py's outputs: latency mean, p50 and p99, and the steps/s that lockstep stepping predicts.
SubprocVecEnv waits for every env, so a step costs the slowest of N latencies. E[slowest of N] draws one latency
from each bridge's own steps, many times over.

    uv run python notes/2026-12-07-training-speed/latency.py runs/speed/*.npz
"""

import sys

import numpy as np


def main() -> None:
    rng = np.random.default_rng(0)
    print(f"{'file':<24} {'wave':>5} {'mean':>7} {'p50':>5} {'p99':>5} {'E[max]':>7} {'steps/s':>7}")
    for path in sys.argv[1:]:
        d = np.load(path)
        lat, env = d["latency"] * 1e3, d["env"]
        per_env = [lat[env == i] for i in np.unique(env)]
        draws = np.stack([rng.choice(x, 100_000) for x in per_env])
        slowest = draws.max(axis=0).mean()
        print(
            f"{path.rsplit('/', 1)[-1]:<24} {d['wave'].mean():5.1f} {lat.mean():6.2f}  {np.percentile(lat, 50):5.1f}"
            f" {np.percentile(lat, 99):5.1f} {slowest:6.1f}  {1000 * len(per_env) / slowest:7.0f}"
        )


if __name__ == "__main__":
    main()
