"""Paired per-seed wave differences, RUN - BASE, with 95% CIs: on all seeds, on eval-0..699 (whose wave-8
states the warm start trained on) and on eval-700..999 (unseen).

    python paired.py BASE.csv RUN.csv [...]
"""
import csv
import sys
from pathlib import Path

import numpy as np


def load(path: str) -> dict[str, int]:
    with open(path) as f:
        return {r["seed"]: int(r["wave"]) for r in csv.DictReader(f)}


base = load(sys.argv[1])
seeds = sorted(base, key=lambda s: int(s.split("-")[1]))
index = np.array([int(s.split("-")[1]) for s in seeds])
for path in sys.argv[2:]:
    run = load(path)
    d = np.array([run[s] - base[s] for s in seeds])
    parts = []
    for name, m in (("all", index >= 0), ("0-699", index < 700), ("700-999", index >= 700)):
        parts.append(f"{name} {d[m].mean():+.2f} ± {1.96 * d[m].std(ddof=1) / np.sqrt(m.sum()):.2f}")
    print(f"{Path(path).stem:<26} " + " | ".join(parts))
