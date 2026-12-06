"""Ceiling probe: play a model (argmax) on eval-0..N-1, but when it picks a move, replace it with the legal move
of the highest rough damage: power x type effectiveness x STAB x our Atk or SpA (fair information). Switches,
balls and runs stay the model's. --waves limits the override to some waves.

    uv run --project REPO python override.py MODEL.zip OUT.csv [--waves 8] [--num-envs 16]
"""
import argparse
import csv
from pathlib import Path

import decode as d
import numpy as np
from sb3_contrib import MaskablePPO
from sb3_contrib.common.maskable.utils import get_action_masks
from stable_baselines3.common.vec_env import SubprocVecEnv

from pokerogue_rl.evaluate import FIELDS
from pokerogue_rl.train import make_env


def rough(m: int, me: dict, o: np.ndarray, b: int) -> float:
    t, cat, power = d.MOVE_DATA[m]
    if cat == "STATUS":
        return 0.0
    power = power if power > 0 else 60
    stat = o[b + 21] if cat == "PHYSICAL" else o[b + 23]
    foes = [e for e in (d.enemy(o, 0), d.enemy(o, 1)) if e]
    eff = max((d.effectiveness(t, e["types"]) for e in foes), default=1.0)
    return power * eff * (1.5 if t in me["types"] else 1.0) * stat


def best_move(o: np.ndarray, legal: np.ndarray) -> int | None:
    field = int(np.argmax(o[14:16]))  # command stage: which field slot is choosing
    for p in range(6):
        b = d.PARTY0 + d.OWN_W * p
        me = d.own(o, p)
        if me and me["field"] == field:
            scores = [rough(m, me, o, b) if legal[s] else -1 for s, m in enumerate(me["moves"])]
            return int(np.argmax(scores)) if scores and max(scores) > 0 else None
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--waves", type=int, nargs="*")
    ap.add_argument("--num-envs", type=int, default=16)
    ap.add_argument("--episodes", type=int, default=1000)
    args = ap.parse_args()
    model = MaskablePPO.load(args.model)
    n = args.num_envs
    env = SubprocVecEnv([make_env(7700 + i, n, 60.0, "eval") for i in range(n)])
    env.seed(0)
    obs = env.reset()
    wave, run = [1] * n, list(range(n))
    results, changed, moves = {}, 0, 0
    while len(results) < args.episodes:
        masks = get_action_masks(env)
        actions, _ = model.predict(obs, action_masks=masks, deterministic=True)
        for i in range(n):
            if obs[i][0] == 1 and actions[i] < 4 and (args.waves is None or wave[i] in args.waves):
                moves += 1
                b = best_move(obs[i], masks[i][:4])
                if b is not None and b != actions[i]:
                    actions[i] = b
                    changed += 1
        obs, _, dones, infos = env.step(actions)
        for i, (done, info) in enumerate(zip(dones, infos)):
            if done:
                if run[i] < args.episodes:
                    results[run[i]] = {k: info.get(k) for k in FIELDS}
                run[i] += n
                wave[i] = 1
            else:
                wave[i] = info["wave"]
    env.close()
    with args.out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        w.writeheader()
        for r in range(args.episodes):
            w.writerow(results[r])
    waves = np.array([results[r]["wave"] for r in range(args.episodes)])
    print(f"{args.out.name}: mean wave {waves.mean():.2f}, lost at 8 {np.mean(waves == 8):.1%}, "
          f"move picks changed {changed}/{moves} ({changed / max(moves, 1):.0%})")


if __name__ == "__main__":
    main()
