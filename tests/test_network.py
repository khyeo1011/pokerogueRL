"""The features extractor: ID slots go through their vocabulary's table, other values pass through."""

import numpy as np
import pytest
import torch
from gymnasium import spaces

from pokerogue_rl.env import OBS_DIM
from pokerogue_rl.network import ObsEmbedding, load_spec


def extractor(obs_dim: int = OBS_DIM) -> ObsEmbedding:
    return ObsEmbedding(spaces.Box(-np.inf, np.inf, (obs_dim,), np.float32), load_spec())


def test_empty_slots_embed_to_zeros():
    net = extractor()
    out = net(torch.zeros(1, OBS_DIM))
    assert out.shape == (1, net.features_dim)
    assert not out.any()


def test_slots_of_a_vocabulary_share_a_table():
    first, second = load_spec()["vocabs"]["species"]["slots"][:2]
    obs = torch.zeros(2, OBS_DIM)
    obs[0, first] = 5
    obs[1, second] = 5
    out = extractor()(obs)
    assert out[0].any()
    assert not torch.equal(out[0], out[1])
    assert torch.equal(out[0].sort().values, out[1].sort().values)


def test_other_values_pass_through():
    ids = {i for v in load_spec()["vocabs"].values() for i in v["slots"]}
    index = next(i for i in range(OBS_DIM) if i not in ids)
    obs = torch.zeros(1, OBS_DIM)
    obs[0, index] = 0.75
    assert extractor()(obs)[0].tolist().count(0.75) == 1


def test_rejects_a_spec_for_another_size():
    with pytest.raises(ValueError, match="spec is for"):
        extractor(OBS_DIM + 1)
