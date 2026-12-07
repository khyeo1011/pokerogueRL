"""A --move-head model whose move scorer starts from supervised learning: train.py's fresh model (same seed, so
the same initial weights as a plain --move-head run), then the scorer and the move embedding trained to pick
the rough-best move (override.py's damage score) on logged wave-8 command states. Train on eval-0..699, test
on eval-700..999. Only those parameters are in the optimizer: the shared attack logit cancels in the softmax
over the four moves, so the rest gets no gradient, and Adam would turn rounding noise there into full steps.
Trained to convergence the scorer is sure (a median spread of ~30 logits between a state's best and worst
move), so PPO would never sample another move. --spread S scales the scorer's output layer so the median
spread on the training states is S: the same picks, less sure. Its bias is the same for every slot and cancels.
Continue with PPO: scripts/train.sh N --resume OUT.zip ...

    python warmstart.py [--spread S] OUT.zip LOG.npz [...]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "2026-12-05-rival-fight"))

import decode as d
import gymnasium as gym
import numpy as np
import torch
from override import rough
from sb3_contrib import MaskablePPO

from pokerogue_rl.env import N_ACTIONS, OBS_DIM
from pokerogue_rl.network import MoveAwarePolicy, policy_kwargs
from pokerogue_rl.train import HYPERPARAMS

parser = argparse.ArgumentParser()
parser.add_argument("--spread", type=float, help="median slot-score spread to scale the trained scorer to")
parser.add_argument("out")
parser.add_argument("logs", nargs="+")
args = parser.parse_args()

X, Y, M, R = [], [], [], []
for path in args.logs:
    f = dict(np.load(path))
    for k in np.flatnonzero(f["obs"][:, 0] == 1):
        o = f["obs"][k]
        legal = f["probs"][k][:4].astype(float) > 0
        field = int(np.argmax(o[14:16]))
        me = d.own(o, field)
        if legal.sum() < 2 or me is None:
            continue
        s = [rough(m, me, o, d.PARTY0 + d.OWN_W * field) if legal[i] else -1 for i, m in enumerate(me["moves"])]
        s += [-1] * (4 - len(s))
        if max(s) <= 0:
            continue
        X.append(o)
        Y.append(int(np.argmax(s)))
        M.append(legal)
        R.append(int(f["run"][k]))
X, Y, M, R = torch.tensor(np.array(X)), torch.tensor(Y), torch.tensor(np.array(M)), np.array(R)
train, test = torch.tensor(R < 700), torch.tensor(R >= 700)
print(f"{len(Y)} states ({train.sum()} train, {test.sum()} test); slot 0 is best on test {(Y[test] == 0).float().mean():.0%}")


class Spaces(gym.Env):
    """Only the spaces: MaskablePPO needs an env to build the model, and --resume gives it the real ones."""
    observation_space = gym.spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
    action_space = gym.spaces.Discrete(N_ACTIONS)


model = MaskablePPO(MoveAwarePolicy, Spaces(), **HYPERPARAMS, policy_kwargs=policy_kwargs(True), seed=0, verbose=1)
pol = model.policy
X, Y, M, train, test = (t.to(model.device) for t in (X, Y, M, train, test))
params = [*pol.action_net.score.parameters(), pol.features_extractor.move_table.weight]
assert pol.share_features_extractor
opt = torch.optim.Adam(params, lr=3e-4)


def logits(x):
    return pol.action_net(pol.mlp_extractor.forward_actor(pol.extract_features(x, pol.pi_features_extractor)))[:, :4]


def spread_and_acc(s):
    """Median spread between the best and worst legal move's logit, and the best-move pick rate, on states s."""
    with torch.no_grad():
        z = logits(X[s])
        hi, lo = z.masked_fill(~M[s], -1e9), z.masked_fill(~M[s], 1e9)
        return (hi.max(1).values - lo.min(1).values).median().item(), (hi.argmax(1) == Y[s]).float().mean().item()


def report(tag):
    (_, a_train), (spread, a_test) = spread_and_acc(train), spread_and_acc(test)
    print(f"  {tag}: best-move picks train {a_train:.0%}, test {a_test:.0%}; test slot-score spread median {spread:.2f}",
          flush=True)


before = {n: p.detach().clone() for n, p in pol.named_parameters()}
report("epoch  0")
pol.train()
idx = torch.nonzero(train).squeeze(1)
torch.manual_seed(0)
for epoch in range(1, 31):
    for b in idx[torch.randperm(len(idx), device=idx.device)].split(256):
        loss = torch.nn.functional.cross_entropy(logits(X[b]).masked_fill(~M[b], -1e8), Y[b])
        opt.zero_grad()
        loss.backward()
        opt.step()
    if epoch in (1, 3, 10, 30):
        report(f"epoch {epoch:2d}")
pol.set_training_mode(False)
if args.spread:
    with torch.no_grad():
        pol.action_net.score[-1].weight.mul_(args.spread / spread_and_acc(train)[0])
    report(f"scaled to {args.spread:g}")
changed = [n for n, p in pol.named_parameters() if not torch.equal(p, before[n])]
print("changed:", ", ".join(changed))
model.save(args.out)
print(f"saved {args.out}")
