"""Gymnasium environment backed by one bridge process (see bridge/server.ts).

Each episode is a run of the real game with a new random team, seeded "train-<n>": the
first reset takes n from its seed (or from the env's RNG), and each later reset adds `stride`.
N envs with stride N and seeds s, s+1, ..., s+N-1 never play the same run. `info` carries the
run's seed. `action_masks()` returns the legal actions of the last observation, for MaskablePPO.
"""

import json
import socket
import time

import gymnasium as gym
import numpy as np
from gymnasium import spaces

# Must match OBS_DIM and N_ACTIONS in bridge/server.ts and bridge/encoding.ts.
OBS_DIM = 2382
N_ACTIONS = 272


def connect(host: str, port: int, timeout: float) -> socket.socket:
    """Connect to a bridge, retrying until it listens (it takes a few seconds to boot)."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            return socket.create_connection((host, port))
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)


class PokeRogueEnv(gym.Env):
    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 7700,
        connect_timeout: float = 120.0,
        stride: int = 1,
    ):
        self.observation_space = spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
        self.action_space = spaces.Discrete(N_ACTIONS)
        self._sock = connect(host, port, connect_timeout)
        self._io = self._sock.makefile("rw")
        self._mask = np.zeros(N_ACTIONS, bool)
        self._stride = stride
        self._run: int | None = None
        self._seed: str | None = None

    def _call(self, msg: dict) -> dict:
        self._io.write(json.dumps(msg) + "\n")
        self._io.flush()
        resp = json.loads(self._io.readline())
        if "error" in resp:
            raise RuntimeError(f"bridge error: {resp['error']}")
        self._mask = np.asarray(resp["mask"], bool)
        return resp

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is not None:
            self._run = seed
        elif self._run is None:
            self._run = int(self.np_random.integers(2**31))
        self._seed = f"train-{self._run}"
        resp = self._call({"cmd": "reset", "seed": self._seed})
        self._run += self._stride
        return np.asarray(resp["obs"], np.float32), resp["info"] | {"seed": self._seed}

    def step(self, action):
        resp = self._call({"cmd": "step", "action": int(action)})
        obs = np.asarray(resp["obs"], np.float32)
        info = resp["info"] | {"seed": self._seed}
        return obs, resp["reward"], resp["terminated"], resp["truncated"], info

    def action_masks(self) -> np.ndarray:
        return self._mask

    def close(self):
        self._io.close()
        self._sock.close()
