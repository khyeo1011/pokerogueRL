"""Convert observations to the layout with enemy move data (OBS_DIM 2670): after each enemy move slot's (known,
ID, PP used), insert the move's type ID, category one-hot, has-power flag, power / 100, can-miss flag and
accuracy / 100, as bridge/encoding.ts writes them. Enemy moves carry their base type on the bridge too, so this
is exact. Takes the move-data layout (2606) or the one before it (2382, through 2026-12-06-move-data/convert.py).
"""
import importlib.util
from pathlib import Path

import numpy as np

# The 2382 -> 2606 converter, also named convert.py: loaded by path under another name.
_spec = importlib.util.spec_from_file_location(
    "convert_own", Path(__file__).resolve().parents[1] / "2026-12-06-move-data/convert.py")
own = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(own)

OLD_DIM, NEW_DIM = 2606, 2670
ENEMY_START, OLD_ENEMY_WIDTH, ENEMY_MOVES, MAX_FIELD = 2256, 175, 85, 2
MAX_MOVES, OLD_MOVE_WIDTH, EXTRA = 4, 3, 8


def convert(x: np.ndarray) -> np.ndarray:
    """(N, 2382 or 2606) observations -> (N, 2670)."""
    if x.shape[1] == own.OLD_DIM:
        x = own.convert(x)
    assert x.shape[1] == OLD_DIM, x.shape
    parts, pos = [], 0
    for e in range(MAX_FIELD):
        for k in range(MAX_MOVES):
            col = ENEMY_START + OLD_ENEMY_WIDTH * e + ENEMY_MOVES + OLD_MOVE_WIDTH * k
            # (known, ID + 1, PP used): an unrevealed slot has ID 0, which is TABLE's empty row.
            parts += [x[:, pos : col + OLD_MOVE_WIDTH], own.TABLE[np.rint(x[:, col + 1]).astype(int)]]
            pos = col + OLD_MOVE_WIDTH
    parts.append(x[:, pos:])
    out = np.concatenate(parts, axis=1)
    assert out.shape[1] == NEW_DIM
    return out


def strip(x: np.ndarray) -> np.ndarray:
    """The inverse, for checking convert() on new observations: (N, 2670) -> (N, 2606)."""
    keep = np.ones(NEW_DIM, bool)
    shift = 0
    for e in range(MAX_FIELD):
        for k in range(MAX_MOVES):
            col = ENEMY_START + OLD_ENEMY_WIDTH * e + shift + ENEMY_MOVES + OLD_MOVE_WIDTH * k + OLD_MOVE_WIDTH
            keep[col : col + EXTRA] = False
            shift += EXTRA
    return x[:, keep]
