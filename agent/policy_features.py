"""v9 policy features: one state vector per decision and one vector per legal option.

docs/strategy/v9.md. The policy model (policy_model.py) scores each option from
[state_features(obs), option_features(obs, option)] and takes a softmax over the options.
The same functions run in training (tools/train_deck_policy.py, on replay observations) and
in play, so the two can't drift apart.

Everything is generic: no card names or card-specific rules. Card numbers come from the
derived card table v8 already ships (value_features.table(); numbers only). The state part is
v8's value features (base + g1 + g2: prizes, both boards, typed energy and KO reach, our hand
by kind), read from the acting player's side; it never reads the opponent's hand.

An option is described by:
  kind      what it does (play an Item / Supporter / Tool / Stadium / Pokémon, attach Energy,
            evolve, Ability, retreat, attack, end turn, pick a card, yes / no, other)
  context   what the engine is asking (main phase, setup, promote, switch, search, discard...)
  order     its place in the engine's list (the engine's own order is a decent prior: `first`)
  source    the card being played, attached, evolved into or picked: kind, HP, prizes, stage,
            retreat, printed damage, Ability, ACE SPEC, whose card, which zone
  target    the Pokémon in play it lands on (attach, evolve, Ability user, pick from play):
            HP, prizes, energy, Active or Bench, attack-ready, energy still missing, whose
  effects   attach: the energy pays toward / completes the target's cheapest attack;
            evolve: HP gained; attack: knocks out the Active, wins the game; retreat: our
            Active's retreat cost and the bench's best ready damage; pick from their board:
            our Active knocks it out
  copies    (v10) copies of the source card that are ours in hand, in play and in the discard, and
            whether it is the last one in hand and play: a spare copy can go, the last one can't
"""

import value_features as vf

STATE_GROUPS = ("g1", "g2")

# Engine API numbers (docs/game-rules.md; the same numbers agent/main.py uses).
T_NUMBER, T_YES, T_NO, T_CARD = 0, 1, 2, 3
T_PLAY, T_ATTACH, T_EVOLVE, T_ABILITY, T_RETREAT, T_ATTACK, T_END = 7, 8, 9, 10, 12, 13, 14
A_DECK, A_HAND, A_DISCARD, A_ACTIVE, A_BENCH, A_STADIUM = 1, 2, 3, 4, 5, 7
POKEMON, TRAINER, ENERGY = 0, 1, 2

KINDS = ("play_item", "play_supporter", "play_tool", "play_stadium", "play_pokemon", "play_other",
         "attach", "evolve", "ability", "retreat", "attack", "end", "card", "yes", "no", "other")
# select.context numbers (agent/main.py X_*): main, setup Active, setup Bench, switch, promote,
# to Bench, to hand, discard, from discard, target, attach target, pick from deck, pay energy,
# evolve target, count, go first
CONTEXTS = (0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 21, 22, 30, 37, 38, 41)
ZONES = (A_DECK, A_HAND, A_DISCARD, A_ACTIVE, A_BENCH)

OPT_NAMES = ([f"k_{k}" for k in KINDS] + [f"ctx_{c}" for c in CONTEXTS] + ["ctx_other"]
             + ["order_frac", "is_first", "is_last", "n_options"]
             + ["src_present", "src_pokemon", "src_trainer", "src_energy", "src_hp", "src_prizes", "src_stage",
                "src_retreat", "src_dmg", "src_ability", "src_ace", "src_basic_energy", "src_mine"]
             + [f"src_zone_{z}" for z in ZONES]
             + ["tgt_present", "tgt_active", "tgt_bench", "tgt_mine", "tgt_hp", "tgt_hp_frac", "tgt_prizes",
                "tgt_stage", "tgt_energy", "tgt_ready", "tgt_missing", "tgt_dmg"]
             + ["att_pays", "att_completes", "att_useless", "evo_hp_gain", "atk_ko", "atk_wins", "atk_dmg",
                "ret_cost", "ret_bench_best", "ret_active_ready", "pick_ko"]
             + ["src_copies_hand", "src_copies_play", "src_copies_discard", "src_last_copy"])
N_OPT = len(OPT_NAMES)


def state_names() -> list[str]:
    return vf.names(STATE_GROUPS)


def state_features(obs: dict, me: int | None = None) -> list[float]:
    cur = obs["current"]
    return vf.extract(obs, cur["yourIndex"] if me is None else me, STATE_GROUPS)


def _player(cur: dict, o: dict, me: int) -> int:
    p = o.get("playerIndex")
    return me if p is None else p


def card_at(obs: dict, area, index, player: int) -> dict | None:
    """The card an option points at (agent/main.py Board.card_at)."""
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


def _hand_card(obs: dict, o: dict, me: int) -> dict | None:
    i = o.get("index")
    hand = obs["current"]["players"][me].get("hand") or []
    return hand[i] if isinstance(i, int) and 0 <= i < len(hand) else None


def _kind(o: dict, src: dict | None) -> str:
    t = o.get("type")
    if t == T_PLAY:
        row = vf.table().get((src or {}).get("id"))
        if row is None:
            return "play_other"
        if row[vf.K_KIND] == POKEMON:
            return "play_pokemon"
        return {1: "play_item", 2: "play_supporter", 3: "play_tool", 4: "play_stadium"}.get(row[vf.K_TRAINER], "play_other")
    return {T_ATTACH: "attach", T_EVOLVE: "evolve", T_ABILITY: "ability", T_RETREAT: "retreat", T_ATTACK: "attack",
            T_END: "end", T_CARD: "card", T_YES: "yes", T_NO: "no"}.get(t, "other")


def _source_target(obs: dict, o: dict, me: int) -> tuple[dict | None, dict | None, int, int | None]:
    """(source card, target Pokémon in play, target's player, source zone) for an option."""
    t = o.get("type")
    cur = obs["current"]
    if t in (T_PLAY, T_ATTACH, T_EVOLVE):
        src = _hand_card(obs, o, me)
        tgt = card_at(obs, o.get("inPlayArea"), o.get("inPlayIndex"), me) if o.get("inPlayArea") is not None else None
        return src, tgt, me, A_HAND
    if t == T_ABILITY:
        p = _player(cur, o, me)
        mon = card_at(obs, o.get("area"), o.get("index"), p)
        return mon, mon, p, o.get("area")
    if t in (T_ATTACK, T_RETREAT):
        act = (cur["players"][me].get("active") or [None])[0]
        return None, act, me, None
    if o.get("area") is not None:
        p = _player(cur, o, me)
        c = card_at(obs, o["area"], o.get("index"), p)
        in_play = o["area"] in (A_ACTIVE, A_BENCH)
        return c, (c if in_play else None), p, o["area"]
    return None, None, me, None


def _src_feats(src: dict | None, zone, mine: bool) -> list[float]:
    if not src:
        return [0.0] * (13 + len(ZONES))
    row = vf.table().get(src.get("id"))
    if row:
        f = [1.0, float(row[vf.K_KIND] == POKEMON), float(row[vf.K_KIND] == TRAINER), float(row[vf.K_KIND] == ENERGY),
             row[vf.K_HP] / 350, row[vf.K_PRIZES] / 3, row[vf.K_STAGE] / 2, row[vf.K_RETREAT] / 4,
             min(row[vf.K_DMG], 400) / 400, float(row[vf.K_ABILITY]), float(row[vf.K_ACE]),
             float(row[vf.K_ETYPE] >= 0)]
    else:  # unknown card: what the observation shows
        f = [1.0, float(bool(src.get("maxHp"))), 0.0, 0.0, (src.get("maxHp") or 0) / 350, 0.0, 0.0, 0.0, 0.0,
             0.0, 0.0, 0.0]
    return f + [float(mine)] + [float(zone == z) for z in ZONES]


def _mon_energy(m: dict) -> int:
    return len(m.get("energies") or m.get("energyCards") or [])


def _tgt_feats(obs: dict, tgt: dict | None, p: int, me: int) -> list[float]:
    if not tgt:
        return [0.0] * 12
    pl = obs["current"]["players"][p]
    is_act = any(m is tgt for m in pl.get("active") or [])
    prizes, stage, _, dmg, _ = vf._stats(tgt)
    _, miss = vf._best(tgt, None)
    return [1.0, float(is_act), float(not is_act), float(p == me), (tgt.get("hp") or 0) / 350,
            (tgt.get("hp") or 0) / max(1, tgt.get("maxHp") or 1), prizes / 3, stage / 2,
            min(_mon_energy(tgt), 6) / 6, float(vf._ready(tgt)), miss / 4, min(dmg, 400) / 400]


def _cheapest_miss(m: dict, have: list[int]) -> int:
    costs = [cost for dmg, cost in vf.attacks(m.get("id")) if dmg > 0] or [cost for _, cost in vf.attacks(m.get("id"))]
    return min((vf.missing(have, c) for c in costs), default=4)


def _effects(obs: dict, o: dict, src, tgt, p: int, me: int) -> list[float]:
    cur = obs["current"]
    my, op = cur["players"][me], cur["players"][1 - me]
    my_act = (vf._mons(my.get("active")) or [None])[0]
    op_act = (vf._mons(op.get("active")) or [None])[0]
    pays = completes = useless = evo = ko = wins = dmg = ret_cost = ret_bench = act_ready = pick_ko = 0.0
    t = o.get("type")
    if t == T_ATTACH and tgt and src:
        et = vf.field(src.get("id"), vf.K_ETYPE, -1)
        have = vf._types(tgt)
        before = _cheapest_miss(tgt, have)
        after = _cheapest_miss(tgt, have + [max(et, 0)])
        pays, completes = float(after < before), float(before > 0 and after == 0)
        useless = float(before == 0 or after >= before)
    elif t == T_EVOLVE and tgt and src:
        evo = max(0, vf.field(src.get("id"), vf.K_HP, 0) - (tgt.get("maxHp") or 0)) / 200
    elif t == T_ATTACK and my_act:
        best, _ = vf._best(my_act, op_act)
        dmg = min(best, 400) / 400
        if op_act and best >= (op_act.get("hp") or 0) > 0:
            ko = 1.0
            wins = float(vf._stats(op_act)[0] >= len(my.get("prize") or []) or not vf._mons(op.get("bench")))
    elif t == T_RETREAT and my_act:
        ret_cost = vf._stats(my_act)[2] / 4
        ret_bench = min(max([vf._best(m, op_act)[0] for m in vf._mons(my.get("bench"))], default=0), 400) / 400
        act_ready = float(vf._best(my_act, op_act)[0] > 0)
    if tgt and p != me and my_act and t not in (T_ATTACK, T_RETREAT):
        best, _ = vf._best(my_act, tgt)
        pick_ko = float(best >= (tgt.get("hp") or 0) > 0)
    return [pays, completes, useless, evo, ko, wins, dmg, ret_cost, ret_bench, act_ready, pick_ko]


def _copies(obs: dict, src: dict | None, mine: bool, me: int) -> list[float]:
    """v10: our copies of the source card's id in hand, in play, in the discard; last copy flag."""
    cid = (src or {}).get("id")
    if not mine or cid is None:
        return [0.0] * 4
    pl = obs["current"]["players"][me]

    def count(cards) -> int:
        return sum(1 for c in cards or [] if isinstance(c, dict) and c.get("id") == cid)

    hand = count(pl.get("hand"))
    play = count(pl.get("active")) + count(pl.get("bench"))
    disc = count(pl.get("discard"))
    return [min(hand, 4) / 4, min(play, 4) / 4, min(disc, 4) / 4, float(hand + play == 1)]


def option_features(obs: dict, i: int, me: int | None = None) -> list[float]:
    """The vector of option i of obs['select'] (OPT_NAMES)."""
    sel = obs["select"]
    cur = obs["current"]
    me = cur["yourIndex"] if me is None else me
    o = sel["option"][i]
    n = len(sel["option"])
    src, tgt, p, zone = _source_target(obs, o, me)
    kind = _kind(o, src)
    ctx = sel.get("context")
    f = [float(kind == k) for k in KINDS] + [float(ctx == c) for c in CONTEXTS] + [float(ctx not in CONTEXTS)]
    f += [i / max(1, n - 1), float(i == 0), float(i == n - 1), min(n, 20) / 20]
    src_mine = (src or {}).get("playerIndex", p) == me if src else False
    f += _src_feats(src, zone, src_mine)
    f += _tgt_feats(obs, tgt, p, me)
    f += _effects(obs, o, src, tgt, p, me)
    f += _copies(obs, src, src_mine, me)
    return f


def features(obs: dict, me: int | None = None) -> tuple[list[float], list[list[float]]]:
    """(state vector, one option vector per legal option) for obs['select']."""
    return state_features(obs, me), [option_features(obs, i, me) for i in range(len(obs["select"]["option"]))]


def learnable(obs: dict) -> bool:
    """A decision the policy covers: a single pick (maxCount 1) among 2+ options, in play."""
    sel = obs.get("select")
    cur = obs.get("current")
    return bool(sel and cur and cur.get("players") and sel.get("maxCount") == 1 and (sel.get("minCount") or 0) <= 1
                and len(sel.get("option") or []) >= 2)


def multi_pick(obs: dict) -> bool:
    """A multi-card pick the policy ranks (maxCount 2+ among 2+ options, in play: discards,
    bench and search targets); the agent takes the policy's top k, k from the fallback's count."""
    sel = obs.get("select")
    cur = obs.get("current")
    return bool(sel and cur and cur.get("players") and (sel.get("maxCount") or 0) >= 2
                and len(sel.get("option") or []) >= 2)


# v10 learned pick count: one row per possible count k at a multi-card pick.
CNT_NAMES = ([f"ctx_{c}" for c in CONTEXTS] + ["ctx_other"]
             + ["k", "k_rel", "k_is_min", "k_is_max", "k_frac", "n_options", "min_count", "max_count",
                "basics", "k_over_basics", "pokemon", "ex"])
N_CNT = len(CNT_NAMES)


def count_range(obs: dict) -> list[int]:
    """The counts a multi-card pick allows: minCount .. min(maxCount, options)."""
    sel = obs["select"]
    n = len(sel["option"])
    lo, hi = sel.get("minCount") or 0, min(sel.get("maxCount") or 0, n)
    return list(range(lo, hi + 1)) if hi >= lo else []


def count_features(obs: dict, me: int | None = None) -> list[list[float]]:
    """One vector per count in count_range(obs) (CNT_NAMES): the context, k against the limits and
    the options, and how many options are Basic Pokémon / Pokémon / Pokémon ex (bench picks)."""
    sel, cur = obs["select"], obs["current"]
    me = cur["yourIndex"] if me is None else me
    n = len(sel["option"])
    ks = count_range(obs)
    lo, hi = (ks[0], ks[-1]) if ks else (0, 0)
    basics = mons = exes = 0
    for o in sel["option"]:
        src = _source_target(obs, o, me)[0]
        row = vf.table().get((src or {}).get("id"))
        if row and row[vf.K_KIND] == POKEMON:
            mons += 1
            basics += row[vf.K_STAGE] == 0
            exes += row[vf.K_PRIZES] >= 2
    ctx = sel.get("context")
    head = [float(ctx == c) for c in CONTEXTS] + [float(ctx not in CONTEXTS)]
    return [head + [min(k, 10) / 10, (k - lo) / max(1, hi - lo), float(k == lo), float(k == hi), k / max(1, n),
                    min(n, 20) / 20, min(lo, 10) / 10, min(hi, 10) / 10, min(basics, 10) / 10,
                    float(k > basics), min(mons, 10) / 10, min(exes, 10) / 10] for k in ks]


def covered(obs: dict) -> bool:
    """Any decision the policy ranks: a single pick or a multi-card pick."""
    return learnable(obs) or multi_pick(obs)
