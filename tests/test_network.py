"""The features extractor: ID slots go through their vocabulary's table, other values pass through. The move-aware
head: each move slot is scored from the move in it."""

import numpy as np
import pytest
import torch
from gymnasium import spaces
from torch import nn

from pokerogue_rl.env import N_ACTIONS, OBS_DIM
from pokerogue_rl.network import (
    ENEMY_START,
    ENEMY_TYPES,
    ENEMY_WIDTH,
    FIELD_SLOT_1,
    MAX_MOVES,
    MOVE_ACTIONS,
    MOVE_TYPE,
    MOVE_VALUES,
    MOVE_WIDTH,
    OWN_ATK,
    OWN_MOVES,
    OWN_SPATK,
    OWN_TYPES,
    OWN_WIDTH,
    PARTY_START,
    TYPE_SLOTS,
    MoveAwareEmbedding,
    MoveAwarePolicy,
    ObsEmbedding,
    load_spec,
    policy_kwargs,
)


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


def move_policy() -> MoveAwarePolicy:
    return MoveAwarePolicy(
        spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32), spaces.Discrete(N_ACTIONS), lambda _: 1e-4,
        **policy_kwargs(move_head=True),
    )


def test_move_offsets_match_the_spec():
    vocabs = load_spec()["vocabs"]
    ids = {i for v in vocabs.values() for i in v["slots"]}
    for p in range(6):
        start = PARTY_START + OWN_WIDTH * p
        assert start in vocabs["species"]["slots"]
        assert all(start + OWN_TYPES + j in vocabs["type"]["slots"] for j in range(TYPE_SLOTS))
        assert all(start + OWN_MOVES + MOVE_WIDTH * k in vocabs["move"]["slots"] for k in range(MAX_MOVES))
        assert all(start + OWN_MOVES + MOVE_WIDTH * k + MOVE_TYPE in vocabs["type"]["slots"] for k in range(MAX_MOVES))
        assert start + OWN_ATK not in ids and start + OWN_SPATK not in ids
    for e in range(2):
        start = ENEMY_START + ENEMY_WIDTH * e
        assert start in vocabs["species"]["slots"]
        assert all(start + ENEMY_TYPES + j in vocabs["type"]["slots"] for j in range(TYPE_SLOTS))


@pytest.mark.parametrize("move_id", [True, False])
@pytest.mark.parametrize("field_slot", [0, 1])
def test_head_features_read_the_pokemon_choosing(field_slot, move_id):
    net = MoveAwareEmbedding(spaces.Box(-np.inf, np.inf, (OBS_DIM,), np.float32), load_spec(), move_id=move_id)
    obs = torch.zeros(1, OBS_DIM)
    moves = {0: [11, 22, 0, 0], 1: [33, 44, 55, 0]}
    move_types = {0: [2, 4, 0, 0], 1: [6, 8, 10, 0]}  # id + 1
    types = {0: [3, 0, 0], 1: [5, 7, 0]}  # id + 1
    values = torch.arange(1, len(MOVE_VALUES) + 1) / 10
    for p, slots in moves.items():
        start = PARTY_START + OWN_WIDTH * p
        for k, move in enumerate(slots):
            col = start + OWN_MOVES + MOVE_WIDTH * k
            obs[0, col], obs[0, col + MOVE_TYPE] = move, move_types[p][k]
            if move:
                obs[0, [col + v for v in MOVE_VALUES]] = values + p
        obs[0, start + OWN_TYPES : start + OWN_TYPES + TYPE_SLOTS] = torch.tensor(types[p])
        obs[0, start + OWN_ATK], obs[0, start + OWN_SPATK] = 0.1 + p, 0.2 + p
    obs[0, ENEMY_START + ENEMY_TYPES] = 10
    obs[0, FIELD_SLOT_1] = field_slot
    features = net(obs)[0]
    block = features[-net.head_features : -net.context_dim].view(MAX_MOVES, net.move_dim)
    n = net.n_types - 1
    embedded = net.move_table.embedding_dim if move_id else 0
    assert torch.equal(block[:, :embedded], net.move_table(torch.tensor(moves[field_slot]))[:, :embedded])
    one_hot = block[:, embedded : embedded + n]
    assert [row.nonzero().flatten().tolist() for row in one_hot] == [[t - 1] if t else [] for t in move_types[field_slot]]
    expected = torch.stack([values + field_slot if m else torch.zeros_like(values) for m in moves[field_slot]])
    assert torch.equal(block[:, embedded + n :], expected)
    context = features[-net.context_dim :]
    own, foe0, foe1, stats = context[:n], context[n : 2 * n], context[2 * n : 3 * n], context[3 * n :]
    assert own.nonzero().flatten().tolist() == [t - 1 for t in types[field_slot] if t]
    assert foe0.nonzero().flatten().tolist() == [9] and not foe1.any()
    assert torch.allclose(stats, torch.tensor([0.1, 0.2]) + field_slot)


def test_a_move_score_follows_its_move_to_its_plain_and_tera_actions():
    head = move_policy().action_net
    nn.init.zeros_(head.base.weight)
    nn.init.zeros_(head.base.bias)
    h = torch.zeros(1, head.latent_dim)
    moves = torch.randn(1, MAX_MOVES, head.move_dim)
    context = torch.randn(1, head.context_dim)
    order = [2, 0, 3, 1]
    with torch.no_grad():
        logits = head(torch.cat([h, moves.flatten(1), context], 1))[0]
        shuffled = head(torch.cat([h, moves[:, order].flatten(1), context], 1))[0]
    assert torch.allclose(shuffled[:MAX_MOVES], logits[order])
    assert torch.equal(logits[MAX_MOVES:MOVE_ACTIONS], logits[:MAX_MOVES])
    assert not logits[MOVE_ACTIONS:].any()


def test_the_optimizer_trains_the_move_head():
    policy = move_policy()
    trained = {id(p) for group in policy.optimizer.param_groups for p in group["params"]}
    assert all(id(p) in trained for p in policy.action_net.parameters())


def test_the_latent_does_not_rank_the_moves():
    """Only the move and the matchup order the four moves; the latent shifts them all together."""
    head = move_policy().action_net
    moves, context = torch.randn(1, MAX_MOVES, head.move_dim), torch.randn(1, head.context_dim)
    with torch.no_grad():
        a, b = (head(torch.cat([torch.randn(1, head.latent_dim), moves.flatten(1), context], 1))[0] for _ in range(2))
    for block in (slice(0, MAX_MOVES), slice(MAX_MOVES, MOVE_ACTIONS)):
        diff = a[block] - b[block]
        assert torch.allclose(diff, diff[0].expand(MAX_MOVES), atol=1e-6)
    assert not torch.allclose(a[MOVE_ACTIONS:], b[MOVE_ACTIONS:])
