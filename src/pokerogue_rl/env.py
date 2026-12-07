"""Gymnasium environment backed by one bridge process (see bridge/server.ts).

Each episode is a run of the real game with a new random team, seeded "<prefix>-<n>" ("train-<n>" by
default; evaluate.py plays "eval-<n>"): the first reset takes n from its seed (or from the env's RNG),
and each later reset adds `stride`.
N envs with stride N and seeds s, s+1, ..., s+N-1 never play the same run. `info` carries the
run's seed. `action_masks()` returns the legal actions of the last observation, for MaskablePPO.

A bridge that dies (the connection closes) or hangs (no answer within `step_timeout`) mid-episode
ends the episode as truncated, with reason "bridge_lost" or "bridge_timeout", the last observation
and reward 0. The next reset reconnects, retrying while the bridge restarts (scripts/start_server.sh
restarts it), for up to `connect_timeout`.

`restart_bridge()` restarts the bridge, for a fresh heap, and the episode in progress ends at the next
step as truncated with reason "bridge_restart". Envs step together, so a bridge restarting (~5 s) stalls
them all: train.py restarts every bridge at once, and the restarts overlap.
"""

import contextlib
import json
import logging
import socket
import time

import gymnasium as gym
import numpy as np
from gymnasium import spaces

# Must match OBS_DIM and N_ACTIONS in bridge/server.ts and bridge/encoding.ts.
OBS_DIM = 2606
N_ACTIONS = 272

log = logging.getLogger(__name__)


class BridgeLost(Exception):
    """The bridge closed the connection or didn't answer in time. `reason` goes in the episode's info."""

    def __init__(self, reason: str, detail: str):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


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
        step_timeout: float = 60.0,
        prefix: str = "train",
    ):
        self.observation_space = spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32)
        self.action_space = spaces.Discrete(N_ACTIONS)
        self._host = host
        self._port = port
        self._connect_timeout = connect_timeout
        # Longer than the driver's phaseTimeout (15 s, bridge/driver.ts), which truncates a stuck run itself.
        self._step_timeout = step_timeout
        self._sock: socket.socket | None = None
        self._connect(connect_timeout)
        self._restarted = False
        self._mask = np.zeros(N_ACTIONS, bool)
        self._stride = stride
        self._prefix = prefix
        self._run: int | None = None
        self._seed: str | None = None
        # The last observation and wave, for an episode cut short by a lost bridge.
        self._obs = np.zeros(OBS_DIM, np.float32)
        self._wave = 1

    def _connect(self, timeout: float) -> None:
        self._sock = connect(self._host, self._port, timeout)
        self._sock.settimeout(self._step_timeout)
        self._io = self._sock.makefile("rw")

    def _disconnect(self) -> None:
        if self._sock is not None:
            # Closing flushes what a failed write left in the buffer, which fails again.
            with contextlib.suppress(OSError):
                self._io.close()
            self._sock.close()
            self._sock = None

    def _request(self, msg: dict) -> dict:
        try:
            self._io.write(json.dumps(msg) + "\n")
            self._io.flush()
            line = self._io.readline()
        except TimeoutError:
            raise BridgeLost("bridge_timeout", f"no answer in {self._step_timeout} s") from None
        except OSError as e:
            raise BridgeLost("bridge_lost", str(e)) from None
        if not line.endswith("\n"):
            raise BridgeLost("bridge_lost", "connection closed")
        resp = json.loads(line)
        if "error" in resp:
            raise RuntimeError(f"bridge error: {resp['error']}")
        return resp

    def _call(self, msg: dict) -> dict:
        resp = self._request(msg)
        self._mask = np.asarray(resp["mask"], bool)
        self._obs = np.asarray(resp["obs"], np.float32)
        self._wave = resp["info"]["wave"]
        return resp

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is not None:
            self._run = seed
        elif self._run is None:
            self._run = int(self.np_random.integers(2**31))
        self._seed = f"{self._prefix}-{self._run}"
        # After a restart, a connection can still be accepted (and then reset) until the old bridge has
        # closed its listening socket.
        restarted, self._restarted = self._restarted, False
        deadline = time.monotonic() + self._connect_timeout
        while True:
            try:
                if self._sock is None:
                    self._connect(max(deadline - time.monotonic(), 0))
                resp = self._call({"cmd": "reset", "seed": self._seed})
                break
            except BridgeLost as e:
                self._disconnect()
                if time.monotonic() > deadline:
                    raise
                level = logging.INFO if restarted else logging.WARNING
                log.log(level, "bridge on port %d closed on reset of %s (%s), reconnecting", self._port, self._seed, e)
        self._run += self._stride
        return self._obs, resp["info"] | {"seed": self._seed}

    def step(self, action):
        if self._restarted:
            return self._truncated("bridge_restart")
        try:
            resp = self._call({"cmd": "step", "action": int(action)})
        except BridgeLost as e:
            self._disconnect()
            log.warning("bridge on port %d lost during %s (%s): episode truncated", self._port, self._seed, e)
            return self._truncated(e.reason)
        info = resp["info"] | {"seed": self._seed}
        return self._obs, resp["reward"], resp["terminated"], resp["truncated"], info

    def action_masks(self) -> np.ndarray:
        return self._mask

    def restart_bridge(self) -> None:
        """Restart the bridge now. The next step ends the episode in progress; the next reset reconnects."""
        log.info("restarting the bridge on port %d", self._port)
        if self._sock is not None:
            # The bridge answers, then exits.
            with contextlib.suppress(BridgeLost):
                self._request({"cmd": "restart"})
            self._disconnect()
        self._restarted = True

    def _truncated(self, reason: str):
        """The last step of an episode whose bridge was lost: the last observation, reward 0."""
        self._mask = np.zeros(N_ACTIONS, bool)
        info = {"wave": self._wave, "outcome": "truncated", "waves_cleared": self._wave - 1, "reason": reason}
        return self._obs, 0.0, False, True, info | {"seed": self._seed}

    def close(self):
        self._disconnect()
