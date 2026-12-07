"""Check convert.py on observations from the new bridge: strip the move data, convert it back, and compare.
Only the move type may differ (the bridge writes the type as the user would use it). Plays random legal moves.

    uv run python check_convert.py [STEPS]   (needs one bridge on port 7700)
"""
import sys

import numpy as np
from convert import NEW_DIM, convert, strip

from pokerogue_rl.env import PokeRogueEnv
from pokerogue_rl.network import MOVE_TYPE, load_spec

steps = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
env = PokeRogueEnv()
rng = np.random.default_rng(0)
obs, _ = env.reset(seed=0)
X = [obs]
for _ in range(steps):
    obs, _, term, trunc, _ = env.step(rng.choice(np.flatnonzero(env.action_masks())))
    if term or trunc:
        obs, _ = env.reset()
    X.append(obs)
env.close()
X = np.array(X)
diff = convert(strip(X)) != X
spec = load_spec()
move_slots = spec["vocabs"]["move"]["slots"]
type_cols = [c + MOVE_TYPE for c in move_slots if c + MOVE_TYPE in spec["vocabs"]["type"]["slots"]]
assert len(type_cols) == 28, len(type_cols)
other = np.delete(diff, type_cols, axis=1)
assert X.shape[1] == NEW_DIM
print(f"{len(X)} observations; values that differ outside the move types: {other.sum()}")
moves_seen = (X[:, [c - MOVE_TYPE for c in type_cols]] > 0)
print(f"move slots filled: {moves_seen.sum()}, of them with a type other than the base type: "
      f"{diff[:, type_cols][moves_seen].sum()}")
