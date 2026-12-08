"""Two arms of two runs each (seeds 0 and 1000000), at matched checkpoints: each run's mean wave, and the arms'
difference per eval seed, B minus A, each arm averaged over its runs. The CI covers eval noise only; the
spread between an arm's two runs is the run-to-run noise.

    uv run python arms.py A_S0_DIR A_S1_DIR B_S0_DIR B_S1_DIR
"""
import csv
import math
import sys
from pathlib import Path

import numpy as np

CKPTS = [("500k", "checkpoints/model_500000_steps"), ("1M", "checkpoints/model_1000000_steps"),
         ("1.5M", "checkpoints/model_1500000_steps"), ("final", "model")]


def waves(path: Path) -> np.ndarray:
    with path.open() as f:
        rows = sorted(csv.DictReader(f), key=lambda r: int(r["seed"].removeprefix("eval-")))
    return np.array([int(r["wave"]) for r in rows], float)


def main() -> None:
    a0, a1, b0, b1 = map(Path, sys.argv[1:5])
    for mode in ("", "-stochastic"):
        print(f"{'argmax' if not mode else 'sampled'}: A s0, A s1, B s0, B s1 | A s1 - A s0, B s1 - B s0 | B - A (both seeds)")
        for name, ck in CKPTS:
            w = [waves(d / f"{ck}_eval-1000{mode}.csv") for d in (a0, a1, b0, b1)]
            diff = (w[2] + w[3]) / 2 - (w[0] + w[1]) / 2
            ci = 1.96 * diff.std(ddof=1) / math.sqrt(len(diff))
            print(f"  {name:>5}  " + "  ".join(f"{x.mean():5.2f}" for x in w)
                  + f" | {w[1].mean() - w[0].mean():+5.2f}  {w[3].mean() - w[2].mean():+5.2f}"
                  + f" | {diff.mean():+5.2f} ± {ci:.2f}")


if __name__ == "__main__":
    main()
