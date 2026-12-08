"""Where a model throws balls: it plays argmax on eval-0..N-1 (as pokerogue-eval), and every ball-legal decision
is kept with the action taken, P(ball), the wave, and the wave and party size at the next decision (to tell
a catch: the battle ends, or the party grows). One worker per bridge, one model per worker.

    uv run python balls.py MODEL.zip OUT.npz [--episodes 1000] [--num-envs 16]

OUT: obs (the state, in the 2382 layout decode.py reads: 2606 observations are stripped), action, p_ball,
wave, next_wave (0: the run ended), next_party, run, and per run its final wave.
"""

import argparse
import importlib.util
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO

from pokerogue_rl.env import OBS_DIM, PokeRogueEnv

NOTES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(NOTES / "2026-12-05-rival-fight"))
import decode as d

_spec = importlib.util.spec_from_file_location("convert_own", NOTES / "2026-12-06-move-data/convert.py")
conv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conv)

BALLS = range(18, 23)


def old_layout(o: np.ndarray) -> np.ndarray:
    return conv.strip(o[None])[0] if OBS_DIM == conv.NEW_DIM else o


def work(port: int, runs: list[int], path: str) -> dict:
    torch.set_num_threads(1)
    model = MaskablePPO.load(path, device="cpu")
    env = PokeRogueEnv(port=port, prefix="eval")
    rows = {k: [] for k in ("obs", "action", "p_ball", "wave", "next_wave", "next_party", "run")}
    final = {}
    for run in runs:
        obs, _ = env.reset(seed=run)
        pending = None  # index of the last ball-legal row, waiting for the next decision's wave and party
        done = False
        while not done:
            mask = env.action_masks().copy()
            o = old_layout(obs)
            if pending is not None:
                rows["next_wave"][pending] = env._wave
                rows["next_party"][pending] = len(d.party(o))
                pending = None
            t, _ = model.policy.obs_to_tensor(obs[None])
            with torch.no_grad():
                probs = model.policy.get_distribution(t, action_masks=mask[None]).distribution.probs[0].numpy()
            action = int(probs.argmax())
            if mask[list(BALLS)].any():
                pending = len(rows["action"])
                for k, v in (("obs", o), ("action", action), ("p_ball", probs[list(BALLS)].sum()), ("wave", env._wave),
                             ("next_wave", 0), ("next_party", 0), ("run", run)):
                    rows[k].append(v)
            obs, _, term, trunc, info = env.step(action)
            done = term or trunc
        final[run] = info["wave"]
    env.close()
    return {"rows": rows, "final": final}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("model")
    p.add_argument("out", type=Path)
    p.add_argument("--episodes", type=int, default=1000)
    p.add_argument("--num-envs", type=int, default=16)
    args = p.parse_args()
    n = args.num_envs
    runs = list(range(args.episodes))
    with ProcessPoolExecutor(n) as pool:
        parts = [f.result() for f in [pool.submit(work, 7700 + i, runs[i::n], args.model) for i in range(n)]]
    out = {k: np.concatenate([np.asarray(part["rows"][k]) for part in parts]) for k in parts[0]["rows"]}
    final = {r: w for part in parts for r, w in part["final"].items()}
    out["final_wave"] = np.array([final[r] for r in runs])
    np.savez_compressed(args.out, **out)
    thrown = np.isin(out["action"], list(BALLS))
    print(f"{args.model}: mean wave {out['final_wave'].mean():.2f}, {len(thrown)} ball-legal decisions, "
          f"{thrown.sum()} throws ({thrown.sum() / args.episodes:.2f} per run)")


if __name__ == "__main__":
    main()
