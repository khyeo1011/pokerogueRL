"""Where does the state stop mattering? On logged wave-8 observations, for several models: the spread across
states of the move logits, the ball/switch logits, the value, and the policy/value latents.

    python collapse.py OBS.npz MODEL.zip [MODEL.zip ...]
"""

import sys

import numpy as np
import torch
from sb3_contrib import MaskablePPO

f = np.load(sys.argv[1])
obs = torch.tensor(f["obs"])
cmd = obs[:, 0] == 1  # command stage
for path in sys.argv[2:]:
    pol = MaskablePPO.load(path, device="cpu").policy
    with torch.no_grad():
        feats = pol.extract_features(obs, pol.pi_features_extractor)
        lp, lv = pol.mlp_extractor(feats)
        logits = pol.action_net(lp)
        value = pol.value_net(lv).squeeze(1)
    W, b = pol.action_net.weight.detach(), pol.action_net.bias.detach()
    l = logits[cmd]
    rel = l[:, :4] - l[:, :4].mean(1, keepdim=True)  # move logits relative to each other (the mask doesn't matter)
    alive_p = (lp > 0).float().mean(0)
    print(f"## {path.split('runs/')[-1]}")
    print(f"  features: std across states, mean over dims {feats.std(0).mean():.3f}")
    print(f"  policy latent: std across states {lp.std(0).mean():.3f} (mean |act| {lp.abs().mean():.3f}), "
          f"dead units {(alive_p == 0).float().mean():.0%}, always-on {(alive_p == 1).float().mean():.0%}")
    print(f"  value latent: std across states {lv.std(0).mean():.3f}; value: mean {value.mean():.2f} std {value.std():.2f}")
    print(f"  move logits (command states, n={cmd.sum()}): bias {b[:4].numpy().round(2)}, "
          f"W.latent mean {(l[:, :4] - b[:4]).mean(0).numpy().round(2)}")
    print(f"    relative to their mean: mean {rel.mean(0).numpy().round(2)}, std across states {rel.std(0).numpy().round(3)}")
    print(f"  |W| rows: moves {W[:4].norm(dim=1).numpy().round(3)}, ball {W[18].norm():.3f}, switch {W[12:18].norm(dim=1).mean():.3f}; "
          f"latent norm {lp.norm(dim=1).mean():.2f}")
    print(f"  other logits std across states: ball0 {l[:, 18].std():.3f}, run {l[:, 23].std():.3f}, switch {l[:, 12:18].std(0).mean():.3f}")
