"""How strongly a --move-head model's scorer separates the move slots, on logged command states with 2+ legal
moves: the median and 90th-percentile spread between the best and worst legal slot's score, the median
probability of the top move among the moves, and the norm of the scorer's output layer.

    python spread.py LOG.npz MODEL.zip [...]
"""
import sys
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO

f = dict(np.load(sys.argv[1]))
legal = f["probs"][:, :4].astype(float) > 0
keep = (f["obs"][:, 0] == 1) & (legal.sum(1) >= 2)
obs, mask = torch.tensor(f["obs"][keep]), torch.tensor(legal[keep])
for path in sys.argv[2:]:
    pol = MaskablePPO.load(path, device="cpu").policy
    head = pol.action_net
    with torch.no_grad():
        latent = pol.mlp_extractor.forward_actor(pol.extract_features(obs, pol.pi_features_extractor))
        moves = head(latent)[:, :4]
        # The shared attack logit, the same for every slot: what's left is the scorer's.
        scores = moves - head.base(latent[:, : head.latent_dim])[:, :1]
    spread = scores.masked_fill(~mask, -1e9).max(1).values - scores.masked_fill(~mask, 1e9).min(1).values
    top = torch.softmax(moves.masked_fill(~mask, -1e9), 1).max(1).values
    print(f"{Path(path).name:<26} slot-score spread median {spread.median():.3f} p90 {spread.quantile(0.9):.3f}; "
          f"top move prob median {top.median():.2f}; scorer out-weight norm {head.score[-1].weight.norm():.4f}")
