"""v8 value features: one fixed-length float vector per board, for the learned leaf score.

docs/strategy/v8.md. The same `extract(obs, me)` runs in training
(tools/extract_value_features.py, on replay observations) and in play (search_core's leaf
score), so the two can't drift apart. It reads only what player `me` may know: the public
board, both sides' counts, our own hand, and never the opponent's hand or face-down cards
(in a search those are guesses). Card stats come from card_table.json (numbers only, built
by tools/build_card_table.py at packaging); an unknown card falls back to what the
observation shows (HP, max HP, attached energy).
"""

import json
from pathlib import Path

TABLE_PATH = Path(__file__).with_name("card_table.json")
_table: dict | None = None

# card_table.json row: [kind, hp, prizes, stage, retreat, max_damage, min_cost, max_cost]
K_KIND, K_HP, K_PRIZES, K_STAGE, K_RETREAT, K_DMG, K_MINCOST, K_MAXCOST = range(8)
ENERGY = 2


def table() -> dict:
    """card id (int) -> stats row; {} if the table is missing (features then use the board only)."""
    global _table
    if _table is None:
        try:
            raw = json.loads(TABLE_PATH.read_text())
            _table = {int(k): v for k, v in raw["cards"].items()}
        except (OSError, ValueError, KeyError):
            _table = {}
    return _table


def has_table() -> bool:
    return bool(table())


def _mons(zone) -> list[dict]:
    return [m for m in zone or [] if m]


def _energy(m: dict) -> int:
    return len(m.get("energies") or m.get("energyCards") or [])


def _stats(m: dict) -> tuple[int, int, int, int, int]:
    """(prizes, stage, retreat, max_damage, min_cost) for a Pokémon in play."""
    row = table().get(m.get("id"))
    if row and row[K_KIND] == 0:
        return row[K_PRIZES], row[K_STAGE], row[K_RETREAT], row[K_DMG], row[K_MINCOST]
    return (2 if (m.get("maxHp") or 0) >= 190 else 1), 0, 1, 0, 0


def _ready(m: dict) -> bool:
    """Has at least its cheapest attack's energy count attached (energy type not checked)."""
    _, _, _, dmg, cost = _stats(m)
    return dmg > 0 and _energy(m) >= cost


def _side(pl: dict) -> tuple[list[float], dict]:
    act = _mons(pl.get("active"))
    bench = _mons(pl.get("bench"))
    a = act[0] if act else None
    f: list[float] = []
    if a:
        prizes, stage, retreat, dmg, _ = _stats(a)
        hp, mx = a.get("hp") or 0, a.get("maxHp") or 1
        cond_hard = any(pl.get(c) for c in ("asleep", "paralyzed", "confused"))
        cond_dot = any(pl.get(c) for c in ("poisoned", "burned"))
        f += [1.0, hp / mx, hp / 350, prizes / 3, stage / 2, retreat / 4, min(_energy(a), 6) / 6,
              dmg / 300, float(_ready(a)), float(cond_hard), float(cond_dot)]
    else:
        f += [0.0] * 11
    bp = [_stats(m) for m in bench]
    ex = [(m, s) for m, s in zip(bench, bp, strict=True) if s[0] >= 2]
    f += [len(bench) / 5,
          sum(m.get("hp") or 0 for m in bench) / 1000,
          min(sum(_energy(m) for m in bench), 12) / 12,
          len(ex) / 5,
          sum(1 for m, _ in ex if (m.get("hp") or 0) < (m.get("maxHp") or 0)) / 5,
          min([m.get("hp") or 0 for m, _ in ex], default=350) / 350,
          sum(1 for m in bench if _ready(m)) / 5,
          sum(1 for s in bp if s[1] == 2) / 5,
          max([s[3] for m, s in zip(bench, bp, strict=True) if _ready(m)], default=0) / 300,
          sum(s[0] for s in bp) / 15]
    discard = pl.get("discard") or []
    tab = table()
    f += [len(pl.get("prize") or []) / 6,
          min(pl.get("handCount") or 0, 15) / 15,
          (pl.get("deckCount") or 0) / 60,
          float((pl.get("deckCount") or 0) <= 3),
          sum(1 for c in discard if (tab.get((c or {}).get("id")) or [None])[0] == ENERGY) / 15,
          sum(1 for c in discard if (tab.get((c or {}).get("id")) or [None])[0] == 0) / 20]
    info = {"active": a, "ready_dmg": [(_stats(m)[3]) for m in ([a] if a else []) + bench if _ready(m)]}
    return f, info


SIDE_NAMES = ["act_present", "act_hp_frac", "act_hp", "act_prizes", "act_stage", "act_retreat", "act_energy",
              "act_max_dmg", "act_ready", "act_cond_hard", "act_cond_dot",
              "bench_n", "bench_hp", "bench_energy", "bench_ex", "bench_ex_damaged", "bench_ex_min_hp",
              "bench_ready", "bench_stage2", "bench_best_ready_dmg", "bench_prize_liability",
              "prizes_left", "hand", "deck", "deck_low", "discard_energy", "discard_pokemon"]
NAMES = (["turn", "went_first", "prize_diff"] + [f"my_{n}" for n in SIDE_NAMES] + [f"op_{n}" for n in SIDE_NAMES]
         + ["my_act_ko_threat", "op_act_ko_threat", "my_any_ko_ready", "op_any_ko_ready"])
N_FEATURES = len(NAMES)


def _ko(ready_dmg: list[int], target: dict | None) -> float:
    """Some ready attacker's printed damage reaches the target's remaining HP (no weakness)."""
    return float(bool(target) and any(d >= (target.get("hp") or 0) for d in ready_dmg))


def extract(obs: dict, me: int) -> list[float]:
    """The feature vector of `obs` from player `me`'s side (len N_FEATURES, names in NAMES)."""
    cur = obs["current"]
    my_pl, op_pl = cur["players"][me], cur["players"][1 - me]
    mine, mi = _side(my_pl)
    theirs, oi = _side(op_pl)
    prize_diff = (len(op_pl.get("prize") or []) - len(my_pl.get("prize") or [])) / 6
    head = [min(cur.get("turn") or 0, 40) / 40, float(cur.get("firstPlayer") == me), prize_diff]
    act_my_dmg = mi["ready_dmg"][:1] if mi["active"] and _ready(mi["active"]) else []
    act_op_dmg = oi["ready_dmg"][:1] if oi["active"] and _ready(oi["active"]) else []
    cross = [_ko(act_op_dmg, mi["active"]), _ko(act_my_dmg, oi["active"]),
             _ko(mi["ready_dmg"], oi["active"]), _ko(oi["ready_dmg"], mi["active"])]
    return head + mine + theirs + cross
