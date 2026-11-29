"""End-to-end smoke test: the Gymnasium env and the training entry point, on the fake bridge."""

import subprocess
import sys

import fake_bridge
import pytest
from gymnasium.utils.env_checker import check_env

from pokerogue_rl.env import PokeRogueEnv


@pytest.fixture(scope="module")
def bridge_port():
    server, port = fake_bridge.start()
    yield port
    server.shutdown()


def test_env_api(bridge_port):
    env = PokeRogueEnv(port=bridge_port)
    check_env(env, skip_render_check=True)
    env.close()


def test_masks_seeds_and_errors(bridge_port):
    env = PokeRogueEnv(port=bridge_port)
    with pytest.raises(RuntimeError, match="no run in progress"):
        env.step(0)
    env.reset(seed=5)
    assert env.action_masks().tolist() == fake_bridge.mask()
    assert env._run == 6
    _, _, terminated, _, info = env.step(3)
    assert terminated and info["outcome"] == "defeat"
    env.close()


def test_train_entrypoint(bridge_port, tmp_path):
    subprocess.run(
        [sys.executable, "-m", "pokerogue_rl.train", "--num-envs", "1", "--base-port", str(bridge_port),
         "--timesteps", "256", "--runs-dir", str(tmp_path)],
        check=True,
    )
    assert list(tmp_path.glob("*/model.zip"))
