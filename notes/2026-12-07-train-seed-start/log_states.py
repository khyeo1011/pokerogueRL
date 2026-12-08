"""2026-12-05-rival-fight/log_rival.py on train seeds and every wave: play a model on train-FIRST..FIRST+N-1
(argmax, or --sample [--temperature T] with per-run generators as pokerogue-eval), and keep a random share
--keep of the `command` decisions (fight menu) of any wave, with the action, the policy's probabilities and
the wave. The output has log_rival.py's keys, so the warm starts read it as they read the wave-8 logs; `run`
counts from 0 (the seed is train-(FIRST + run)).

    uv run python log_states.py MODEL.zip OUT.npz [--sample] [--first 3000000] [--keep 0.05] [--num-envs 16]

Training (train.py --seed S) plays train-S.. upward, about 20,000 runs per 2M steps: 3000000.. is clear of
seeds 0 and 1000000.
"""

import argparse
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO
from sb3_contrib.common.maskable.utils import get_action_masks
from stable_baselines3.common.vec_env import SubprocVecEnv

from pokerogue_rl.train import make_env


def seed_of(run: int) -> int:
    """The sampling seed of run n, as pokerogue-eval --stochastic."""
    return int(np.random.SeedSequence([0, run]).generate_state(1)[0])


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("model", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--num-envs", type=int, default=16)
    p.add_argument("--episodes", type=int, default=1000)
    p.add_argument("--first", type=int, default=3_000_000)
    p.add_argument("--keep", type=float, default=0.05, help="share of command decisions to keep")
    p.add_argument("--sample", action="store_true")
    p.add_argument("--temperature", type=float, default=1.0)
    args = p.parse_args()

    model = MaskablePPO.load(args.model)
    n = args.num_envs
    env = SubprocVecEnv([make_env(7700 + i, n, 60.0, "train") for i in range(n)])
    env.seed(args.first)
    obs = env.reset()
    wave = [1] * n
    run = list(range(n))
    keep = np.random.default_rng(args.first)
    gens = [torch.Generator().manual_seed(seed_of(i)) for i in range(n)] if args.sample else None
    results: dict[int, tuple[int, str]] = {}
    d_run, d_wave, d_obs, d_act, d_probs = [], [], [], [], []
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
            if obs[i, 0] == 1 and run[i] < args.episodes and keep.random() < args.keep:
                d_run.append(run[i])
                d_wave.append(wave[i])
                d_obs.append(obs[i].astype(np.float32))
                d_act.append(int(actions[i]))
                d_probs.append(probs[i].numpy().astype(np.float16))
        obs, _, dones, infos = env.step(actions)
        for i, (done, info) in enumerate(zip(dones, infos)):
            assert info["seed"] == f"train-{args.first + run[i]}", (info["seed"], run[i])
            if done:
                if run[i] < args.episodes:
                    results[run[i]] = (info["wave"], info.get("outcome", ""))
                run[i] += n
                if gens is not None:
                    gens[i].manual_seed(seed_of(run[i]))
                wave[i] = 1
            else:
                wave[i] = info["wave"]
    env.close()

    w = np.array([results[r][0] for r in range(args.episodes)])
    np.savez_compressed(
        args.out,
        wave=w,
        outcome=np.array([results[r][1] for r in range(args.episodes)]),
        run=np.array(d_run),
        obs_wave=np.array(d_wave),
        obs=np.stack(d_obs),
        action=np.array(d_act),
        probs=np.stack(d_probs),
    )
    print(f"{args.out.name}: mean wave {w.mean():.2f}, {len(d_run)} command decisions kept "
          f"(waves {min(d_wave)}..{max(d_wave)})")


if __name__ == "__main__":
    main()
