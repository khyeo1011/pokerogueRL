"""The evaluation script: each eval seed played once, the summary, and the CLI, on the fake bridge."""

import csv
import subprocess
import sys

import fake_bridge
import pytest
from sb3_contrib import MaskablePPO
from stable_baselines3.common.vec_env import DummyVecEnv

from pokerogue_rl.env import PokeRogueEnv
from pokerogue_rl.evaluate import play, summary
from pokerogue_rl.network import policy_kwargs


@pytest.fixture(scope="module")
def bridge_port():
    server, port = fake_bridge.start()
    yield port
    server.shutdown()


@pytest.fixture(scope="module")
def model_path(bridge_port, tmp_path_factory):
    """An untrained model: evaluation only needs a policy."""
    env = PokeRogueEnv(port=bridge_port)
    path = tmp_path_factory.mktemp("model") / "model.zip"
    MaskablePPO("MlpPolicy", env, policy_kwargs=policy_kwargs(), seed=0).save(path)
    env.close()
    return path


def test_play_covers_each_seed_once_and_is_deterministic(bridge_port, model_path):
    model = MaskablePPO.load(model_path)
    # 5 seeds on 2 envs: env 0 plays eval-0, 2, 4 (and 6, dropped), env 1 eval-1, 3 (and 5, dropped).
    envs = DummyVecEnv([lambda: PokeRogueEnv(port=bridge_port, stride=2, prefix="eval")] * 2)
    rows = play(model, envs, 5)
    assert [r["seed"] for r in rows] == [f"eval-{i}" for i in range(5)]
    assert all(r["outcome"] in ("defeat", "truncated") and r["wave"] >= 1 for r in rows)
    # The fake bridge's episodes depend only on the actions: a deterministic policy replays them.
    assert play(model, envs, 5) == rows
    envs.close()


def test_play_waits_for_a_slow_env(bridge_port, model_path):
    """An env ahead of the others plays past its share: those runs must not stand in for a missing seed."""
    model = MaskablePPO.load(model_path)
    fast, fast_port = fake_bridge.start()
    fast.episode_len = 5
    envs = DummyVecEnv([lambda: PokeRogueEnv(port=fast_port, stride=2, prefix="eval"),
                        lambda: PokeRogueEnv(port=bridge_port, stride=2, prefix="eval")])
    # By the time env 1 finishes eval-1, env 0 has finished eval-0, 2, 4 and 6.
    assert [r["seed"] for r in play(model, envs, 5)] == [f"eval-{i}" for i in range(5)]
    envs.close()
    fast.shutdown()


def test_summary_compares_per_seed_with_greedy():
    rows = [
        {"seed": "eval-0", "wave": 10, "waves_cleared": 9, "outcome": "defeat", "reason": None},
        {"seed": "eval-1", "wave": 5, "waves_cleared": 4, "outcome": "defeat", "reason": None},
        {"seed": "eval-2", "wave": 21, "waves_cleared": 20, "outcome": "truncated", "reason": "noProgress"},
    ]
    lines = summary(rows, {"eval-0": 8, "eval-1": 5, "eval-2": 30, "eval-3": 99})
    assert lines[0] == "eval-0 .. eval-2: {'defeat': 2, 'truncated (noProgress)': 1}"
    assert lines[1].startswith("agent:  mean wave 12.00 ± ") and "best 21 (eval-2); mean waves cleared 11.00" in lines[1]
    assert lines[2] == "greedy: mean wave 14.33 on the same 3 seeds"
    assert lines[3].startswith("agent - greedy: -2.33 ± ")
    assert lines[3].endswith("agent ahead on 1 seeds, level on 1, behind on 1")


def test_cli_writes_a_row_per_seed(bridge_port, model_path, tmp_path):
    baseline = tmp_path / "waves.csv"
    baseline.write_text("seed,wave\neval-0,3\neval-1,4\neval-2,5\n")
    out = subprocess.run(
        [sys.executable, "-m", "pokerogue_rl.evaluate", str(model_path), "--num-envs", "1",
         "--base-port", str(bridge_port), "--episodes", "3", "--baseline", str(baseline)],
        check=True, capture_output=True, text=True,
    ).stdout
    with model_path.with_name("model_eval-3.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert [r["seed"] for r in rows] == ["eval-0", "eval-1", "eval-2"]
    assert "greedy: mean wave 4.00 on the same 3 seeds" in out
