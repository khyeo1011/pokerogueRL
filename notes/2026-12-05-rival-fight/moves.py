"""How the policy picks moves at wave 8: does P(slot) depend on the state, or only on which slots are legal?
And how good the chosen move is (power x type effectiveness x STAB) against the best legal one.

    python moves.py OUT.npz [...]
"""

import sys
from collections import defaultdict

import decode as d
import numpy as np


def score(m: int, me: dict, foe: dict) -> float | None:
    """Rough damage weight of move m: power x effectiveness x STAB; 0 for status; None if variable power."""
    t, cat, power = d.MOVE_DATA[m]
    if cat == "STATUS":
        return 0.0
    if power <= 0:
        return None
    return power * d.effectiveness(t, foe["types"]) * (1.5 if t in me["types"] else 1.0)


def analyse(path: str) -> None:
    f = dict(np.load(path))
    groups = defaultdict(list)  # legal-slot pattern -> list of P(slots)
    rows = []  # per command decision: run, lost, chosen slot, chosen score, best score, best slot
    for k in range(len(f["run"])):
        o = f["obs"][k]
        if o[0] != 1:  # command stage
            continue
        pr = f["probs"][k].astype(float)
        legal = tuple(pr[:4] > 0)
        if not any(legal):
            continue
        groups[legal].append(pr[:4] / pr[:4].sum())
        a = int(f["action"][k])
        mine = [p for p in d.party(o) if p["field"] == 0]
        foe = d.enemy(o, 0) or d.enemy(o, 1)
        if a >= 4 or not mine or foe is None:
            continue
        me = mine[0]
        scores = [score(m, me, foe) if legal[s] else None for s, m in enumerate(me["moves"])]
        if any(s is None and legal[i] for i, s in enumerate(scores)):
            continue  # a variable-power move: skip the decision
        best = max(s for s in scores if s is not None)
        r = int(f["run"][k])
        rows.append((r, f["wave"][r] == 8, a, scores[a], best, int(np.nanargmax([s if s is not None else -1 for s in scores]))))

    print(f"## {path}")
    print("P(slot) by legal pattern (mean, and std across states):")
    for legal, ps in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:5]:
        ps = np.array(ps)
        pat = "".join("x" if l else "." for l in legal)
        print(f"  {pat} n={len(ps):5d} mean {np.round(ps.mean(0), 2)} std {np.round(ps.std(0), 3)} "
              f"argmax=slot0 {np.mean(ps.argmax(1) == 0):.0%}")
    rows = np.array(rows, dtype=float)
    lost = rows[:, 1] == 1
    chosen, best = rows[:, 3], rows[:, 4]
    print(f"command decisions with a move scored: {len(rows)} ({lost.sum():.0f} in lost runs)")
    for name, m in [("all", np.ones(len(rows), bool)), ("lost runs", lost), ("won runs", ~lost)]:
        c, b = chosen[m], best[m]
        print(f"  {name:9s}: chose the best move {np.mean(c >= b):.0%}, chosen/best damage {np.mean(c / np.maximum(b, 1e-9)):.2f}, "
              f"chose a no-damage move (status or immune) while a damaging one was legal {np.mean((c == 0) & (b > 0)):.0%}, "
              f"slot 0 {np.mean(rows[m, 2] == 0):.0%}, best is slot 0 {np.mean(rows[m, 5] == 0):.0%}")


for p in sys.argv[1:]:
    analyse(p)
