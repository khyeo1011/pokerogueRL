"""MaskablePPO training over N parallel envs, one per bridge port (BASE_PORT .. BASE_PORT+N-1).

A run writes to runs/<timestamp>/: args.json, model.zip, checkpoints/, episodes.csv (one row per
finished episode) and TensorBoard logs (tb_*/). --resume starts a new run dir from a saved model,
keeping its timestep count; hyperparameters not given on the command line come from the model.
"""

import argparse
import csv
import json
from collections import deque
from datetime import datetime
from pathlib import Path

import numpy as np
from sb3_contrib import MaskablePPO
from stable_baselines3.common.callbacks import BaseCallback, CheckpointCallback
from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

from pokerogue_rl.env import PokeRogueEnv
from pokerogue_rl.network import MoveAwarePolicy, policy_kwargs

# Defaults for a new run. Runs are long and the reward is +1 per wave, hence the high gamma.
HYPERPARAMS = {
    "n_steps": 1024,
    "batch_size": 512,
    "learning_rate": 1e-5,  # notes/2026-12-02-ppo-sweep.md, notes/2026-12-03-lr-followup.md
    "gamma": 0.999,
    "ent_coef": 0.01,
    "target_kl": None,
}


def make_env(port: int, stride: int, step_timeout: float, prefix: str = "train"):
    return lambda: PokeRogueEnv(port=port, stride=stride, step_timeout=step_timeout, prefix=prefix)


class EpisodeLog(BaseCallback):
    """Writes a CSV row per finished episode and logs the rolling mean and the best of waves cleared."""

    FIELDS = ("timestep", "env", "seed", "waves_cleared", "outcome", "reason")

    def __init__(self, path: Path, window: int = 100):
        super().__init__()
        self.path = path
        self.recent: deque[int] = deque(maxlen=window)
        self.best = 0

    def _on_training_start(self) -> None:
        self.file = self.path.open("w", newline="")
        self.writer = csv.DictWriter(self.file, self.FIELDS, extrasaction="ignore")
        self.writer.writeheader()

    def _on_step(self) -> bool:
        for env, (done, info) in enumerate(zip(self.locals["dones"], self.locals["infos"])):
            if done:
                self.writer.writerow(info | {"timestep": self.num_timesteps, "env": env})
                self.file.flush()
                self.recent.append(info["waves_cleared"])
                self.best = max(self.best, info["waves_cleared"])
                self.logger.record("waves/mean_100", np.mean(self.recent))
                self.logger.record("waves/best", self.best)
        return True

    def _on_training_end(self) -> None:
        self.file.close()


class BridgeRestarts(BaseCallback):
    """Restarts every bridge at once, each time the envs have played `runs` runs each.

    A bridge's heap grows with the runs it plays. Envs step together, so a bridge restarting (~5 s)
    stalls all of them: restarting all at once makes the restarts overlap. Each env's episode in
    progress ends as truncated ("bridge_restart").
    """

    def __init__(self, runs: int):
        super().__init__()
        self.runs = runs
        self.episodes = 0

    def _on_step(self) -> bool:
        before = self.episodes // (self.runs * self.training_env.num_envs)
        self.episodes += int(np.sum(self.locals["dones"]))
        if self.episodes // (self.runs * self.training_env.num_envs) > before:
            self.training_env.env_method("restart_bridge")
        return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--num-envs", type=int, default=4)
    parser.add_argument("--base-port", type=int, default=7700)
    parser.add_argument("--timesteps", type=int, default=100_000, help="steps to train (on top of --resume's)")
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"))
    parser.add_argument("--seed", type=int, default=0, help="env i plays train-(seed+i), train-(seed+i+N), ...")
    parser.add_argument("--checkpoint-every", type=int, default=100_000, help="steps between checkpoints")
    parser.add_argument("--resume", type=Path, help="model.zip or checkpoint to continue from")
    parser.add_argument("--step-timeout", type=float, default=60.0,
                        help="seconds without an answer before a bridge counts as lost (above its 15 s phaseTimeout)")
    parser.add_argument("--bridge-runs", type=int, default=1000,
                        help="restart all bridges together after this many runs per env (0: never)")
    parser.add_argument("--n-steps", type=int, help=f"steps per env per update ({HYPERPARAMS['n_steps']})")
    parser.add_argument("--batch-size", type=int, help=f"({HYPERPARAMS['batch_size']})")
    parser.add_argument("--lr", dest="learning_rate", type=float, help=f"({HYPERPARAMS['learning_rate']})")
    parser.add_argument("--gamma", type=float, help=f"({HYPERPARAMS['gamma']})")
    parser.add_argument("--ent-coef", type=float, help=f"({HYPERPARAMS['ent_coef']})")
    parser.add_argument("--target-kl", type=float,
                        help="stop an update's epochs once the approximate KL passes 1.5x this (none)")
    parser.add_argument("--move-head", action="store_true",
                        help="score each move slot from the move in it (network.MoveAwareHead); a new run only")
    args = parser.parse_args()

    run_dir = args.runs_dir / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True)

    given = {k: getattr(args, k) for k in HYPERPARAMS if getattr(args, k) is not None}
    n = args.num_envs
    env = VecMonitor(SubprocVecEnv([make_env(args.base_port + i, n, args.step_timeout) for i in range(n)]))
    if args.resume:
        # load() seeds the envs from `seed`: their first resets get seed+i.
        model = MaskablePPO.load(args.resume, env=env, seed=args.seed, tensorboard_log=str(run_dir), **given)
    else:
        model = MaskablePPO(
            MoveAwarePolicy if args.move_head else "MlpPolicy",
            env,
            **(HYPERPARAMS | given),
            policy_kwargs=policy_kwargs(args.move_head),
            seed=args.seed,
            tensorboard_log=str(run_dir),
            verbose=1,
        )
    hyperparams = {k: getattr(model, k) for k in HYPERPARAMS}
    record = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()} | hyperparams
    (run_dir / "args.json").write_text(json.dumps(record, indent=2) + "\n")

    callbacks = [
        CheckpointCallback(max(args.checkpoint_every // n, 1), str(run_dir / "checkpoints"), "model"),
        EpisodeLog(run_dir / "episodes.csv"),
    ]
    if args.bridge_runs > 0:
        callbacks.append(BridgeRestarts(args.bridge_runs))
    model.learn(args.timesteps, callback=callbacks, tb_log_name="tb", reset_num_timesteps=not args.resume)
    model.save(run_dir / "model")
    env.close()
    print(f"saved {run_dir / 'model.zip'}")


if __name__ == "__main__":
    main()
