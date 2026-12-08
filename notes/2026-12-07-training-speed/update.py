"""Times PPO's update alone: a model's train() (10 epochs over a 16 x 1024 rollout, batch 512) on a buffer of
zero observations with every action legal. The other half of a training iteration is the bridges (bench.py).

    uv run python notes/2026-12-07-training-speed/update.py MODEL.zip [--repeats 3]
"""

import argparse
import time

import numpy as np
import torch
from sb3_contrib import MaskablePPO
from stable_baselines3.common.utils import configure_logger

from pokerogue_rl.env import N_ACTIONS, OBS_DIM

p = argparse.ArgumentParser()
p.add_argument("model")
p.add_argument("--repeats", type=int, default=3)
args = p.parse_args()

model = MaskablePPO.load(args.model)
assert (model.n_envs, model.n_steps) == (16, 1024), (model.n_envs, model.n_steps)
model.set_logger(configure_logger(0, None, "", False))
buf = model.rollout_buffer
buf.reset()
for _ in range(buf.buffer_size):
    buf.add(np.zeros((16, OBS_DIM), np.float32), np.zeros(16), np.zeros(16), np.zeros(16, bool), torch.zeros(16),
            torch.zeros(16), action_masks=np.ones((16, N_ACTIONS), bool))
buf.compute_returns_and_advantage(torch.zeros(16), np.zeros(16, bool))
for _ in range(args.repeats):
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    t = time.monotonic()
    model.train()
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    print(f"{args.model}: OBS_DIM {OBS_DIM}, update {time.monotonic() - t:.2f} s per 16,384 steps")
