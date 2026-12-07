"""A --move-head model as train.py makes it (seed 0), except that the move scorer's output layer starts at
orthogonal gain G instead of 0.01, so PPO's gradient reaches the scorer's hidden layers at full size from the
start. Prints the starting slot-score spread on logged command states: a large one is a random preference.
Continue with PPO: scripts/train.sh N --resume OUT.zip ...

    python regain.py --gain G OUT.zip LOG.npz [...]
"""
import argparse
from functools import partial

import gymnasium as gym
import numpy as np
import torch
from sb3_contrib import MaskablePPO

from pokerogue_rl.env import N_ACTIONS, OBS_DIM
from pokerogue_rl.network import MoveAwarePolicy, policy_kwargs
from pokerogue_rl.train import HYPERPARAMS

parser = argparse.ArgumentParser()
parser.add_argument("--gain", type=float, required=True)
parser.add_argument("out")
parser.add_argument("logs", nargs="+")
args = parser.parse_args()


class Spaces(gym.Env):
    """Only the spaces: MaskablePPO needs an env to build the model, and --resume gives it the real ones."""
    observation_space = gym.spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
    action_space = gym.spaces.Discrete(N_ACTIONS)


model = MaskablePPO(MoveAwarePolicy, Spaces(), **HYPERPARAMS, policy_kwargs=policy_kwargs(True), seed=0, verbose=1)
pol = model.policy
pol.action_net.score[-1].apply(partial(pol.init_weights, gain=args.gain))

obs = np.concatenate([np.load(p)["obs"] for p in args.logs])
legal = np.concatenate([np.load(p)["probs"][:, :4].astype(float) > 0 for p in args.logs])
keep = (obs[:, 0] == 1) & (legal.sum(1) >= 2)
x, m = torch.tensor(obs[keep], device=model.device), torch.tensor(legal[keep], device=model.device)
with torch.no_grad():
    z = pol.action_net(pol.mlp_extractor.forward_actor(pol.extract_features(x, pol.pi_features_extractor)))[:, :4]
    spread = z.masked_fill(~m, -1e9).max(1).values - z.masked_fill(~m, 1e9).min(1).values
    top = torch.softmax(z.masked_fill(~m, -1e9), 1).max(1).values
print(f"gain {args.gain:g}: {len(x)} command states; slot-score spread median {spread.median():.3f}, "
      f"top move prob median {top.median():.2f}")
model.save(args.out)
print(f"saved {args.out}")
