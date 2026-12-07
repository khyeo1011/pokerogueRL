"""Convert observations logged before the move data (OBS_DIM 2382) to the layout with it (2606): after each own
move slot's (ID, PP left, max PP), insert its type ID, category one-hot, has-power flag, power / 100, can-miss
flag and accuracy / 100, as bridge/encoding.ts writes them. The type is the move's base type: the old logs
don't say how the user's ability would change it (Pixilate, Weather Ball...), which the new bridge writes.

moves.json is the game's allMoves as [id, type, category, power, accuracy], dumped through the vitest harness.
"""
import json
from pathlib import Path

import numpy as np

OLD_DIM, NEW_DIM = 2382, 2606
# Own-Pokémon blocks in the old layout: the catch stage's, then the six party slots.
OLD_OWN = [324] + [684 + 192 * p for p in range(6)]
OWN_MOVES, MAX_MOVES, OLD_MOVE_WIDTH, EXTRA = 46, 4, 3, 8

_moves = json.loads((Path(__file__).with_name("moves.json")).read_text())
TABLE = np.zeros((len(_moves) + 1, EXTRA), np.float32)  # row = move ID + 1, as the obs holds it; row 0: no move
for move_id, mtype, category, power, accuracy in _moves:
    row = TABLE[move_id + 1]
    row[0] = mtype + 1 if mtype >= 0 else 0
    row[1 + category] = 1
    row[4], row[5] = power >= 0, max(power, 0) / 100
    row[6], row[7] = accuracy >= 0, max(accuracy, 0) / 100


def convert(x: np.ndarray) -> np.ndarray:
    """(N, 2382) observations -> (N, 2606)."""
    assert x.shape[1] == OLD_DIM, x.shape
    parts, pos = [], 0
    for block in OLD_OWN:
        for k in range(MAX_MOVES):
            col = block + OWN_MOVES + OLD_MOVE_WIDTH * k
            parts += [x[:, pos : col + OLD_MOVE_WIDTH], TABLE[np.rint(x[:, col]).astype(int)]]
            pos = col + OLD_MOVE_WIDTH
    parts.append(x[:, pos:])
    out = np.concatenate(parts, axis=1)
    assert out.shape[1] == NEW_DIM
    return out


def strip(x: np.ndarray) -> np.ndarray:
    """The inverse, for checking convert() on new observations: (N, 2606) -> (N, 2382)."""
    keep = np.ones(NEW_DIM, bool)
    shift = 0
    for block in OLD_OWN:
        for k in range(MAX_MOVES):
            col = block + shift + OWN_MOVES + OLD_MOVE_WIDTH * k + OLD_MOVE_WIDTH
            keep[col : col + EXTRA] = False
            shift += EXTRA
    return x[:, keep]
