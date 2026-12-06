"""Print the wave-8 fight of some runs from a log_rival.py npz.

    python trace.py OUT.npz [--lost] [--won] [--runs 3 17 ...] [--limit 5]
"""

import argparse

import decode as d
import numpy as np

STAGES = ["command", "target", "switch", "checkSwitch"]


def mon(p: dict) -> str:
    return f"{d.name(p['species'])} L{p['level']} {p['hp']:.0%}"


def move_note(m: int, foe: dict | None) -> str:
    t, cat, power = d.MOVE_DATA.get(m, (None, "?", 0))
    eff = d.effectiveness(t, foe["types"]) if foe and t is not None and cat != "STATUS" else None
    return f"{d.MOVES.get(m, m)}({d.TYPES.get(t, '?')[:3]} {cat[:2]} {power}{'' if eff is None else f' x{eff:g}'})"


def show(f, r: int) -> None:
    idx = np.flatnonzero(f["run"] == r)
    o0 = f["obs"][idx[0]]
    print(f"=== eval-{r}: wave {f['wave'][r]} {f['outcome'][r]}; trainer {d.trainer(o0)}, "
          f"tray {len(d.tray(o0))}, double {bool(o0[d.DOUBLE])}")
    print("  start:", ", ".join(mon(p) for p in d.party(f["start_obs"][r])))
    print("  at 8: ", ", ".join(mon(p) + "*" * (p["field"] >= 0) for p in d.party(o0)))
    for k in idx:
        o, a, pr = f["obs"][k], int(f["action"][k]), f["probs"][k].astype(float)
        stage = STAGES[int(np.argmax(o[:4]))] if o[:4].max() > 0 else "?"
        act = [p for p in d.party(o) if p["field"] >= 0]
        foes = [e for e in (d.enemy(o, 0), d.enemy(o, 1)) if e]
        foe = foes[0] if foes else None
        mine = act[0] if act else None
        desc = d.ACTIONS.get(a, str(a))
        if a < 8 and mine and a % 4 < len(mine["moves"]):
            desc = move_note(mine["moves"][a % 4], foe)
            opts = [move_note(m, foe) for m in mine["moves"]]
        else:
            opts = []
        top = np.argsort(-pr)[:3]
        tops = " ".join(f"{d.ACTIONS.get(int(t), t)}:{pr[t]:.2f}" for t in top if pr[t] > 0.01)
        print(f"  t{round(o[d.TURN] * 20):>2} {stage:<11} {mon(mine) if mine else '-':<22} vs "
              f"{', '.join(f'{d.name(e['species'])} L{e['level']} {e['hp']:.0%}' for e in foes):<26} -> {desc}  [{tops}]")
        if opts and stage == "command":
            print(f"      moves: {'; '.join(opts)}")
    last = f["obs"][idx[-1]]
    print("  rival tray at end:", ", ".join(f"{d.name(b['species'])}{'(x)' if b['fainted'] else ''}" for b in d.tray(last)))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("npz")
    p.add_argument("--lost", action="store_true")
    p.add_argument("--won", action="store_true")
    p.add_argument("--runs", type=int, nargs="*")
    p.add_argument("--limit", type=int, default=5)
    args = p.parse_args()
    f = dict(np.load(args.npz))
    runs = args.runs
    if runs is None:
        reached = np.unique(f["run"])
        if args.lost:
            reached = [r for r in reached if f["wave"][r] == 8]
        elif args.won:
            reached = [r for r in reached if f["wave"][r] > 8]
        runs = list(reached)[: args.limit]
    for r in runs:
        show(f, r)


if __name__ == "__main__":
    main()
