"""Times the bridges: a fixed model plays argmax on N bridges, one worker process per bridge, and every step's
bridge latency (request to answer) is logged with the wave it was taken on. No PPO update runs, so this is
the env side of training's steps/s alone.

    uv run python notes/2026-12-07-training-speed/bench.py MODEL OUT.npz [--seconds 300] [--num-envs 16]

Run it with the package (and bridges) of the model's OBS_DIM: from runs/wt-old for a 2382 model. Plays
train-9000000.. (not a seed any run trained on). OUT holds per-step `wave`, `latency` (s) and `env`.
"""

import argparse
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO

from pokerogue_rl.env import PokeRogueEnv


def worker(job: tuple[Path, int, int, float]) -> tuple[np.ndarray, np.ndarray]:
    path, port, i, seconds = job
    torch.set_num_threads(1)
    model = MaskablePPO.load(path, device="cpu")
    env = PokeRogueEnv(port=port, stride=1000, prefix="train")
    obs, _ = env.reset(seed=9_000_000 + i)
    waves, lat = [], []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        action, _ = model.predict(obs, action_masks=env.action_masks(), deterministic=True)
        wave = env._wave
        t = time.monotonic()
        obs, _, term, trunc, _ = env.step(action)
        lat.append(time.monotonic() - t)
        waves.append(wave)
        if term or trunc:
            obs, _ = env.reset()
    env.close()
    return np.array(waves), np.array(lat)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--seconds", type=float, default=300)
    p.add_argument("--num-envs", type=int, default=16)
    p.add_argument("--base-port", type=int, default=7700)
    a = p.parse_args()
    jobs = [(a.model, a.base_port + i, i, a.seconds) for i in range(a.num_envs)]
    with Pool(a.num_envs) as pool:
        res = pool.map(worker, jobs)
    wave = np.concatenate([w for w, _ in res])
    lat = np.concatenate([l for _, l in res])
    env = np.concatenate([np.full(len(w), i) for i, (w, _) in enumerate(res)])
    np.savez(a.out, wave=wave, latency=lat, env=env)
    print(f"{a.model}: {len(lat)} steps, mean latency {lat.mean() * 1e3:.1f} ms, mean wave {wave.mean():.1f}")
    for lo, hi in [(1, 5), (6, 10), (11, 15), (16, 20), (21, 25), (26, 30), (31, 200)]:
        m = (wave >= lo) & (wave <= hi)
        if m.sum():
            print(f"  waves {lo:>2}-{hi:<3} {m.sum():>7} steps  {lat[m].mean() * 1e3:6.1f} ms")


if __name__ == "__main__":
    main()
