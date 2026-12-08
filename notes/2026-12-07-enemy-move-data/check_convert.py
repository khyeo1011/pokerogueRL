"""Check convert.py on observations from the new bridge: strip the enemy move data, convert it back, and compare.
Nothing may differ. Plays random legal actions.

    uv run python check_convert.py [STEPS]   (needs one bridge on port 7700)
"""
import sys

import numpy as np
from convert import ENEMY_START, NEW_DIM, convert, strip

from pokerogue_rl.env import PokeRogueEnv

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
assert X.shape[1] == NEW_DIM
diff = convert(strip(X)) != X
print(f"{len(X)} observations; values that differ: {diff.sum()}")
known = X[:, [ENEMY_START + 207 * e + 85 + 11 * k for e in range(2) for k in range(4)]]
print(f"enemy move slots revealed: {int(known.sum())}")
