"""Features extractor: embeds the observation's ID slots by vocabulary and passes the rest through.

The ID slots and vocabulary sizes come from obs_spec.json, which bridge/test/encoding.test.ts writes
from bridge/encoding.ts (scripts/test_bridge.sh encoding -u rewrites it). An ID slot holds id + 1, or 0
for none or unknown, which embeds to zeros. All slots of one vocabulary share one table.
"""

import json
from pathlib import Path

import gymnasium as gym
import torch
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor
from torch import nn

SPEC_PATH = Path(__file__).with_name("obs_spec.json")

EMBED_DIMS = {"species": 32, "move": 32, "item": 16, "ability": 16, "itemArg": 16}
DEFAULT_EMBED_DIM = 8


def load_spec() -> dict:
    return json.loads(SPEC_PATH.read_text())


class ObsEmbedding(BaseFeaturesExtractor):
    """`spec` is passed in (not read here) so that a saved model keeps the spec it was trained with."""

    def __init__(self, observation_space: gym.spaces.Box, spec: dict):
        obs_dim = observation_space.shape[0]
        if spec["obs_dim"] != obs_dim:
            raise ValueError(f"spec is for {spec['obs_dim']} values, observations have {obs_dim}")
        vocabs = spec["vocabs"]
        id_slots = {i for v in vocabs.values() for i in v["slots"]}
        floats = [i for i in range(obs_dim) if i not in id_slots]
        dims = {name: EMBED_DIMS.get(name, DEFAULT_EMBED_DIM) for name in vocabs}
        super().__init__(
            observation_space,
            len(floats) + sum(len(v["slots"]) * dims[name] for name, v in vocabs.items()),
        )
        self.register_buffer("floats", torch.tensor(floats))
        for name, v in vocabs.items():
            self.register_buffer(f"slots_{name}", torch.tensor(v["slots"]))
        # A list, not a ModuleDict: "type" is taken by nn.Module.type().
        self.vocabs = list(vocabs)
        self.embeddings = nn.ModuleList(
            nn.Embedding(v["size"], dims[name], padding_idx=0) for name, v in vocabs.items()
        )

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        parts = [obs[:, self.floats]]
        for name, table in zip(self.vocabs, self.embeddings):
            ids = obs[:, getattr(self, f"slots_{name}")].long()
            parts.append(table(ids).flatten(1))
        return torch.cat(parts, dim=1)


def policy_kwargs() -> dict:
    """MaskablePPO policy_kwargs: the embedding extractor, then 2x256 policy and value MLPs."""
    return {
        "features_extractor_class": ObsEmbedding,
        "features_extractor_kwargs": {"spec": load_spec()},
        "net_arch": {"pi": [256, 256], "vf": [256, 256]},
    }
