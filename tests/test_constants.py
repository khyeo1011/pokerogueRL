"""OBS_DIM and N_ACTIONS agree between the env, the bridge and obs_spec.json (bridge/encoding.ts checks server.ts)."""

import re
from pathlib import Path

from pokerogue_rl.env import N_ACTIONS, OBS_DIM
from pokerogue_rl.network import load_spec

SERVER = (Path(__file__).parents[1] / "bridge" / "server.ts").read_text()


def server_const(name: str) -> int:
    match = re.search(rf"const {name} = (\d+);", SERVER)
    assert match, f"{name} not found in bridge/server.ts"
    return int(match[1])


def test_env_matches_server():
    assert OBS_DIM == server_const("OBS_DIM")
    assert N_ACTIONS == server_const("N_ACTIONS")


def test_spec_matches_env():
    """obs_spec.json (written by bridge/test/encoding.test.ts) is for the env's OBS_DIM."""
    spec = load_spec()
    assert spec["obs_dim"] == OBS_DIM
    slots = [i for v in spec["vocabs"].values() for i in v["slots"]]
    assert len(set(slots)) == len(slots)
    assert all(0 <= i < OBS_DIM for i in slots)
