"""Where the throws in balls.py's outputs are: by wave, party size, the enemy's HP, and the decision's place in
its wave; and how often a throw catches (the party grows, or with a full party the wild battle ends: the catch
is released).

    uv run python analyze.py NAME=OUT.npz ...   (final waves are also paired against the first)
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "2026-12-05-rival-fight"))
import decode as d

BALLS = range(18, 23)


def load(path: str) -> dict:
    f = dict(np.load(path))
    obs = f["obs"]
    f["party"] = np.array([len(d.party(o)) for o in obs])
    f["hp"] = np.array([(e or {}).get("hp", 0.0) for e in (d.enemy(o, 0) for o in obs)])
    f["double"] = obs[:, d.DOUBLE] > 0
    f["thrown"] = np.isin(f["action"], list(BALLS))
    # The first ball-legal decision of each (run, wave): the first turn of the battle, in practice.
    key = f["run"] * 1000 + f["wave"]
    first = np.zeros(len(key), bool)
    first[np.unique(key, return_index=True)[1]] = True
    f["first"] = first
    ended = (f["next_wave"] > f["wave"]) | (f["next_wave"] == 0)
    f["caught"] = f["thrown"] & ((f["next_party"] > f["party"]) | ((f["party"] == 6) & ended & (f["next_wave"] > 0)))
    return f


def rate(f: dict, m: np.ndarray, runs: int) -> str:
    n, t = m.sum(), (f["thrown"] & m).sum()
    return f"{n:>6} {t / runs:>5.2f} {t / max(n, 1):>5.0%}"


def main() -> None:
    models = [(a.split("=", 1)[0], load(a.split("=", 1)[1])) for a in sys.argv[1:]]
    head = f"{'':>22}" + "".join(f"  {name:>18}" for name, _ in models)
    print("ball-legal decisions, throws per run, share thrown\n" + head)
    rows = [
        ("all", lambda f: np.ones(len(f["wave"]), bool)),
        ("waves 1-7", lambda f: f["wave"] <= 7),
        ("waves 9-10", lambda f: (f["wave"] >= 9) & (f["wave"] <= 10)),
        ("waves 11-20", lambda f: (f["wave"] >= 11) & (f["wave"] <= 20)),
        ("waves 21+", lambda f: f["wave"] >= 21),
        ("party has room", lambda f: f["party"] < 6),
        ("party full", lambda f: f["party"] == 6),
        ("room, waves 1-7", lambda f: (f["party"] < 6) & (f["wave"] <= 7)),
        ("full, waves 1-7", lambda f: (f["party"] == 6) & (f["wave"] <= 7)),
        ("full, waves 9+", lambda f: (f["party"] == 6) & (f["wave"] >= 9)),
        ("first decision of wave", lambda f: f["first"]),
        ("later decisions", lambda f: ~f["first"]),
        ("enemy HP 100%", lambda f: f["hp"] >= 0.999),
        ("enemy HP 50-99%", lambda f: (f["hp"] >= 0.5) & (f["hp"] < 0.999)),
        ("enemy HP < 50%", lambda f: f["hp"] < 0.5),
        ("double battle", lambda f: f["double"]),
    ]
    for label, sel in rows:
        print(f"{label:>22}" + "".join(f"  {rate(f, sel(f), len(f['final_wave'])):>18}" for _, f in models))
    print("\nthrows that catch (party grows, or a full party's battle ends)")
    for name, f in models:
        t = f["thrown"]
        room, full = t & (f["party"] < 6), t & (f["party"] == 6)
        print(f"  {name}: {f['caught'][t].mean():.0%} of {t.sum()} "
              f"(party has room {f['caught'][room].mean():.0%} of {room.sum()}, full {f['caught'][full].mean():.0%} "
              f"of {full.sum()}); mean wave {f['final_wave'].mean():.2f}")
    print("\nparty size at each run's first ball-legal decision after the rival (wave 8, a trainer: no balls)")
    for name, f in models:
        late = np.flatnonzero(f["wave"] >= 9)
        _, i = np.unique(f["run"][late], return_index=True)
        print(f"  {name}: {f['party'][late[i]].mean():.2f} over {len(i)} runs")
    print(f"\nfinal wave against {models[0][0]}, paired by seed (95% CI)")
    base = models[0][1]["final_wave"].astype(float)
    for name, f in models[1:]:
        d = f["final_wave"] - base
        print(f"  {name}: {d.mean():+.2f} ± {1.96 * d.std(ddof=1) / np.sqrt(len(d)):.2f}, same wave on {(d == 0).mean():.0%}")


if __name__ == "__main__":
    main()
