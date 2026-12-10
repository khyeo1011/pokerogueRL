"""Features extractor: embeds the observation's ID slots by vocabulary and passes the rest through.

The ID slots and vocabulary sizes come from obs_spec.json, which bridge/test/encoding.test.ts writes
from bridge/encoding.ts (scripts/test_bridge.sh encoding -u rewrites it). An ID slot holds id + 1, or 0
for none or unknown, which embeds to zeros. All slots of one vocabulary share one table.

MoveAwarePolicy (train.py --move-head) scores each move slot from the move in it: see MoveAwareHead.
"""

import json
from functools import partial
from pathlib import Path

import gymnasium as gym
import numpy as np
import torch
from sb3_contrib.common.maskable.policies import MaskableActorCriticPolicy
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor, MlpExtractor
from torch import nn

from pokerogue_rl.env import OBS_DIM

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


# Where the acting Pokémon's moves and the matchup are, in bridge/encoding.ts's layout (tests/test_network.py
# checks them against obs_spec.json). At a `command` decision the stage block starts with the one-hot of the
# field slot choosing, and that Pokémon is party slot `fieldIndex`: the game swaps a Pokémon switched in into
# its field slot (SwitchSummonPhase). Each move is (ID, PP left / max PP, max PP / 64, type ID, category one-hot,
# has a fixed power, power / 100, can miss, accuracy / 100).
FIELD_SLOT_1 = 15
PARTY_START = 716
OWN_WIDTH = 224
OWN_TYPES = 16
OWN_ATK, OWN_SPATK = 21, 23
OWN_MOVES = 46
MOVE_WIDTH = 11
MOVE_TYPE = 3
# The values after the ID that pass through: all but the type.
MOVE_VALUES = [k for k in range(1, MOVE_WIDTH) if k != MOVE_TYPE]
MAX_MOVES = 4
ENEMY_START = 2256
ENEMY_WIDTH = 207
ENEMY_TYPES = 9
TYPE_SLOTS = 3
# Actions 0-3 use move slot 0-3, 4-7 the same with tera (ACTION_BLOCKS in bridge/encoding.ts).
MOVE_ACTIONS = 2 * MAX_MOVES


class MoveAwareEmbedding(ObsEmbedding):
    """ObsEmbedding, then what MoveAwareHead scores the acting Pokémon's moves from: per move slot its move
    embedding, its type (one-hot) and its other values (PP, category, power, accuracy); then the matchup, once:
    the types of the Pokémon choosing and of each foe on the field (multi-hot), and its Atk and SpA.

    Outside a `command` decision these hold whatever party slot 0 or 1 has; the move actions are masked there,
    so nothing reads them.

    With `move_id=False` the scorer gets a move's values but not its embedding, so it can't tell two moves
    with the same type, category, power and accuracy apart, nor learn one move's own effects. On logged
    wave-8 states it picked the best move more often on unseen seeds that way (94% vs 92%).
    """

    def __init__(self, observation_space: gym.spaces.Box, spec: dict, move_id: bool = True):
        if spec["obs_dim"] != OBS_DIM:
            raise ValueError(f"the move offsets are for OBS_DIM {OBS_DIM}, this spec is for {spec['obs_dim']}")
        super().__init__(observation_space, spec)
        self.move_table = self.embeddings[self.vocabs.index("move")]
        self.n_types = spec["vocabs"]["type"]["size"]
        self.move_id = move_id
        self.move_dim = self.move_table.embedding_dim * move_id + (self.n_types - 1) + len(MOVE_VALUES)
        own = [PARTY_START + OWN_WIDTH * p for p in range(2)]
        self.register_buffer("move_cols", torch.tensor([[o + OWN_MOVES + MOVE_WIDTH * k for k in range(MAX_MOVES)] for o in own]))
        self.register_buffer("own_type_cols", torch.tensor([[o + OWN_TYPES + j for j in range(TYPE_SLOTS)] for o in own]))
        self.register_buffer("stat_cols", torch.tensor([[o + OWN_ATK, o + OWN_SPATK] for o in own]))
        foes = [ENEMY_START + ENEMY_WIDTH * e + ENEMY_TYPES + j for e in range(2) for j in range(TYPE_SLOTS)]
        self.register_buffer("foe_type_cols", torch.tensor(foes))
        # Type IDs hold id + 1 (0: none), and the none column is dropped: 3 x (n_types - 1), then 2 stats.
        self.context_dim = 3 * (self.n_types - 1) + 2
        self.head_features = MAX_MOVES * self.move_dim + self.context_dim
        self._features_dim += self.head_features

    def _types(self, ids: torch.Tensor) -> torch.Tensor:
        """Multi-hot of (batch, ..., TYPE_SLOTS) type ID slots, without the none column."""
        return nn.functional.one_hot(ids.long(), self.n_types).sum(-2)[..., 1:].float()

    def forward(self, obs: torch.Tensor) -> torch.Tensor:
        slot = (obs[:, FIELD_SLOT_1] > 0.5).long()
        cols = self.move_cols[slot]
        moves = torch.cat(
            [self.move_table(obs.gather(1, cols).long())] * self.move_id
            + [self._types(obs.gather(1, cols + MOVE_TYPE)[..., None])]
            + [obs.gather(1, cols + k)[..., None] for k in MOVE_VALUES],
            dim=2,
        )
        foes = obs[:, self.foe_type_cols].view(-1, 2, TYPE_SLOTS)
        context = torch.cat(
            [self._types(obs.gather(1, self.own_type_cols[slot])[:, None]).squeeze(1), self._types(foes).flatten(1),
             obs.gather(1, self.stat_cols[slot])],
            dim=1,
        )
        return torch.cat([super().forward(obs), moves.flatten(1), context], dim=1)


class MoveAwareMlpExtractor(nn.Module):
    """SB3's MlpExtractor on all the features, with the last `head_features` of them (MoveAwareEmbedding's
    moves and matchup) appended to the policy latent for MoveAwareHead."""

    def __init__(self, feature_dim: int, net_arch: dict, activation_fn: type[nn.Module], device, head_features: int):
        super().__init__()
        self.mlp = MlpExtractor(feature_dim, net_arch, activation_fn, device)
        self.head_features = head_features
        self.latent_dim_pi = self.mlp.latent_dim_pi + head_features
        self.latent_dim_vf = self.mlp.latent_dim_vf

    def forward(self, features: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        return self.forward_actor(features), self.forward_critic(features)

    def forward_actor(self, features: torch.Tensor) -> torch.Tensor:
        return torch.cat([self.mlp.forward_actor(features), features[:, -self.head_features:]], dim=1)

    def forward_critic(self, features: torch.Tensor) -> torch.Tensor:
        return self.mlp.forward_critic(features)


class MoveAwareHead(nn.Module):
    """Action logits: a linear map of the policy latent, as SB3's, except for the moves. The latent gives one
    logit for using a move and one for using it with tera, shared by the four slots, and each slot adds a
    score of the move in it, from that move's features and the matchup (one small MLP shared by the slots).
    So the latent decides whether to attack, and the move and the matchup which move.

    The plain head's logit i means "whatever is in slot i", which leaves the policy MLP to learn where each
    move is; the 1e-5 runs never did (notes/2026-12-05-rival-fight.md). Here a move's score follows it. The
    scorer doesn't see the policy latent: on logged wave-8 states, a scorer that did memorised the training
    states (73% best-move picks on unseen seeds), and one on the move and the matchup alone generalised (91%).
    With a latent logit per slot, as SB3's, the whole policy still memorised them (77%).
    """

    def __init__(self, latent_dim: int, move_dim: int, context_dim: int, n_actions: int, hidden: int = 128):
        super().__init__()
        self.latent_dim = latent_dim
        self.move_dim = move_dim
        self.context_dim = context_dim
        self.n_actions = n_actions
        self.base = nn.Linear(latent_dim, n_actions)
        self.score = nn.Sequential(
            nn.Linear(move_dim + context_dim, hidden), nn.ReLU(), nn.Linear(hidden, hidden), nn.ReLU(),
            nn.Linear(hidden, 1),
        )

    def forward(self, latent: torch.Tensor) -> torch.Tensor:
        h = latent[:, : self.latent_dim]
        moves = latent[:, self.latent_dim : -self.context_dim].view(-1, MAX_MOVES, self.move_dim)
        context = latent[:, -self.context_dim :]
        scores = self.score(torch.cat([moves, context[:, None].expand(-1, MAX_MOVES, -1)], dim=2)).squeeze(2)
        base = self.base(h)
        moves = torch.cat([base[:, :1] + scores, base[:, MAX_MOVES : MAX_MOVES + 1] + scores], dim=1)
        return torch.cat([moves, base[:, MOVE_ACTIONS:]], dim=1)


class MoveAwarePolicy(MaskableActorCriticPolicy):
    """MaskablePPO's policy with MoveAwareHead as the action net. Needs MoveAwareEmbedding as the extractor."""

    def _build_mlp_extractor(self) -> None:
        self.mlp_extractor = MoveAwareMlpExtractor(
            self.features_dim, self.net_arch, self.activation_fn, self.device, self.features_extractor.head_features
        )

    def _build(self, lr_schedule) -> None:
        super()._build(lr_schedule)
        self.action_net = MoveAwareHead(
            self.mlp_extractor.mlp.latent_dim_pi, self.features_extractor.move_dim,
            self.features_extractor.context_dim, int(self.action_space.n),
        )
        if self.ortho_init:
            # As SB3 does: small output layers, so the first policy is near uniform over the legal actions.
            self.action_net.base.apply(partial(self.init_weights, gain=0.01))
            self.action_net.score[:-1].apply(partial(self.init_weights, gain=np.sqrt(2)))
            self.action_net.score[-1].apply(partial(self.init_weights, gain=0.01))
        # super()._build made the optimizer before this action net existed.
        self.optimizer = self.optimizer_class(self.parameters(), lr=lr_schedule(1), **self.optimizer_kwargs)


def policy_kwargs(move_head: bool = False) -> dict:
    """MaskablePPO policy_kwargs: the embedding extractor, then 2x256 policy and value MLPs. With `move_head`,
    the extractor for MoveAwarePolicy."""
    return {
        "features_extractor_class": MoveAwareEmbedding if move_head else ObsEmbedding,
        "features_extractor_kwargs": {"spec": load_spec()},
        "net_arch": {"pi": [256, 256], "vf": [256, 256]},
    }
