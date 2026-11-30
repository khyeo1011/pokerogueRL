"""A bridge that dies or hangs mid-episode truncates the episode, and the env plays on once it is back."""

import logging
import threading

import fake_bridge
import numpy as np
import pytest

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
