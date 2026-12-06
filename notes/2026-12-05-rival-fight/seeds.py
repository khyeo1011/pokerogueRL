"""What makes a seed's rival fight hard? Per seed that reached wave 8 in a log_rival.py npz: the rival's team,
our party, and our matchup against the rival's lead, then wave-8 loss rates by each, and hard vs easy seeds
(from overlap.py's seed_hardness.csv: lost at 8 in >= 9 of 12 eval rows vs in none).

    python seeds.py OUT.npz
"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import decode as d
import numpy as np

HERE = Path(__file__).parent
BST = {int(k): v["bst"] for k, v in json.loads((HERE / "bst.json").read_text()).items()}
with (HERE / "seed_hardness.csv").open() as fh:
    _rows = list(csv.DictReader(fh))
nreach = np.array([int(r["rows_reached_8"]) for r in _rows])
nlost = np.array([int(r["rows_lost_at_8"]) for r in _rows])


def score(m: int, me: dict, foe: dict) -> float:
    t, cat, power = d.MOVE_DATA[m]
    if cat == "STATUS":
        return 0.0
    power = power if power > 0 else 60  # variable power: a middling guess
    return power * d.effectiveness(t, foe["types"]) * (1.5 if t in me["types"] else 1.0)


f = dict(np.load(sys.argv[1]))
rows = []
for r in np.unique(f["run"]):
    idx = np.flatnonzero(f["run"] == r)
    first = next((k for k in idx if d.enemy(f["obs"][k], 0) or d.enemy(f["obs"][k], 1)), None)
    if first is None:
        continue
    o = f["obs"][first]
    foe = d.enemy(o, 0) or d.enemy(o, 1)
    seen = [e for k in idx for e in (d.enemy(f["obs"][k], 0), d.enemy(f["obs"][k], 1)) if e]
    levels = {e["species"]: e["level"] for e in seen}
    party = d.party(o)
    alive = [p for p in party if p["hp"] > 0]
    slot0 = [score(p["moves"][0], p, foe) * p["level"] for p in alive if p["moves"]]
    best = [max(score(m, p, foe) for m in p["moves"]) * p["level"] for p in alive if p["moves"]]
    rows.append({
        "run": r, "lost": f["wave"][r] == 8,
        "hard": nreach[r] == 12 and nlost[r] >= 9, "easy": nreach[r] == 12 and nlost[r] == 0,
        "lead": d.name(foe["species"]), "lead_lv": foe["level"], "lead_types": tuple(foe["types"]),
        "rival_n": len(d.tray(o)), "rival_max_lv": max(levels.values()),
        "n": len(alive), "max_lv": max(p["level"] for p in alive), "sum_lv": sum(p["level"] for p in alive),
        "hp": np.mean([p["hp"] for p in party]),
        "max_bst": max(BST.get(p["species"], 0) for p in alive),
        "slot0": max(slot0, default=0), "best": max(best, default=0),
        "start_n": len(d.party(f["start_obs"][r])),
    })

lost = np.array([x["lost"] for x in rows])
print(f"{len(rows)} seeds reached wave 8, lost there {lost.mean():.1%}")
print("rival lead:", Counter(x["lead"] for x in rows).most_common(12))
print("rival tray size:", Counter(x["rival_n"] for x in rows), " lead level:", Counter(x["lead_lv"] for x in rows))


def by(key: str, bins: list[float]) -> None:
    v = np.array([x[key] for x in rows], float)
    edges = np.digitize(v, bins)
    out = []
    for b in range(len(bins) + 1):
        m = edges == b
        if m.sum() >= 15:
            lo = "<" + str(bins[0]) if b == 0 else (f">={bins[-1]}" if b == len(bins) else f"{bins[b - 1]}-{bins[b]}")
            out.append(f"{lo}: {lost[m].mean():.0%} (n={m.sum()})")
    print(f"  {key:<8} " + ", ".join(out))


print("wave-8 loss rate by:")
by("max_lv", [7, 8, 9, 10, 11])
by("sum_lv", [20, 25, 30, 35, 40])
by("n", [3, 4, 5, 6])
by("hp", [0.5, 0.7, 0.9, 0.99])
by("max_bst", [300, 350, 400, 450])
by("slot0", [300, 500, 700, 900, 1200])
by("best", [300, 500, 700, 900, 1200])
by("start_n", [3, 4, 5])

hard = np.array([x["hard"] for x in rows])
easy = np.array([x["easy"] for x in rows])
print(f"hard seeds {hard.sum()}, easy seeds {easy.sum()}: mean of")
for key in ["max_lv", "sum_lv", "n", "hp", "max_bst", "slot0", "best", "start_n", "lead_lv", "rival_max_lv"]:
    v = np.array([x[key] for x in rows], float)
    print(f"  {key:<12} hard {v[hard].mean():7.2f}  easy {v[easy].mean():7.2f}")
lt = Counter(tuple(d.TYPES[t] for t in x["lead_types"]) for x in np.array(rows)[hard])
le = Counter(tuple(d.TYPES[t] for t in x["lead_types"]) for x in np.array(rows)[easy])
print("  rival lead types, hard:", lt.most_common(5), "\n                   easy:", le.most_common(5))
