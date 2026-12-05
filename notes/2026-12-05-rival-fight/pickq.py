"""Move-pick quality of several models on the same logged command states (old-argmax.npz): how often each
model's argmax move is the best by the rough damage score of override.py, and its damage relative to the best.

    python pickq.py OBS.npz MODEL.zip [...]
"""
import sys

import decode as d
import numpy as np
import torch
from override import rough
from sb3_contrib import MaskablePPO

f = dict(np.load(sys.argv[1]))
keep, scores = [], []
for k in range(len(f["run"])):
    o = f["obs"][k]
    legal = f["probs"][k][:4].astype(float) > 0
    if o[0] != 1 or legal.sum() < 2:
        continue
    field = int(np.argmax(o[14:16]))
    for p in range(6):
        me = d.own(o, p)
        if me and me["field"] == field:
            s = [rough(m, me, o, d.PARTY0 + d.OWN_W * p) if legal[i] else -1 for i, m in enumerate(me["moves"])]
            if max(s) > 0:
                keep.append(k)
                scores.append(s + [-1] * (4 - len(s)))
scores = np.array(scores)
obs = torch.tensor(f["obs"][keep])
mask = torch.tensor(scores >= 0)
best = scores.max(1)
print(f"{len(keep)} command states with 2+ legal moves; slot 0 is best in {np.mean(scores[:, 0] >= best):.0%}; "
      f"slot 0 damage / best {np.mean(np.maximum(scores[:, 0], 0) / best):.2f}")
for path in sys.argv[2:]:
    pol = MaskablePPO.load(path, device="cpu").policy
    with torch.no_grad():
        logits = pol.action_net(pol.mlp_extractor.forward_actor(pol.extract_features(obs, pol.pi_features_extractor)))[:, :4]
    pick = logits.masked_fill(~mask, -1e9).argmax(1).numpy()
    got = np.maximum(scores[np.arange(len(pick)), pick], 0)
    lr = path.split("runs/")[-1].split("/")[0]
    print(f"  {lr:<17} picks best {np.mean(got >= best):.0%}, damage/best {np.mean(got / best):.2f}, "
          f"picks slot 0 {np.mean(pick == 0):.0%}")
