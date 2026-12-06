"""Are wave-8 rival losses the same seeds across (model, mode)? Per seed: how many of the 12 rows lost at
wave 8 among rows that reached wave 8, vs what independent losses would give. Writes seed_hardness.csv
(per seed: rows that reached wave 8, rows that lost there, greedy's wave), which seeds.py reads."""
import csv
from math import comb
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
RUNS = {"old": "20261204-100000", "p01": "20261204-192409", "p05": "20261205-014255"}
MODES = {"argmax": "", "T1": "-stochastic", "T0.5": "-stochastic-t0.5", "T0.3": "-stochastic-t0.3"}
rows = {}
for m, r in RUNS.items():
    for mode, suf in MODES.items():
        with (ROOT / "runs" / r / f"model_eval-1000{suf}.csv").open() as f:
            rows[f"{m}-{mode}"] = np.array([int(x["wave"]) for x in csv.DictReader(f)])
with (ROOT / "notes/2026-10-19-greedy-baseline/waves.csv").open() as f:
    g = {x["seed"]: int(x["wave"]) for x in csv.DictReader(f)}
greedy = np.array([g[f"eval-{i}"] for i in range(1000)])

W = np.stack(list(rows.values()))  # 12 x 1000
reached = W >= 8
lost8 = W == 8
nreach = reached.sum(0)
nlost = lost8.sum(0)
p = lost8.sum() / reached.sum()
print(f"pooled P(lose at 8 | reach 8) = {p:.3f}")
full = nreach == 12
print(f"seeds where all 12 rows reach wave 8: {full.sum()}")
hist = np.bincount(nlost[full], minlength=13)
exp = [comb(12, k) * p**k * (1 - p) ** (12 - k) * full.sum() for k in range(13)]
print("k rows lost at 8 | observed | expected if independent")
for k in range(13):
    print(f"{k:2d} {hist[k]:5d} {exp[k]:8.1f}")
# share of all wave-8 losses that fall on 'rival-hard' seeds (>=9 of 12)
hard = full & (nlost >= 9)
print(f"hard seeds (>=9/12 lose at 8): {hard.sum()}, they hold {lost8[:, hard].sum() / lost8.sum():.0%} of all wave-8 losses")
easy = full & (nlost == 0)
print(f"never lose at 8: {easy.sum()}")
# greedy on the same seeds
for name, mask in [("hard", hard), ("0/12", easy), ("1-8/12", full & (nlost >= 1) & (nlost <= 8))]:
    gr = greedy[mask]
    print(f"greedy on {name:6s} seeds: n={mask.sum():4d}, lose at 8 {np.mean(gr == 8):.0%}, reach 8 {np.mean(gr >= 8):.0%}, mean wave {gr.mean():.1f}")
with Path(__file__).with_name("seed_hardness.csv").open("w", newline="") as fh:
    out = csv.writer(fh)
    out.writerow(["seed", "rows_reached_8", "rows_lost_at_8", "greedy_wave"])
    out.writerows([f"eval-{i}", nreach[i], nlost[i], greedy[i]] for i in range(1000))
