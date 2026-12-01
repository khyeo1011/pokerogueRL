"""Bridges that die, hang or restart: the env truncates or reconnects, and plays on once the bridge is back."""

import csv
import logging
import threading
import time

import fake_bridge
import numpy as np
import pytest
from test_smoke import train

from pokerogue_rl.env import PokeRogueEnv


def play_to_wave_2(env: PokeRogueEnv) -> np.ndarray:
    env.reset(seed=0)
    for _ in range(6):
        obs, *_ = env.step(1)
    return obs


def test_dead_bridge_truncates_the_episode_then_reconnects(caplog):
    server, port = fake_bridge.start()
    env = PokeRogueEnv(port=port, connect_timeout=10)
    last = play_to_wave_2(env)

    # The bridge dies: the connection closes and nothing listens until it restarts.
    server.fault = "die"
    server.shutdown()
    server.server_close()
    with caplog.at_level(logging.WARNING):
        obs, reward, terminated, truncated, info = env.step(1)
    assert truncated and not terminated and reward == 0
    np.testing.assert_array_equal(obs, last)
    assert info == {"wave": 2, "outcome": "truncated", "waves_cleared": 1, "reason": "bridge_lost", "seed": "train-0"}
    assert not env.action_masks().any()
    assert f"port {port} lost during train-0" in caplog.text

    restarted = []
    threading.Timer(1.0, lambda: restarted.append(fake_bridge.start(port)[0])).start()
    _, info = env.reset()
    assert restarted and info["seed"] == "train-1"
    assert env.step(0)[1] == 1.0
    env.close()
    restarted[0].shutdown()


def test_hung_bridge_times_out_then_reconnects():
    server, port = fake_bridge.start()
    env = PokeRogueEnv(port=port, step_timeout=0.5)
    play_to_wave_2(env)

    server.fault = "hang"
    _, reward, terminated, truncated, info = env.step(1)
    assert truncated and not terminated and reward == 0
    assert info["reason"] == "bridge_timeout" and info["waves_cleared"] == 1

    _, info = env.reset()
    assert info["seed"] == "train-1"
    assert env.step(0)[1] == 1.0
    env.close()
    server.shutdown()


def test_reset_gives_up_when_the_bridge_never_comes_back():
    server, port = fake_bridge.start()
    env = PokeRogueEnv(port=port, connect_timeout=1)
    play_to_wave_2(env)
    server.fault = "die"
    server.shutdown()
    server.server_close()
    assert env.step(1)[3]
    with pytest.raises(ConnectionRefusedError):
        env.reset()


def test_restart_bridge_restarts_it_and_truncates_the_episode():
    server, port = fake_bridge.start()
    env = PokeRogueEnv(port=port)
    last = play_to_wave_2(env)
    env.restart_bridge()
    assert server.restarts == 1
    obs, reward, terminated, truncated, info = env.step(0)
    assert truncated and not terminated and reward == 0
    np.testing.assert_array_equal(obs, last)
    assert info["reason"] == "bridge_restart" and info["waves_cleared"] == 1
    _, info = env.reset()
    assert info["seed"] == "train-1"
    assert env.step(0)[1] == 1.0
    assert server.restarts == 1
    env.close()
    server.shutdown()


def test_training_restarts_the_bridges_every_bridge_runs(tmp_path):
    server, port = fake_bridge.start()
    run_dir = train(port, tmp_path, "--timesteps", "128", "--bridge-runs", "2")
    with (run_dir / "episodes.csv").open() as f:
        reasons = [row["reason"] for row in csv.DictReader(f)]
    # Each restart ends one episode, which counts towards the next restart.
    assert server.restarts >= 3
    assert reasons.count("bridge_restart") in (server.restarts, server.restarts - 1)
    server.shutdown()


def test_a_connection_reset_before_the_request_reconnects():
    """A failed write leaves its bytes in the socket file's buffer, which closing it flushes again."""
    server, port = fake_bridge.start()
    server.fault = "rst"
    env = PokeRogueEnv(port=port, connect_timeout=10)
    time.sleep(0.2)
    _, info = env.reset(seed=0)
    assert info["seed"] == "train-0"
    assert env.step(0)[1] == 1.0
    env.close()
    server.shutdown()
