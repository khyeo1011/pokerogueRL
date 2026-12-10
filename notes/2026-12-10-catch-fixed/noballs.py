"""A model's argmax on eval-0..999, as pokerogue-eval plays it, but with the ball actions masked out: the model never
throws. Writes pokerogue-eval's CSV and summary. Needs 16 bridges.

    uv run python noballs.py MODEL.zip OUT.csv [--num-envs 16]
"""
import argparse
import csv
from pathlib import Path

import numpy as np
from sb3_contrib import MaskablePPO
from stable_baselines3.common.vec_env import SubprocVecEnv, VecEnvWrapper

from pokerogue_rl.evaluate import BASELINE, FIELDS, play, summary
from pokerogue_rl.train import make_env

BALLS = list(range(18, 23))  # bridge/encoding.ts ACTION_BLOCKS: 8 move, 4 target, 6 switch, then 5 balls


class NoBalls(VecEnvWrapper):
    """Clears the ball actions from every mask (get_action_masks reads env_method("action_masks"))."""

    def env_method(self, method_name, *args, indices=None, **kwargs):
        out = self.venv.env_method(method_name, *args, indices=indices, **kwargs)
        if method_name != "action_masks":
            return out
        masks = []
        for m in out:
            m = np.array(m, bool)
            kept = m.copy()
            kept[BALLS] = False
            masks.append(kept if kept.any() else m)
        return masks

    def reset(self):
        return self.venv.reset()

    def step_wait(self):
        return self.venv.step_wait()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--num-envs", type=int, default=16)
    args = p.parse_args()
    with BASELINE.open() as f:
        baseline = {r["seed"]: int(r["wave"]) for r in csv.DictReader(f)}
    n = args.num_envs
    env = NoBalls(SubprocVecEnv([make_env(7700 + i, n, 60.0, "eval") for i in range(n)]))
    rows = play(MaskablePPO.load(args.model), env, 1000)
    env.close()
    with args.out.open("w", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    print(args.model)
    print("\n".join(summary(rows, baseline)), flush=True)


if __name__ == "__main__":
    main()
