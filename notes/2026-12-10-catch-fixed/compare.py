"""Each arm (two runs, seeds 0 and 1e6) on the fixed catch game, against old T (2M with every ball catching) and
against greedy: per eval seed (eval-0..999), each arm averaged over its two runs. Argmax, and sampled where it
was recorded. The CI covers eval noise only; run-to-run noise is ~1 wave (2026-12-06-move-data.md).

    uv run python compare.py

Reads waves/ARM-CKPT-sN[-stochastic].csv (pokerogue-eval's CSVs, copied by run.sh).
"""
import csv
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
GREEDY = HERE.parent / "2026-10-19-greedy-baseline/waves.csv"
ARMS = [
    ("old T (free catches)", "old", ["final"]),
    ("retrained from T's warm start", "retrained", ["500k", "1M", "1.5M", "final"]),
    ("old T fine-tuned", "finetune", ["500k", "1M"]),
    ("old T, balls masked", "noballs-old", ["final"]),
    ("old T fine-tuned, balls masked", "noballs-finetune", ["final"]),
]


def waves(path: Path) -> np.ndarray:
    with path.open() as f:
        rows = sorted(csv.DictReader(f), key=lambda r: int(r["seed"].removeprefix("eval-")))
    return np.array([int(r["wave"]) for r in rows], float)[:1000]


def paired(diff: np.ndarray) -> str:
    return f"{diff.mean():+5.2f} ± {1.96 * diff.std(ddof=1) / math.sqrt(len(diff)):.2f}"


def main() -> None:
    greedy = waves(GREEDY)
    for mode in ("", "-stochastic"):
        print(f"{'argmax' if not mode else 'sampled'} (greedy {greedy.mean():.2f})")
        print(f"  {'':31} {'ckpt':>5}  {'s0':>6} {'s1e6':>6} | {'arm - old T':>13} | {'arm - greedy':>13}")
        old = [waves(HERE / f"waves/old-final-s{s}{mode}.csv") for s in (0, 1)]
        old_mean = (old[0] + old[1]) / 2
        for label, arm, ckpts in ARMS:
            for ck in ckpts:
                files = [HERE / f"waves/{arm}-{ck}-s{s}{mode}.csv" for s in (0, 1)]
                if not all(f.exists() for f in files):
                    continue
                w = [waves(f) for f in files]
                mean = (w[0] + w[1]) / 2
                vs_old = "" if arm == "old" else paired(mean - old_mean)
                print(f"  {label:31} {ck:>5}  {w[0].mean():6.2f} {w[1].mean():6.2f} | {vs_old:>13} | {paired(mean - greedy)}")
                label = ""


if __name__ == "__main__":
    main()
