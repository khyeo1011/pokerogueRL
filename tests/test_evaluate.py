"""The evaluation script: each eval seed played once, the summary, and the CLI, on the fake bridge."""

import csv
import subprocess
import sys

import fake_bridge
import pytest
import torch
from sb3_contrib import MaskablePPO
from stable_baselines3.common.vec_env import DummyVecEnv

from pokerogue_rl.env import N_ACTIONS, PokeRogueEnv
from pokerogue_rl.evaluate import play, progress, summary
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


def test_play_samples_reproducibly_with_a_seed(bridge_port, model_path):
    model = MaskablePPO.load(model_path)
    envs = DummyVecEnv([lambda: PokeRogueEnv(port=bridge_port, stride=2, prefix="eval")] * 2)
    rows = play(model, envs, 20, sample_seed=0)
    assert [r["seed"] for r in rows] == [f"eval-{i}" for i in range(20)]
    assert play(model, envs, 20, sample_seed=0) == rows
    assert play(model, envs, 20, sample_seed=1) != rows
    assert play(model, envs, 20) != rows
    envs.close()
    # Each run samples from its own stream: one env playing all 20 seeds in turn plays them the same way.
    one = DummyVecEnv([lambda: PokeRogueEnv(port=bridge_port, stride=1, prefix="eval")])
    assert play(model, one, 20, sample_seed=0) == rows
    one.close()


def test_play_temperature_scales_the_logits(bridge_port, model_path):
    model = MaskablePPO.load(model_path)
    # The untrained policy ties its legal actions exactly; give them distinct logits, action 0 the highest.
    with torch.no_grad():
        model.policy.action_net.bias.copy_(-torch.arange(N_ACTIONS, dtype=torch.float32))
    envs = DummyVecEnv([lambda: PokeRogueEnv(port=bridge_port, stride=2, prefix="eval")] * 2)
    rows = play(model, envs, 20, sample_seed=0)
    assert play(model, envs, 20, sample_seed=0, temperature=1.0) == rows
    assert play(model, envs, 20, sample_seed=0, temperature=0.5) != rows
    # Near 0 the sampled action is the argmax.
    assert play(model, envs, 20, sample_seed=0, temperature=1e-6) == play(model, envs, 20)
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


def test_progress_reports_the_first_model_that_won():
    def rows(*runs):
        return [{"seed": f"eval-{i}", "wave": w, "outcome": o} for i, (w, o) in enumerate(runs)]

    baseline = {"eval-0": 10, "eval-1": 20}
    lines = progress([
        ("a.zip", 100, rows((5, "defeat"), (7, "defeat"))),
        ("b.zip", 200, rows((200, "victory"), (8, "defeat"))),
        ("c.zip", 300, rows((200, "victory"), (200, "victory"))),
    ], baseline)
    assert len(lines) == 5
    assert lines[1].split()[:5] == ["100", "6.00", "±", "1.96", "0"]
    assert lines[2].split()[4] == "1" and lines[2].endswith("b.zip")
    assert lines[-1] == "first model with a win: b.zip (200 steps), 1 of 2 runs won"
    assert progress([("a.zip", 100, rows((5, "defeat"), (7, "defeat")))], baseline)[-1] == "no model won a run"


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
    subprocess.run(
        [sys.executable, "-m", "pokerogue_rl.evaluate", str(model_path), "--num-envs", "1",
         "--base-port", str(bridge_port), "--episodes", "3", "--baseline", str(baseline), "--stochastic"],
        check=True, capture_output=True, text=True,
    )
    assert model_path.with_name("model_eval-3-stochastic.csv").exists()
    subprocess.run(
        [sys.executable, "-m", "pokerogue_rl.evaluate", str(model_path), "--num-envs", "1",
         "--base-port", str(bridge_port), "--episodes", "3", "--baseline", str(baseline), "--stochastic",
         "--temperature", "0.5"],
        check=True, capture_output=True, text=True,
    )
    assert model_path.with_name("model_eval-3-stochastic-t0.5.csv").exists()


def test_cli_scores_models_in_order_of_steps(bridge_port, model_path, tmp_path):
    later = tmp_path / "later.zip"
    model = MaskablePPO.load(model_path)
    model.num_timesteps = 500
    model.save(later)
    baseline = tmp_path / "waves.csv"
    baseline.write_text("seed,wave\neval-0,3\neval-1,4\n")
    out = subprocess.run(
        [sys.executable, "-m", "pokerogue_rl.evaluate", str(later), str(model_path), "--num-envs", "1",
         "--base-port", str(bridge_port), "--episodes", "2", "--baseline", str(baseline)],
        check=True, capture_output=True, text=True,
    ).stdout
    assert out.index(f"{model_path} (0 steps)") < out.index(f"{later} (500 steps)")
    table = out[out.index("     steps"):].splitlines()
    assert [line.split()[0] for line in table[1:3]] == ["0", "500"]
    assert table[-1] == "no model won a run"
    assert (tmp_path / "later_eval-2.csv").exists() and model_path.with_name("model_eval-2.csv").exists()
