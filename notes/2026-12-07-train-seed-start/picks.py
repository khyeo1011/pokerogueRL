"""Best-move picks of models' move scorers on logged command states, labelled as the warm starts label them
(the rough-best move, 2026-12-05-rival-fight/override.py), on the held-out runs (700..999) of each log, by wave.

    uv run python picks.py --models A.zip B.zip ... --logs LOG.npz ...

Logs from log_rival.py (wave 8 only) or log_states.py (every wave, with obs_wave). Models in the 2606 layout.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np
import torch
from sb3_contrib import MaskablePPO

NOTES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(NOTES / "2026-12-05-rival-fight"))
import decode as d
from override import rough

_spec = importlib.util.spec_from_file_location("convert_own", NOTES / "2026-12-06-move-data/convert.py")
conv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conv)

BUCKETS = [(1, 7), (8, 8), (9, 10), (11, 20), (21, 30), (31, 200)]


def label(f: dict, test_from: int = 700):
    """(obs, best slot, legal mask, wave) of the labelled held-out command states, as the warm starts label."""
    X, Y, M, W = [], [], [], []
    waves = f["obs_wave"] if "obs_wave" in f else np.full(len(f["run"]), 8)
    for k in np.flatnonzero((f["obs"][:, 0] == 1) & (f["run"] >= test_from)):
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
        W.append(int(waves[k]))
    return conv.convert(np.array(X)), np.array(Y), np.array(M), np.array(W)


def picks(model: MaskablePPO, X, M) -> np.ndarray:
    pol = model.policy
    out = []
    with torch.no_grad():
        for i in range(0, len(X), 2048):
            x = torch.tensor(X[i:i + 2048], device=model.device)
            z = pol.action_net(pol.mlp_extractor.forward_actor(pol.extract_features(x, pol.pi_features_extractor)))[:, :4]
            out.append(z.masked_fill(~torch.tensor(M[i:i + 2048], device=model.device), -1e9).argmax(1).cpu().numpy())
    return np.concatenate(out)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--models", nargs="+", required=True)
    p.add_argument("--logs", nargs="+", required=True)
    a = p.parse_args()
    parts = [label(dict(np.load(path))) for path in a.logs]
    X, Y, M, W = (np.concatenate(z) for z in zip(*parts))
    head = "  ".join(f"{lo}-{hi}" if lo != hi else f"{lo}" for lo, hi in BUCKETS)
    print(f"{len(Y)} held-out states; by wave: {head}")
    counts = [int(((W >= lo) & (W <= hi)).sum()) for lo, hi in BUCKETS]
    print(f"{'states':>40}  {'all':>6}  " + "  ".join(f"{c:>6}" for c in counts))
    print(f"{'slot 0':>40}  {np.mean(Y == 0):6.1%}  " + "  ".join(
        f"{np.mean(Y[(W >= lo) & (W <= hi)] == 0):6.1%}" if c else f"{'':>6}" for (lo, hi), c in zip(BUCKETS, counts)))
    for path in a.models:
        hit = picks(MaskablePPO.load(path), X, M) == Y
        cells = [f"{hit[(W >= lo) & (W <= hi)].mean():6.1%}" if c else f"{'':>6}" for (lo, hi), c in zip(BUCKETS, counts)]
        print(f"{path[-40:]:>40}  {hit.mean():6.1%}  " + "  ".join(cells))


if __name__ == "__main__":
    main()
