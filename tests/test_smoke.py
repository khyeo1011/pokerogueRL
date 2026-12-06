"""End-to-end smoke test: the Gymnasium env and the training entry point, on the fake bridge."""

import csv
import json
import subprocess
import sys

import fake_bridge
import pytest
from gymnasium.utils.env_checker import check_env
from sb3_contrib import MaskablePPO

from pokerogue_rl.env import PokeRogueEnv
from pokerogue_rl.network import MoveAwarePolicy, ObsEmbedding


@pytest.fixture(scope="module")
def bridge_port():
    server, port = fake_bridge.start()
    yield port
    server.shutdown()


def train(port: int, runs_dir, *args: str):
    """Run the training entry point on one env, small updates. Returns the run dir."""
    subprocess.run(
        [sys.executable, "-m", "pokerogue_rl.train", "--num-envs", "1", "--base-port", str(port),
         "--runs-dir", str(runs_dir), "--n-steps", "32", "--batch-size", "32", *args],
        check=True,
    )
    [run_dir] = runs_dir.iterdir()
    return run_dir


@pytest.fixture(scope="module")
def run_dir(bridge_port, tmp_path_factory):
    return train(bridge_port, tmp_path_factory.mktemp("runs"), "--timesteps", "128",
                 "--checkpoint-every", "64", "--seed", "3")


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


def test_stride_and_seed_in_info(bridge_port):
    env = PokeRogueEnv(port=bridge_port, stride=4)
    _, info = env.reset(seed=5)
    assert info["seed"] == "train-5"
    assert env.step(0)[4]["seed"] == "train-5"
    assert env.reset()[1]["seed"] == "train-9"
    env.close()


def test_train_writes_model_checkpoints_and_logs(run_dir):
    assert (run_dir / "model.zip").exists()
    assert sorted(p.name for p in (run_dir / "checkpoints").iterdir()) == [
        "model_128_steps.zip", "model_64_steps.zip"]
    assert list(run_dir.glob("tb_*/events.out.tfevents.*"))
    args = json.loads((run_dir / "args.json").read_text())
    assert args["seed"] == 3 and args["n_steps"] == 32 and args["gamma"] == 0.999
    with (run_dir / "episodes.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert rows and list(rows[0]) == ["timestep", "env", "seed", "waves_cleared", "outcome", "reason"]
    # One env with seed 3 plays train-3, train-4, ...
    assert [r["seed"] for r in rows[:2]] == ["train-3", "train-4"]


def test_resume_keeps_the_timestep_count(bridge_port, run_dir, tmp_path):
    resumed = train(bridge_port, tmp_path, "--resume", str(run_dir / "model.zip"), "--timesteps", "64",
                    "--lr", "1e-4", "--target-kl", "0.02")
    model = MaskablePPO.load(resumed / "model.zip")
    assert model.num_timesteps == 192
    assert model.learning_rate == 1e-4 and model.target_kl == 0.02 and model.n_steps == 32
    args = json.loads((resumed / "args.json").read_text())
    assert args["resume"] == str(run_dir / "model.zip") and args["target_kl"] == 0.02


def test_saved_policy_never_picks_a_masked_action(bridge_port, run_dir):
    """The fake bridge allows 4 of the 272 actions: an unmasked policy would pick others."""
    model = MaskablePPO.load(run_dir / "model.zip")
    assert isinstance(model.policy.features_extractor, ObsEmbedding)
    env = PokeRogueEnv(port=bridge_port)
    obs, _ = env.reset(seed=0)
    for deterministic in (True, False):
        for _ in range(100):
            mask = env.action_masks()
            action, _ = model.predict(obs, action_masks=mask, deterministic=deterministic)
            assert mask[action]
            obs, _, terminated, truncated, _ = env.step(action)
            if terminated or truncated:
                obs, _ = env.reset()
    env.close()


def test_move_head_trains_saves_and_loads(bridge_port, tmp_path):
    run = train(bridge_port, tmp_path, "--timesteps", "64", "--move-head")
    model = MaskablePPO.load(run / "model.zip")
    assert isinstance(model.policy, MoveAwarePolicy)
    assert json.loads((run / "args.json").read_text())["move_head"] is True
    env = PokeRogueEnv(port=bridge_port)
    obs, _ = env.reset(seed=0)
    mask = env.action_masks()
    assert mask[model.predict(obs, action_masks=mask, deterministic=True)[0]]
    env.close()
