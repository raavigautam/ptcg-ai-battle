"""v8 value features: one fixed-length float vector per board, for the learned leaf score.

docs/strategy/v8.md. The same `extract(obs, me, groups, vocab)` runs in training
(tools/extract_value_features.py, on replay observations) and in play (search_core's leaf
score), so the two can't drift apart. It reads only what player `me` may know: the public
board, both sides' counts, our own hand, and never the opponent's hand or face-down cards
(in a search those are guesses). Card stats come from card_table.json (numbers only, built
by tools/build_card_table.py at packaging); an unknown card falls back to what the
observation shows (HP, max HP, attached energy).

Feature groups (the base set always comes first; the others are appended in this order, so a
subset's columns are a sub-selection of the full set and an ablation can train on any subset):
  base  prizes, both Actives, bench economy, resources, KO threats on printed damage (61)
  g1    weakness / resistance and typed energy: attacks payable with the energy types attached,
        damage after weakness (x2) and resistance (-30), typed KO threats
  g2    our hand by kind (Items, Supporters, Tools, Stadiums, Energy, Pokémon, ACE SPEC), tools
        attached, Abilities, bench-damage and condition attacks, whose Stadium is in play
  g3    card identity: per id in `vocab` (common Pokémon, chosen in training), copies in play
        on our side and on theirs
  g4    deck archetype: per archetype in `arch` (clusters of the shipped leaderboard decks,
        archetypes()), how many of each side's visible cards (in play, tools, discard) are
        that archetype's distinctive cards; plus how many cards each side has shown
"""

import json
from pathlib import Path

TABLE_PATH = Path(__file__).with_name("card_table.json")
_table: dict | None = None
_attacks: dict | None = None

# card_table.json row (tools/build_card_table.py FIELDS)
(K_KIND, K_HP, K_PRIZES, K_STAGE, K_RETREAT, K_DMG, K_MINCOST, K_MAXCOST, K_TYPE, K_WEAK, K_RESIST, K_ABILITY,
 K_BENCH_ATK, K_COND_ATK, K_TRAINER, K_ACE, K_ETYPE) = range(17)
ENERGY = 2
GROUPS = ("g1", "g2", "g3", "g4")
ARCH_EVIDENCE = 6  # matched cards at which an archetype reads 1.0


def table() -> dict:
    """card id (int) -> stats row; {} if the table is missing (features then use the board only)."""
    global _table, _attacks
    if _table is None:
        try:
            raw = json.loads(TABLE_PATH.read_text())
            _table = {int(k): v for k, v in raw["cards"].items()}
            _attacks = {int(k): v for k, v in raw.get("attacks", {}).items()}
        except (OSError, ValueError, KeyError):
            _table, _attacks = {}, {}
    return _table


def attacks(cid) -> list:
    """[[damage, [cost type numbers]], ...] for a Pokémon id; [] if unknown."""
    table()
    return (_attacks or {}).get(cid, [])


def field(cid, k: int, default=0):
    row = table().get(cid)
    return row[k] if row and len(row) > k else default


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


def _base(obs: dict, me: int) -> list[float]:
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


# ---------- g1: weakness, resistance, typed energy ----------

def missing(have: list[int], cost: list[int]) -> int:
    """Energies still needed to pay `cost` with the types in `have` (0 = Colorless), as
    agent/main.py's missing_cost counts them."""
    have = list(have)
    short = 0
    for t in [c for c in cost if c != 0]:
        if t in have:
            have.remove(t)
        else:
            short += 1
    return short + max(0, sum(1 for c in cost if c == 0) - len(have))


def _types(m: dict) -> list[int]:
    return [e for e in (m.get("energies") or []) if isinstance(e, int)]


def effective(dmg: int, attacker, target: dict | None) -> int:
    """Printed damage after the target's weakness (x2) and resistance (-30)."""
    if not target or dmg <= 0:
        return dmg
    t = field(attacker.get("id"), K_TYPE, -1)
    if t < 0:
        return dmg
    if field(target.get("id"), K_WEAK, -1) == t:
        dmg *= 2
    if field(target.get("id"), K_RESIST, -1) == t:
        dmg = max(0, dmg - 30)
    return dmg


def _best(m: dict | None, target: dict | None) -> tuple[int, int]:
    """(best effective damage among attacks payable now, fewest energies missing for any
    damaging attack); (0, 4) if it has none."""
    if not m:
        return 0, 4
    have, best, miss = _types(m), 0, 4
    for dmg, cost in attacks(m.get("id")):
        k = missing(have, cost)
        if dmg > 0:
            miss = min(miss, k)
        if k == 0:
            best = max(best, effective(dmg, m, target))
    return best, miss


def _g1_side(pl: dict, op_active: dict | None, op_mons: list[dict]) -> tuple[list[float], list[int]]:
    act = _mons(pl.get("active"))
    a = act[0] if act else None
    bench = _mons(pl.get("bench"))
    a_best, a_miss = _best(a, op_active)
    bench_best = [_best(m, op_active)[0] for m in bench]
    weak = field(a.get("id"), K_WEAK, -1) if a else -1
    op_types = {field(m.get("id"), K_TYPE, -2) for m in op_mons}
    f = [float(a_best > 0), min(a_best, 400) / 400, a_miss / 4,
         sum(1 for b in bench_best if b > 0) / 5, min(max(bench_best, default=0), 400) / 400,
         float(weak >= 0 and weak in op_types)]
    return f, [a_best] + bench_best


G1_SIDE = ["act_typed_ready", "act_eff_dmg", "act_energy_missing", "bench_typed_ready", "bench_best_eff_dmg",
           "act_weak_to_their_board"]


def _g1(cur: dict, me: int) -> list[float]:
    my, op = cur["players"][me], cur["players"][1 - me]
    my_act = (_mons(my.get("active")) or [None])[0]
    op_act = (_mons(op.get("active")) or [None])[0]
    mf, mdmg = _g1_side(my, op_act, _mons(op.get("active")) + _mons(op.get("bench")))
    of, odmg = _g1_side(op, my_act, _mons(my.get("active")) + _mons(my.get("bench")))

    def reach(dmgs, target):
        return float(bool(target) and any(d > 0 and d >= (target.get("hp") or 0) for d in dmgs))
    cross = [reach(odmg[:1], my_act), reach(mdmg[:1], op_act), reach(mdmg, op_act), reach(odmg, my_act)]
    return mf + of + cross


# ---------- g2: hand by kind, tools, Abilities, attack effects, Stadium ----------

def _g2_side(pl: dict) -> list[float]:
    act = _mons(pl.get("active"))
    a = act[0] if act else None
    bench = _mons(pl.get("bench"))
    mons = act + bench
    aid = a.get("id") if a else None
    return [min(sum(len(m.get("tools") or []) for m in mons), 6) / 6,
            float(bool(a and a.get("tools"))),
            float(bool(a) and field(aid, K_ABILITY) == 1),
            sum(1 for m in bench if field(m.get("id"), K_ABILITY) == 1) / 5,
            float(bool(a) and field(aid, K_BENCH_ATK) == 1),
            float(bool(a) and field(aid, K_COND_ATK) == 1),
            float(any(field(m.get("id"), K_BENCH_ATK) == 1 and _ready(m) for m in mons))]


G2_SIDE = ["tools_attached", "act_tool", "act_ability", "bench_abilities", "act_bench_attack", "act_cond_attack",
           "ready_bench_attacker"]
G2_HAND = ["hand_items", "hand_supporters", "hand_tools", "hand_stadiums", "hand_energy", "hand_pokemon",
           "hand_ace_spec"]


def _g2(cur: dict, me: int) -> list[float]:
    my, op = cur["players"][me], cur["players"][1 - me]
    hand = [c.get("id") for c in my.get("hand") or [] if c]  # our own hand only, never theirs
    sub = [field(c, K_TRAINER) for c in hand]
    kinds = [field(c, K_KIND, -1) for c in hand]
    hand_f = [min(sub.count(1), 8) / 8, min(sub.count(2), 4) / 4, min(sub.count(3), 4) / 4,
              min(sub.count(4), 3) / 3, min(kinds.count(ENERGY), 8) / 8, min(kinds.count(0), 8) / 8,
              float(any(field(c, K_ACE) == 1 for c in hand))]
    stadium = [c for c in cur.get("stadium") or [] if c]
    owner = stadium[0].get("playerIndex") if stadium else None
    return hand_f + _g2_side(my) + _g2_side(op) + [float(owner == me), float(owner is not None and owner != me)]


# ---------- g3: card identity ----------

def archetypes(decks: list[list[int]], threshold: float = 0.3, max_share: int = 2) -> list[tuple[int, ...]]:
    """Archetype signatures from decks of card ids: decks whose card sets overlap (Jaccard) by at
    least `threshold` join one cluster (single linkage); a cluster's signature is its cards that
    appear in at most `max_share` clusters, so staples every deck plays drop out. Deterministic:
    clusters in order of their first deck, ids sorted."""
    sets = [set(d) for d in decks]
    parent = list(range(len(sets)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i

    for i in range(len(sets)):
        for j in range(i + 1, len(sets)):
            if sets[i] and len(sets[i] & sets[j]) / len(sets[i] | sets[j]) >= threshold:
                parent[root(j)] = root(i)
    clusters: dict = {}
    for i in range(len(sets)):
        clusters.setdefault(root(i), set()).update(sets[i])
    cards = list(clusters.values())
    share: dict = {}
    for c in cards:
        for cid in c:
            share[cid] = share.get(cid, 0) + 1
    sigs = [tuple(sorted(cid for cid in c if share[cid] <= max_share)) for c in cards]
    return [sig for sig in sigs if sig]


def visible_ids(pl: dict) -> list:
    """Card ids a player has shown: Pokémon in play, their tools, and the discard pile."""
    mons = _mons(pl.get("active")) + _mons(pl.get("bench"))
    out = [m.get("id") for m in mons]
    out += [t.get("id") for m in mons for t in (m.get("tools") or []) if t]
    return out + [c.get("id") for c in pl.get("discard") or [] if c]


def _g4(cur: dict, me: int, arch) -> list[float]:
    out = []
    for p in (me, 1 - me):
        ids = visible_ids(cur["players"][p])
        out += [min(sum(1 for c in ids if c in sig), ARCH_EVIDENCE) / ARCH_EVIDENCE for sig in arch]
        out.append(min(len(ids), 20) / 20)
    return out


def _g3(cur: dict, me: int, vocab) -> list[float]:
    out = []
    for p in (me, 1 - me):
        pl = cur["players"][p]
        ids = [m.get("id") for m in _mons(pl.get("active")) + _mons(pl.get("bench"))]
        out += [float(ids.count(v)) for v in vocab]
    return out


# ---------- compact boards (training cache) ----------

COND = ("asleep", "paralyzed", "confused", "poisoned", "burned")


def _cmon(m: dict) -> dict:
    return {"id": m.get("id"), "hp": m.get("hp"), "maxHp": m.get("maxHp"), "energies": list(m.get("energies") or []),
            "energyCards": [{"id": c.get("id")} for c in m.get("energyCards") or [] if c],
            "tools": [{"id": c.get("id")} for c in m.get("tools") or [] if c]}


def _ids(zone) -> list[dict]:
    return [{"id": c.get("id")} for c in zone or [] if c]


def compact(obs: dict, me: int) -> dict:
    """Just what extract() reads, from `me`'s side: a few hundred bytes per board instead of
    the full observation. The opponent's hand keeps only its count. extract(compact(o, me), me,
    ...) == extract(o, me, ...) for every group (tests/test_value_features.py)."""
    cur = obs["current"]
    players = []
    for p, pl in enumerate(cur["players"]):
        players.append({"active": [_cmon(m) for m in _mons(pl.get("active"))],
                        "bench": [_cmon(m) for m in _mons(pl.get("bench"))],
                        "prize": [None] * len(pl.get("prize") or []), "handCount": pl.get("handCount"),
                        "deckCount": pl.get("deckCount"), "discard": _ids(pl.get("discard")),
                        "hand": _ids(pl.get("hand")) if p == me else [],
                        **{c: bool(pl.get(c)) for c in COND}})
    stadium = [{"id": c.get("id"), "playerIndex": c.get("playerIndex")} for c in cur.get("stadium") or [] if c]
    return {"current": {"turn": cur.get("turn"), "firstPlayer": cur.get("firstPlayer"), "yourIndex": me,
                        "players": players, "stadium": stadium}}


def names(groups=(), vocab=(), arch=()) -> list[str]:
    """Feature names for `groups` (any of GROUPS), in extract()'s order."""
    out = list(NAMES)
    if "g1" in groups:
        out += [f"g1_my_{n}" for n in G1_SIDE] + [f"g1_op_{n}" for n in G1_SIDE]
        out += ["g1_my_act_ko_threat", "g1_op_act_ko_threat", "g1_my_any_ko_ready", "g1_op_any_ko_ready"]
    if "g2" in groups:
        out += [f"g2_my_{n}" for n in G2_HAND] + [f"g2_my_{n}" for n in G2_SIDE] + [f"g2_op_{n}" for n in G2_SIDE]
        out += ["g2_stadium_mine", "g2_stadium_theirs"]
    if "g3" in groups:
        out += [f"g3_my_{v}" for v in vocab] + [f"g3_op_{v}" for v in vocab]
    if "g4" in groups:
        for side in ("my", "op"):
            out += [f"g4_{side}_arch{i}" for i in range(len(arch))] + [f"g4_{side}_seen"]
    return out


def extract(obs: dict, me: int, groups=(), vocab=(), arch=()) -> list[float]:
    """The feature vector of `obs` from player `me`'s side; names(groups, vocab, arch) names it.
    `arch` holds archetype signatures (archetypes()); sets make g4 faster.
    With no groups it is the base set (len N_FEATURES, names in NAMES)."""
    f = _base(obs, me)
    cur = obs["current"]
    if "g1" in groups:
        f += _g1(cur, me)
    if "g2" in groups:
        f += _g2(cur, me)
    if "g3" in groups:
        f += _g3(cur, me, vocab)
    if "g4" in groups:
        f += _g4(cur, me, arch)
    return f
