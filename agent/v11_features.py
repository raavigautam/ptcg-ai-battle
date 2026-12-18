"""v11.2: the v11 encoder, one vector per position and one per legal option (docs/strategy/v11.2.md).

Shared by the v11 value model (v11_value.py) and the v11 move models (v11_move_model.py); the same code
runs in training (tools/train_v11_value.py, tools/opponent_model.py with POLICY_FEATURES=v11_features) and in
play. Reads only what player `me` may know: the public board, counts, our own hand; never their hand.

Position (state_features):
  board      turn, whose turn, prizes left, deck / hand / discard sizes, bench counts
  actives    each Active: HP, HP share, prize value, energy, retreat, best payable damage into the other
             Active, energy still missing, Special Conditions
  benches    each bench: HP, ready attackers, best damage into the other Active, prize liability, ex count
  chain      the chain's attack features for our coming attack and their reply (chain.attack_features:
             the damage matrix summed by need: now, after an attachment, a retreat, a gust) and the race
             facts (chain.race_facts); raw inputs, no fitted heads, so the value model can be trained
             before the chain's tables
  hand       our hand by kind: Basic / Stage 1 / Stage 2 / ex Pokémon, Item, Supporter, Tool, Stadium,
             basic and special Energy
  deck read  for each of the field's top decks (v11_field.json), the share of their visible card copies
             that the deck's list holds, and how many copies they have shown
Option (option_features): what it does, what the engine asks, its place in the list, the source card's
numbers, the target in play, and effects read off the damage matrix: the attack's damage and knockout, an
attachment that completes an attack or a knockout, a retreat or switch card to an attacker that knocks out,
a gust card (the chain's learned gust set) whose target our Active knocks out, copies left.
Count (count_features): one row per allowed count at a multi-card pick.
"""

import json
from pathlib import Path

import cards
import chain

vf = cards  # tools/train_deck_policy.py reads card numbers as pf.vf

FIELD_PATH = Path(__file__).with_name("v11_field.json")

# Engine API numbers (docs/game-rules.md).
T_NUMBER, T_YES, T_NO, T_CARD = 0, 1, 2, 3
T_PLAY, T_ATTACH, T_EVOLVE, T_ABILITY, T_RETREAT, T_ATTACK, T_END = 7, 8, 9, 10, 12, 13, 14
A_DECK, A_HAND, A_DISCARD, A_ACTIVE, A_BENCH, A_STADIUM = 1, 2, 3, 4, 5, 7
CONTEXTS = (0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 21, 22, 30, 37, 38, 41)
ZONES = (A_DECK, A_HAND, A_DISCARD, A_ACTIVE, A_BENCH)
KINDS = ("play_item", "play_supporter", "play_tool", "play_stadium", "play_pokemon", "play_other",
         "attach", "evolve", "ability", "retreat", "attack", "end", "card", "yes", "no", "other")
COND = ("asleep", "paralyzed", "confused", "poisoned", "burned")
HAND_KINDS = ("basic", "stage1", "stage2", "ex", "item", "supporter", "tool", "stadium", "energy_basic",
              "energy_special", "unknown")

_field: list | None = None


def field_decks() -> list[dict]:
    global _field
    if _field is None:
        try:
            _field = [{"attacker": d["attacker"], "modal": _counts(d["modal"])}
                      for d in json.loads(FIELD_PATH.read_text())["decks"]]
        except (OSError, ValueError, KeyError):
            _field = []
    return _field


def _counts(ids) -> dict:
    out: dict = {}
    for c in ids or []:
        out[int(c)] = out.get(int(c), 0) + 1
    return out


# ---------------------------------------------------------------- position
SIDE = ["act", "act_hp", "act_hp_frac", "act_prizes", "act_energy", "act_retreat", "act_dmg", "act_missing"] + \
    [f"act_{c}" for c in COND] + ["bench_n", "bench_hp", "bench_ready", "bench_best_dmg", "bench_liability",
                                  "bench_ex", "prizes_left", "deck", "hand", "discard"]
DECK_READ = [f"read_{i}" for i in range(8)] + ["read_shown"]


def state_names() -> list[str]:
    return (["turn", "my_turn", "turn1"] + [f"my_{n}" for n in SIDE] + [f"op_{n}" for n in SIDE]
            + [f"atk_{n}" for n in chain.FEATURES] + [f"rep_{n}" for n in chain.FEATURES]
            + ["race_my_need", "race_op_need", "race_ours_next", "race_op_bench", "race_my_bench", "race_my_deck"]
            + [f"hand_{k}" for k in HAND_KINDS] + DECK_READ)


def _side(pl: dict, other_act: dict | None) -> list[float]:
    act = cards.mons(pl.get("active"))
    a = act[0] if act else None
    f: list[float] = []
    if a:
        dmg, miss = cards.best_attack(a, other_act)
        hp, mx = a.get("hp") or 0, a.get("maxHp") or 1
        f += [1.0, hp / 350, hp / mx, cards.prize_value(a) / 3, min(cards.energy_count(a), 6) / 6,
              cards.field(a.get("id"), cards.K_RETREAT, 1) / 4, min(dmg, 400) / 400, miss / 4]
    else:
        f += [0.0] * 8
    f += [float(bool(pl.get(c))) for c in COND]
    bench = cards.mons(pl.get("bench"))
    best = [cards.best_attack(m, other_act) for m in bench]
    f += [len(bench) / 5, sum((m.get("hp") or 0) for m in bench) / 1000, sum(1 for d, _ in best if d > 0) / 5,
          min(max([d for d, _ in best], default=0), 400) / 400, sum(cards.prize_value(m) for m in bench) / 12,
          sum(1 for m in bench if cards.prize_value(m) >= 2) / 5]
    f += [len(pl.get("prize") or []) / 6, (pl.get("deckCount") or 0) / 60,
          min(pl.get("handCount") or len(pl.get("hand") or []), 12) / 12, min(len(pl.get("discard") or []), 40) / 40]
    return f


def _hand(pl: dict) -> list[float]:
    c = dict.fromkeys(HAND_KINDS, 0)
    for card in pl.get("hand") or []:
        row = cards.table().get((card or {}).get("id")) if isinstance(card, dict) else None
        if not row:
            c["unknown"] += 1
        elif row[cards.K_KIND] == cards.POKEMON:
            c["ex" if row[cards.K_PRIZES] >= 2 else ("basic", "stage1", "stage2")[min(int(row[cards.K_STAGE]), 2)]] += 1
        elif row[cards.K_KIND] == cards.ENERGY:
            c["energy_basic" if row[cards.K_ETYPE] >= 0 else "energy_special"] += 1
        else:
            c[{1: "item", 2: "supporter", 3: "tool", 4: "stadium"}.get(row[cards.K_TRAINER], "item")] += 1
    return [min(c[k], 6) / 6 for k in HAND_KINDS]


def shown_counts(pl: dict) -> dict:
    """Copies of each card a player has visibly in play (with attached energy and tools) or in the discard."""
    out: dict = {}

    def add(card):
        if isinstance(card, dict) and card.get("id") is not None:
            out[card["id"]] = out.get(card["id"], 0) + 1

    for m in cards.mons(pl.get("active")) + cards.mons(pl.get("bench")):
        add(m)
        for k in ("energyCards", "tools", "preEvolution", "evolvedFrom"):
            for c in m.get(k) or []:
                add(c)
    for c in pl.get("discard") or []:
        add(c)
    return out


def _deck_read(pl: dict) -> list[float]:
    shown = shown_counts(pl)
    total = sum(shown.values())
    decks = field_decks()
    out = []
    for i in range(8):
        if i < len(decks) and total:
            m = decks[i]["modal"]
            out.append(sum(min(n, m.get(c, 0)) for c, n in shown.items()) / total)
        else:
            out.append(0.0)
    return out + [min(total, 20) / 20]


def state_features(obs: dict, me: int | None = None) -> list[float]:
    cur = obs["current"]
    me = cur["yourIndex"] if me is None else me
    my, op = cur["players"][me], cur["players"][1 - me]
    my_act = (cards.mons(my.get("active")) or [None])[0]
    op_act = (cards.mons(op.get("active")) or [None])[0]
    owner = chain.turn_owner(cur)
    turn = cur.get("turn") or 0
    f = [min(turn, 30) / 30, float(owner == me), float(turn <= 2)]
    f += _side(my, op_act) + _side(op, my_act)
    try:
        f += chain.attack_features(obs, me, "ours")[0] + chain.attack_features(obs, me, "theirs")[0]
        r = chain.race_facts(obs, me)
        f += [r["my_need"] / 6, r["op_need"] / 6, float(r["ours_next"]), r["op_bench"] / 5, r["my_bench"] / 5,
              min(r["my_deck"], 60) / 60]
    except Exception:  # noqa: BLE001 - a position the chain can't read keeps the vector's length
        f += [0.0] * (2 * len(chain.FEATURES) + 6)
    f += _hand(my) + _deck_read(op)
    return f


# ---------------------------------------------------------------- options
OPT_NAMES = ([f"k_{k}" for k in KINDS] + [f"ctx_{c}" for c in CONTEXTS] + ["ctx_other"]
             + ["order_frac", "is_first", "is_last", "n_options"]
             + ["src", "src_pokemon", "src_trainer", "src_energy", "src_hp", "src_prizes", "src_stage", "src_retreat",
                "src_dmg", "src_ability", "src_ace", "src_basic_energy", "src_mine"] + [f"src_zone_{z}" for z in ZONES]
             + ["tgt", "tgt_active", "tgt_mine", "tgt_hp", "tgt_hp_frac", "tgt_prizes", "tgt_energy", "tgt_dmg",
                "tgt_missing"]
             + ["atk_dmg", "atk_ko", "atk_wins", "att_completes", "att_ko", "evo_hp_gain", "evo_dmg",
                "ret_best_dmg", "ret_ko", "is_gust", "gust_ko", "is_switch", "switch_ko", "pick_ko"]
             + ["copies_hand", "copies_play", "copies_discard", "last_copy"])
N_OPT = len(OPT_NAMES)


def card_at(obs: dict, area, index, player: int) -> dict | None:
    cur = obs["current"]
    pl = cur["players"][player]
    index = index or 0
    try:
        if area == A_HAND:
            return (pl.get("hand") or [])[index]
        if area == A_ACTIVE:
            return (pl.get("active") or [])[0]
        if area == A_BENCH:
            return (pl.get("bench") or [])[index]
        if area == A_DISCARD:
            return (pl.get("discard") or [])[index]
        if area == A_DECK:
            return ((obs.get("select") or {}).get("deck") or [])[index]
        if area == A_STADIUM:
            return (cur.get("stadium") or [])[index]
    except (IndexError, TypeError):
        return None
    return None


def _source_target(obs: dict, o: dict, me: int):
    """(source card, target Pokémon in play, target's player, source zone)."""
    t = o.get("type")
    cur = obs["current"]
    if t in (T_PLAY, T_ATTACH, T_EVOLVE):
        i = o.get("index")
        hand = cur["players"][me].get("hand") or []
        src = hand[i] if isinstance(i, int) and 0 <= i < len(hand) else None
        tgt = card_at(obs, o.get("inPlayArea"), o.get("inPlayIndex"), me) if o.get("inPlayArea") is not None else None
        return src, tgt, me, A_HAND
    if t == T_ABILITY:
        p = o.get("playerIndex", me)
        mon = card_at(obs, o.get("area"), o.get("index"), p)
        return mon, mon, p, o.get("area")
    if t in (T_ATTACK, T_RETREAT):
        return None, (cur["players"][me].get("active") or [None])[0], me, None
    if o.get("area") is not None:
        p = o.get("playerIndex", me)
        c = card_at(obs, o["area"], o.get("index"), p)
        return c, (c if o["area"] in (A_ACTIVE, A_BENCH) else None), p, o["area"]
    return None, None, me, None


def _kind(o: dict, src) -> str:
    t = o.get("type")
    if t == T_PLAY:
        row = cards.table().get((src or {}).get("id"))
        if row is None:
            return "play_other"
        if row[cards.K_KIND] == cards.POKEMON:
            return "play_pokemon"
        return {1: "play_item", 2: "play_supporter", 3: "play_tool", 4: "play_stadium"}.get(row[cards.K_TRAINER], "play_other")
    return {T_ATTACH: "attach", T_EVOLVE: "evolve", T_ABILITY: "ability", T_RETREAT: "retreat", T_ATTACK: "attack",
            T_END: "end", T_CARD: "card", T_YES: "yes", T_NO: "no"}.get(t, "other")


def _src(src, zone, mine: bool) -> list[float]:
    if not src:
        return [0.0] * (13 + len(ZONES))
    row = cards.table().get(src.get("id"))
    if row:
        f = [1.0, float(row[cards.K_KIND] == cards.POKEMON), float(row[cards.K_KIND] == cards.TRAINER),
             float(row[cards.K_KIND] == cards.ENERGY), row[cards.K_HP] / 350, row[cards.K_PRIZES] / 3,
             row[cards.K_STAGE] / 2, row[cards.K_RETREAT] / 4, min(row[cards.K_DMG], 400) / 400,
             float(row[cards.K_ABILITY]), float(row[cards.K_ACE]), float(row[cards.K_ETYPE] >= 0)]
    else:
        f = [1.0, float(bool(src.get("maxHp"))), 0.0, 0.0, (src.get("maxHp") or 0) / 350] + [0.0] * 7
    return f + [float(mine)] + [float(zone == z) for z in ZONES]


def _tgt(obs: dict, tgt, p: int, me: int, other_act) -> list[float]:
    if not tgt:
        return [0.0] * 9
    pl = obs["current"]["players"][p]
    is_act = any(m is tgt for m in pl.get("active") or [])
    dmg, miss = cards.best_attack(tgt, other_act)
    return [1.0, float(is_act), float(p == me), (tgt.get("hp") or 0) / 350,
            (tgt.get("hp") or 0) / max(1, tgt.get("maxHp") or 1), cards.prize_value(tgt) / 3,
            min(cards.energy_count(tgt), 6) / 6, min(dmg, 400) / 400, miss / 4]


def _ko(dmg: int, target) -> bool:
    return bool(target) and dmg >= (target.get("hp") or 0) > 0


def _effects(obs: dict, o: dict, src, tgt, p: int, me: int) -> list[float]:
    cur = obs["current"]
    my, op = cur["players"][me], cur["players"][1 - me]
    my_act = (cards.mons(my.get("active")) or [None])[0]
    op_act = (cards.mons(op.get("active")) or [None])[0]
    my_bench, op_bench = cards.mons(my.get("bench")), cards.mons(op.get("bench"))
    f = dict.fromkeys(OPT_NAMES[-18:-4], 0.0)
    t = o.get("type")
    sid = (src or {}).get("id")
    if t == T_ATTACK and my_act:
        dmg = cards.best_attack(my_act, op_act)[0]
        f["atk_dmg"] = min(dmg, 400) / 400
        if _ko(dmg, op_act):
            f["atk_ko"] = 1.0
            f["atk_wins"] = float(cards.prize_value(op_act) >= len(my.get("prize") or []) or not op_bench)
    elif t == T_ATTACH and tgt and src:
        et = max(cards.field(sid, cards.K_ETYPE, 0), 0)
        have = cards.energy_types(tgt)
        before = min((cards.missing(have, c) for d, c in cards.attacks(tgt.get("id")) if d > 0), default=4)
        after_have = have + [et]
        after = min((cards.missing(after_have, c) for d, c in cards.attacks(tgt.get("id")) if d > 0), default=4)
        f["att_completes"] = float(before > 0 and after == 0)
        if after == 0 and any(m is tgt for m in my.get("active") or []):
            best = max([cards.effective(d, tgt, op_act) for d, c in cards.attacks(tgt.get("id"))
                        if cards.missing(after_have, c) == 0] + [0])
            f["att_ko"] = float(_ko(best, op_act))
    elif t == T_EVOLVE and tgt and src:
        f["evo_hp_gain"] = max(0, cards.field(sid, cards.K_HP, 0) - (tgt.get("maxHp") or 0)) / 200
        f["evo_dmg"] = min(cards.field(sid, cards.K_DMG, 0), 400) / 400
    elif t == T_RETREAT:
        best = [cards.best_attack(m, op_act)[0] for m in my_bench]
        f["ret_best_dmg"] = min(max(best, default=0), 400) / 400
        f["ret_ko"] = float(any(_ko(d, op_act) for d in best))
    if t == T_PLAY and sid is not None:
        tb = chain.tables()
        if sid in tb.get("_gust", ()):
            f["is_gust"] = 1.0
            dmg = [cards.best_attack(my_act, m)[0] for m in op_bench] if my_act else []
            f["gust_ko"] = float(any(_ko(d, m) for d, m in zip(dmg, op_bench)))
        if sid in tb.get("_switch", ()):
            f["is_switch"] = 1.0
            f["switch_ko"] = float(any(_ko(cards.best_attack(m, op_act)[0], op_act) for m in my_bench))
    if tgt and p != me and my_act and t not in (T_ATTACK, T_RETREAT):
        f["pick_ko"] = float(_ko(cards.best_attack(my_act, tgt)[0], tgt))
    return [f[n] for n in OPT_NAMES[-18:-4]]


def _copies(obs: dict, src, mine: bool, me: int) -> list[float]:
    cid = (src or {}).get("id")
    if not mine or cid is None:
        return [0.0] * 4
    pl = obs["current"]["players"][me]

    def count(zone) -> int:
        return sum(1 for c in zone or [] if isinstance(c, dict) and c.get("id") == cid)

    hand, play, disc = count(pl.get("hand")), count(pl.get("active")) + count(pl.get("bench")), count(pl.get("discard"))
    return [min(hand, 4) / 4, min(play, 4) / 4, min(disc, 4) / 4, float(hand + play == 1)]


def option_features(obs: dict, i: int, me: int | None = None) -> list[float]:
    sel, cur = obs["select"], obs["current"]
    me = cur["yourIndex"] if me is None else me
    o = sel["option"][i]
    n = len(sel["option"])
    src, tgt, p, zone = _source_target(obs, o, me)
    kind = _kind(o, src)
    ctx = sel.get("context")
    other_act = (cards.mons(cur["players"][1 - p].get("active")) or [None])[0]
    f = [float(kind == k) for k in KINDS] + [float(ctx == c) for c in CONTEXTS] + [float(ctx not in CONTEXTS)]
    f += [i / max(1, n - 1), float(i == 0), float(i == n - 1), min(n, 20) / 20]
    mine = (src.get("playerIndex", p) == me) if src else False
    f += _src(src, zone, mine) + _tgt(obs, tgt, p, me, other_act) + _effects(obs, o, src, tgt, p, me)
    f += _copies(obs, src, mine, me)
    return f


def features(obs: dict, me: int | None = None):
    return state_features(obs, me), [option_features(obs, i, me) for i in range(len(obs["select"]["option"]))]


def learnable(obs: dict) -> bool:
    sel, cur = obs.get("select"), obs.get("current")
    return bool(sel and cur and cur.get("players") and sel.get("maxCount") == 1 and (sel.get("minCount") or 0) <= 1
                and len(sel.get("option") or []) >= 2)


def multi_pick(obs: dict) -> bool:
    sel, cur = obs.get("select"), obs.get("current")
    return bool(sel and cur and cur.get("players") and (sel.get("maxCount") or 0) >= 2
                and len(sel.get("option") or []) >= 2)


def covered(obs: dict) -> bool:
    return learnable(obs) or multi_pick(obs)


# ---------------------------------------------------------------- pick count
CNT_NAMES = ([f"ctx_{c}" for c in CONTEXTS] + ["ctx_other"]
             + ["k", "k_rel", "k_is_min", "k_is_max", "k_frac", "n_options", "min_count", "max_count",
                "basics", "k_over_basics", "pokemon", "ex", "energy", "bench_room"])
N_CNT = len(CNT_NAMES)


def count_range(obs: dict) -> list[int]:
    sel = obs["select"]
    n = len(sel["option"])
    lo, hi = sel.get("minCount") or 0, min(sel.get("maxCount") or 0, n)
    return list(range(lo, hi + 1)) if hi >= lo else []


def count_features(obs: dict, me: int | None = None) -> list[list[float]]:
    sel, cur = obs["select"], obs["current"]
    me = cur["yourIndex"] if me is None else me
    n = len(sel["option"])
    ks = count_range(obs)
    lo, hi = (ks[0], ks[-1]) if ks else (0, 0)
    basics = mons = exes = energy = 0
    for o in sel["option"]:
        row = cards.table().get((_source_target(obs, o, me)[0] or {}).get("id"))
        if row and row[cards.K_KIND] == cards.POKEMON:
            mons += 1
            basics += row[cards.K_STAGE] == 0
            exes += row[cards.K_PRIZES] >= 2
        elif row and row[cards.K_KIND] == cards.ENERGY:
            energy += 1
    room = 5 - len(cards.mons(cur["players"][me].get("bench")))
    ctx = sel.get("context")
    head = [float(ctx == c) for c in CONTEXTS] + [float(ctx not in CONTEXTS)]
    return [head + [min(k, 10) / 10, (k - lo) / max(1, hi - lo), float(k == lo), float(k == hi), k / max(1, n),
                    min(n, 20) / 20, min(lo, 10) / 10, min(hi, 10) / 10, min(basics, 10) / 10, float(k > basics),
                    min(mons, 10) / 10, min(exes, 10) / 10, min(energy, 10) / 10, room / 5] for k in ks]
