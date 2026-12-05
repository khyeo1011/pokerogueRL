"""Per model: activation fn, and per policy/value MLP layer the share of tanh outputs with |a| > 0.95 and the
mean std across states (on logged wave-8 observations); plus how much the move logits vary across states.

    python saturation.py OBS.npz MODEL.zip [...]
"""
import sys

import numpy as np
import torch
from sb3_contrib import MaskablePPO

f = np.load(sys.argv[1])
obs = torch.tensor(f["obs"])
cmd = obs[:, 0] == 1
for path in sys.argv[2:]:
    pol = MaskablePPO.load(path, device="cpu").policy
    out = []
    with torch.no_grad():
        feats = pol.extract_features(obs, pol.pi_features_extractor)
        for name, net in [("pi", pol.mlp_extractor.policy_net), ("vf", pol.mlp_extractor.value_net)]:
            x = feats
            for layer in net:
                x = layer(x)
                if isinstance(layer, torch.nn.Tanh):
                    out.append(f"{name}{len(out) % 2}: sat {(x.abs() > 0.95).float().mean():.0%} std {x.std(0).mean():.3f}")
        logits = pol.action_net(pol.mlp_extractor.forward_actor(feats))[cmd, :4]
        rel = logits - logits.mean(1, keepdim=True)
    acts = {type(m).__name__ for m in pol.mlp_extractor.modules() if not isinstance(m, (torch.nn.Linear, torch.nn.Sequential))}
    tag = path.split("runs/")[-1].replace("/checkpoints/model_", " ").replace("_steps.zip", "").replace("/model.zip", " final")
    print(f"{tag:<28} {acts - {'MlpExtractor'}} {' | '.join(out)} | move-logit std across states {rel.std(0).mean():.3f}")
