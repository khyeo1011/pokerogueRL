"""Read fields out of the encoded observation (bridge/encoding.ts layout) and name IDs from pokerogue's enums."""

import re
from pathlib import Path

import numpy as np

ENUMS = Path(__file__).resolve().parents[2] / "pokerogue/src/enums"


def ts_enum(name: str) -> dict[int, str]:
    """value -> name of a TypeScript enum with implicit and explicit numeric values."""
    text = (ENUMS / name).read_text()
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//.*", "", text)
    body = text[text.index("{") + 1 : text.rindex("}")]
    out, v = {}, -1
    for entry in body.split(","):
        entry = entry.strip()
        if not entry:
            continue
        m = re.fullmatch(r"(\w+)\s*(?:=\s*(-?\d+))?", entry)
        if m is None:
            continue
        v = int(m.group(2)) if m.group(2) is not None else v + 1
        out[v] = m.group(1)
    return out


SPECIES = ts_enum("species-id.ts")
MOVES = ts_enum("move-id.ts")
TYPES = ts_enum("pokemon-type.ts")
TRAINERS = ts_enum("trainer-type.ts")

PARTY0, OWN_W = 684, 192
ENEMY0, ENEMY_W = 2032, 175
TRAINER_FLAG, TRAINER_TYPE, TRAY0 = 1917, 1918, 1922
DOUBLE, TURN = 1840, 1841
ACTIONS = {**{i: f"move{i}" for i in range(4)}, **{i: f"tera{i - 4}" for i in range(4, 8)},
           **{i: f"target{i - 8}" for i in range(8, 12)}, **{i: f"switch{i - 12}" for i in range(12, 18)},
           **{i: f"ball{i - 18}" for i in range(18, 23)}, 23: "run"}


def idv(x: float) -> int | None:
    """An ID slot: id + 1, 0 for none."""
    return int(np.rint(x)) - 1 if x > 0 else None


def own(o: np.ndarray, p: int) -> dict | None:
    b = PARTY0 + OWN_W * p
    if o[b] <= 0:
        return None
    return {
        "species": idv(o[b]),
        "level": round(o[b + 4] * 100),
        "types": [idv(o[b + 16 + k]) for k in range(3) if o[b + 16 + k] > 0],
        "hp": float(o[b + 19]),
        "field": int(np.argmax(o[b + 43 : b + 46])) - 1,
        "moves": [idv(o[b + 46 + 3 * k]) for k in range(4) if o[b + 46 + 3 * k] > 0],
        "pp": [float(o[b + 47 + 3 * k]) for k in range(4) if o[b + 46 + 3 * k] > 0],
    }


def party(o: np.ndarray) -> list[dict]:
    return [q for p in range(6) if (q := own(o, p)) is not None]


def enemy(o: np.ndarray, e: int) -> dict | None:
    b = ENEMY0 + ENEMY_W * e
    if o[b] <= 0:
        return None
    return {
        "species": idv(o[b]),
        "level": round(o[b + 4] * 100),
        "types": [idv(o[b + 9 + k]) for k in range(3) if o[b + 9 + k] > 0],
        "hp": float(o[b + 14]),
        "boss": round(o[b + 15] * 5),
        "moves": [idv(o[b + 86 + 3 * k]) for k in range(4) if o[b + 85 + 3 * k] > 0],
    }


def tray(o: np.ndarray) -> list[dict]:
    out = []
    for k in range(6):
        b = TRAY0 + 5 * k
        if o[b] > 0:
            out.append({"species": idv(o[b + 2]), "fainted": bool(o[b + 3])})
    return out


def trainer(o: np.ndarray) -> str | None:
    return TRAINERS.get(idv(o[TRAINER_TYPE])) if o[TRAINER_FLAG] else None


def name(sp: int | None) -> str:
    return SPECIES.get(sp, str(sp)) if sp is not None else "?"


SRC = ENUMS.parent
TYPE_ID = {v: k for k, v in TYPES.items()}
MOVE_ID = {v: k for k, v in MOVES.items()}


def move_table() -> dict[int, tuple[int, str, int]]:
    """move id -> (type id, category, power) from data/moves/move.ts."""
    text = (SRC / "data/moves/move.ts").read_text()
    pat = r"new \w+Move\(MoveId\.(\w+), PokemonType\.(\w+), MoveCategory\.(\w+), (-?\d+)"
    out = {MOVE_ID[m]: (TYPE_ID[t], c, int(p)) for m, t, c, p in re.findall(pat, text) if m in MOVE_ID}
    for m, t in re.findall(r"new \w*StatusMove\(MoveId\.(\w+), PokemonType\.(\w+)", text):
        if m in MOVE_ID and MOVE_ID[m] not in out:
            out[MOVE_ID[m]] = (TYPE_ID[t], "STATUS", 0)
    return out


def type_chart() -> dict[tuple[int, int], float]:
    """(attack type, defending type) -> multiplier, from getTypeChartMultiplier in data/type.ts (default 1)."""
    lines = (SRC / "data/type.ts").read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("function getTypeChartMultiplier"))
    chart, defense, attacks = {}, None, []
    for line in lines[start:]:
        if line.startswith("}"):
            break
        if m := re.fullmatch(r" {4}case PokemonType\.(\w+):", line):
            defense = TYPE_ID[m.group(1)]
        elif m := re.fullmatch(r" {8}case PokemonType\.(\w+):", line):
            attacks.append(TYPE_ID[m.group(1)])
        elif m := re.fullmatch(r" {10}return ([\d.]+);", line):
            for a in attacks:
                chart[(a, defense)] = float(m.group(1))
            attacks = []
    return chart


MOVE_DATA = move_table()
CHART = type_chart()


def effectiveness(attack: int, defense: list[int]) -> float:
    out = 1.0
    for d in defense:
        out *= CHART.get((attack, d), 1.0)
    return out
