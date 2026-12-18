"""v11 step 3b: the chain. A position folds into attack -> prizes -> race -> win.

docs/strategy/v11.md, 4.1 (layers), 4.2 (damage matrix, wall table), 4.6 (win chance). Pure
Python + numpy, no engine. Called by step 4's whole-turn search at every leaf and by agent/main.py
for the per-turn prediction (LAST_PREDICTION), so it must be fast (target <= 2 ms) and must never
raise.

predict(obs, me, root=None) -> dict, from player `me`'s side:
  damage, ko, prizes   our attack in our coming turn (this turn if it is ours): expected damage to
                       their side, knockout chance, expected prizes taken
  reply_prizes         what they take in the turn after it
  prize_diff           prizes - reply_prizes
  win                  the objective: P(we win the game)
  race, end_risk       the layers behind win; v_direct the value model's own win (4.1's check)
  With `root` (a search leaf `obs` after the opponent's reply, `root` the position searched from):
  damage, ko, prizes and reply_prizes are what the simulator did between root and obs (exact), and
  win / prize_diff look forward from obs.

The attack layer is the damage matrix (matrix()): every attacker of one side against every target
of the other, with the damage after weakness, resistance and the learned wall table, and what the
pairing needs this turn (an energy attachment, a retreat, a gust). Which of those a player actually
manages, and how often a reachable knockout becomes a real one, is learned from the daily
leaderboard data by tools/build_chain_tables.py (heads in chain_tables.json), never written as a
rule. Prizes = knockout chance x the target's prize value. The race turns prizes left and each
side's expected prizes per turn into turns to win, with the non-prize endings (a knockout with an
empty bench behind it, the deck running out). win = sigmoid of a learned blend of the value model's
logit and the race terms; without chain_tables.json the blend is the value model alone, so the
chain never scores leaves worse than v9's search did.

Card numbers come from card_table.json through cards.py (numbers only); chain_tables.json
holds learned numbers and card ids only.
"""

import json
import math
from pathlib import Path

import cards as vf  # v11.2: card numbers (agent/cards.py)

try:  # v11.2: the v11 value model (agent/v11_value.py); without it the race alone gives win
    import v11_value as value_model
except ImportError:  # pragma: no cover - CI always has it
    value_model = None

TABLES_PATH = Path(__file__).with_name("chain_tables.json")
A_ACTIVE, A_BENCH = 4, 5
COND_STOP = ("asleep", "paralyzed")  # an Active with these can't attack or retreat (game-rules.md)

# Feature vector of one side's attack (attack_features): the damage matrix summed up by what each
# pairing needs. Classes: "now" (Active, energy paid, target their Active), "attach" (one energy
# short, an attachment left), "retreat" (a benched attacker, retreat possible), "gust" (a benched
# target, a gust possible).
FEATURES = ["bias", "ko_now", "ko_attach", "ko_retreat", "ko_gust", "ko_any", "dmg_now", "dmg_attach",
            "dmg_retreat", "dmg_gust", "dmg_any", "ko_prizes", "can_attack", "target_hp", "wall_now",
            "their_bench", "hand", "attack_ready_any", "behind"]
CLASSES = ("now", "attach", "retreat", "gust")

# Pre-fit heads (no chain_tables.json yet): placeholders that keep the chain's outputs in range;
# tools/build_chain_tables.py replaces them with heads fitted on daily leaderboard games.
_DEFAULT_KO = {"bias": -2.0, "ko_now": 3.0, "ko_attach": 2.0, "ko_retreat": 1.5, "ko_gust": 1.0}
_DEFAULT_DMG = {"dmg_now": 70.0, "dmg_attach": 40.0, "dmg_retreat": 30.0, "dmg_gust": 10.0}
DEFAULT_RATE = 0.7  # prizes per turn assumed for the turns after the coming one (pre-fit)


def _vec(named: dict) -> list[float]:
    return [float(named.get(n, 0.0)) for n in FEATURES]


DEFAULT_TABLES = {
    "version": 0, "features": FEATURES, "wall": {}, "gust_ids": [], "switch_ids": [],
    "heads": {"ko": _vec(_DEFAULT_KO), "damage": _vec(_DEFAULT_DMG),
              "reply_ko": _vec(_DEFAULT_KO), "reply_damage": _vec(_DEFAULT_DMG)},
    "rate": DEFAULT_RATE,
    # win = sigmoid(blend . [1, logit V, race, instant_win, instant_loss, deck_risk]); with V: V alone
    "blend": [0.0, 1.0, 0.0, 0.0, 0.0, 0.0],
    "blend_no_value": [0.0, 0.0, 0.6, 2.0, -2.0, -2.0],
}
BLEND_NAMES = ["bias", "logit_v", "race", "instant_win", "instant_loss", "deck_risk"]

_tables: dict | None = None


def tables() -> dict:
    """chain_tables.json merged over the pre-fit defaults (loaded once)."""
    global _tables
    if _tables is None:
        t = dict(DEFAULT_TABLES)
        try:
            raw = json.loads(TABLES_PATH.read_text())
            if raw.get("features") == FEATURES:
                t.update({k: v for k, v in raw.items() if k in DEFAULT_TABLES})
        except (OSError, ValueError, AttributeError):
            pass
        t["_gust"] = frozenset(int(c) for c in t.get("gust_ids") or [])
        t["_switch"] = frozenset(int(c) for c in t.get("switch_ids") or [])
        t["_wall"] = {int(k): v for k, v in (t.get("wall") or {}).items()}
        _tables = t
    return _tables


def set_tables(t: dict | None) -> None:
    """Replace the loaded tables (tests and the table builder); None reloads from disk."""
    global _tables
    _tables = None
    if t is not None:
        merged = dict(DEFAULT_TABLES)
        merged.update(t)
        merged["_gust"] = frozenset(int(c) for c in merged.get("gust_ids") or [])
        merged["_switch"] = frozenset(int(c) for c in merged.get("switch_ids") or [])
        merged["_wall"] = {int(k): v for k, v in (merged.get("wall") or {}).items()}
        _tables = merged


# ---------------------------------------------------------------- board helpers

def mons(pl: dict) -> list[dict]:
    return [m for m in [*(pl.get("active") or []), *(pl.get("bench") or [])] if m]


def turn_owner(cur: dict) -> int | None:
    """Whose turn it is: turn 1 is the first player's, turns alternate (None before turn 1)."""
    t, first = cur.get("turn") or 0, cur.get("firstPlayer")
    if t < 1 or first not in (0, 1):
        return None
    return first if t % 2 == 1 else 1 - first


def prize_value(m: dict) -> int:
    """Prizes the opponent takes for knocking it out (1, 2 ex, 3 Mega ex; card table first)."""
    row = vf.table().get(m.get("id"))
    if row and row[vf.K_KIND] == 0 and row[vf.K_PRIZES]:
        return int(row[vf.K_PRIZES])
    return 2 if (m.get("maxHp") or 0) >= 190 else 1


def _types(m: dict) -> list[int]:
    return [e for e in (m.get("energies") or []) if isinstance(e, int)]


def hand_hidden(pl: dict) -> bool:
    """True when we can't see this hand (the opponent's: missing, empty or None cards with a count)."""
    hand = pl.get("hand")
    if hand is None:
        return True
    if any(c is None for c in hand):
        return True
    return not hand and (pl.get("handCount") or 0) > 0


def _hand_energy_types(pl: dict) -> list[int] | None:
    """Types of the energy cards in a hand we can see (special energy as Colorless); None if hidden."""
    if hand_hidden(pl):
        return None
    hand = pl.get("hand") or []
    out = []
    for c in hand:
        cid = (c or {}).get("id")
        if vf.field(cid, vf.K_KIND, -1) == vf.ENERGY:
            t = vf.field(cid, vf.K_ETYPE, -1)
            out.append(t if t is not None and t >= 0 else 0)
    return out


def _hand_ids(pl: dict) -> list:
    return [(c or {}).get("id") for c in pl.get("hand") or [] if c]


def wall_factor(attacker: dict, target: dict) -> float:
    """Learned share of expected damage the target really takes from this class of attacker
    (tools/build_chain_tables.py: observed / expected in daily games, shrunk to 1)."""
    w = tables()["_wall"].get(target.get("id"))
    if not w:
        return 1.0
    return float(w[1] if prize_value(attacker) >= 2 else w[0])


def attack_options(m: dict, target: dict | None, extra: list[int] | None) -> tuple[int, int]:
    """(best damage payable now, best damage payable with one more energy from `extra` types;
    `extra` None = a hidden hand that may hold any energy). After weakness, resistance, wall."""
    have = _types(m)
    now = plus = 0
    atks = vf.attacks(m.get("id"))
    if not atks:  # unknown card: the printed max damage, if the energy count is there
        row = vf.table().get(m.get("id"))
        if row and row[vf.K_KIND] == 0:
            atks = [[row[vf.K_DMG], [0] * int(row[vf.K_MINCOST] or 0)]]
    wf = wall_factor(m, target) if target else 1.0
    for dmg, cost in atks:
        if dmg <= 0:
            continue
        k = vf.missing(have, cost)
        eff = int(vf.effective(dmg, m, target) * wf)
        if k == 0:
            now = max(now, eff)
        elif k == 1 and (extra is None or any(vf.missing(have + [t], cost) == 0 for t in set(extra))):
            plus = max(plus, eff)
    return now, max(now, plus)


# ---------------------------------------------------------------- damage matrix

def matrix(obs: dict, me: int, side: str = "ours", owner_turn: bool | None = None) -> list[dict]:
    """The damage matrix for one coming turn: attackers of `side` ("ours" = player `me`, "theirs"
    = the opponent) against every Pokémon of the other side. `owner_turn` says whether that turn
    is the one in progress (its attachment / retreat flags apply); default: whether the attacker
    owns the current turn. Each entry: attacker, target (area, index), their serials when the
    engine gives them, dmg (expected, after weakness, resistance and the wall table), ko (dmg
    reaches the target's HP), prizes, missing_energy, needs (a subset of attach, retreat, gust)."""
    cur = obs["current"]
    a = me if side == "ours" else 1 - me
    d = 1 - a
    apl, dpl = cur["players"][a], cur["players"][d]
    if owner_turn is None:
        owner_turn = turn_owner(cur) == a
    attached = bool(cur.get("energyAttached")) if owner_turn else False
    retreated = bool(cur.get("retreated")) if owner_turn else False
    extra = [] if attached else _hand_energy_types(apl)
    act = [m for m in apl.get("active") or [] if m]
    stopped = any(apl.get(c) for c in COND_STOP)
    can_retreat = False
    if act and not retreated and not stopped:
        rc = vf.field(act[0].get("id"), vf.K_RETREAT, 1)
        can_retreat = len(act[0].get("energies") or act[0].get("energyCards") or []) >= (rc or 0)
    hidden = hand_hidden(apl)
    hand = set(_hand_ids(apl))
    tb = tables()
    can_switch = hidden or bool(hand & tb["_switch"])
    can_gust = hidden or bool(hand & tb["_gust"])
    attackers = [((A_ACTIVE, 0), m) for m in act] + [((A_BENCH, i), m) for i, m in enumerate(apl.get("bench") or []) if m]
    targets = [((A_ACTIVE, 0), m) for m in dpl.get("active") or [] if m]
    targets += [((A_BENCH, i), m) for i, m in enumerate(dpl.get("bench") or []) if m]
    out = []
    for apos, am in attackers:
        is_act = apos[0] == A_ACTIVE
        if is_act and stopped:
            continue
        if not is_act and not (can_retreat or can_switch):
            continue
        for tpos, tm in targets:
            if tpos[0] != A_ACTIVE and not can_gust:
                continue
            now, plus = attack_options(am, tm, extra)
            best = plus
            if best <= 0:
                continue
            needs = []
            if now < best:
                needs.append("attach")
            if not is_act:
                needs.append("retreat" if can_retreat else "switch")
            if tpos[0] != A_ACTIVE:
                needs.append("gust")
            hp = tm.get("hp") or 0
            out.append({"attacker": apos, "target": tpos, "serial_a": am.get("serial"), "serial_t": tm.get("serial"),
                        "dmg": best, "ko": best >= hp > 0, "prizes": prize_value(tm),
                        "missing_energy": 0 if now >= best else 1, "needs": needs, "hp": hp})
    return out


def walls(obs: dict, me: int) -> dict:
    """{(our attacker key, their target key): expected damage}; a key is the serial or (area, index)."""
    return {(e["serial_a"] if e["serial_a"] is not None else e["attacker"],
             e["serial_t"] if e["serial_t"] is not None else e["target"]): e["dmg"] for e in matrix(obs, me)}


def _class(needs: list[str]) -> str:
    if "gust" in needs:
        return "gust"
    if "retreat" in needs or "switch" in needs:
        return "retreat"
    return "attach" if "attach" in needs else "now"


def attack_features(obs: dict, me: int, side: str = "ours", owner_turn: bool | None = None) -> tuple[list[float], dict]:
    """FEATURES for one side's coming attack, and the best knockout target's prize value."""
    cur = obs["current"]
    a = me if side == "ours" else 1 - me
    apl, dpl = cur["players"][a], cur["players"][1 - a]
    entries = matrix(obs, me, side, owner_turn)
    f = dict.fromkeys(FEATURES, 0.0)
    f["bias"] = 1.0
    ko_pz = 0
    for e in entries:
        c = _class(e["needs"])
        hp = e["hp"] or 1
        dmg = min(e["dmg"], hp) / 100.0
        if c != "gust" and e["target"][0] != A_ACTIVE:
            continue
        f[f"dmg_{c}"] = max(f[f"dmg_{c}"], dmg)
        f["dmg_any"] = max(f["dmg_any"], dmg)
        if e["ko"]:
            f[f"ko_{c}"] = 1.0
            f["ko_any"] = 1.0
            ko_pz = max(ko_pz, e["prizes"])
    f["ko_prizes"] = ko_pz / 3
    own_turn1 = (cur.get("turn") or 0) == 1 and turn_owner(cur) == a
    f["can_attack"] = 0.0 if own_turn1 else 1.0
    t_act = [m for m in dpl.get("active") or [] if m]
    f["target_hp"] = (t_act[0].get("hp") or 0) / 100 if t_act else 0.0
    a_act = [m for m in apl.get("active") or [] if m]
    if a_act and t_act:
        printed = max([dmg for dmg, cost in vf.attacks(a_act[0].get("id")) if vf.missing(_types(a_act[0]), cost) == 0]
                      + [0])
        f["wall_now"] = 1.0 if printed > 0 and attack_options(a_act[0], t_act[0], [])[0] == 0 else 0.0
    f["their_bench"] = len([m for m in dpl.get("bench") or [] if m]) / 5
    f["hand"] = min(apl.get("handCount") or len(apl.get("hand") or []), 10) / 10
    f["attack_ready_any"] = 1.0 if entries else 0.0
    f["behind"] = (len(apl.get("prize") or []) - len(dpl.get("prize") or [])) / 6
    return [f[n] for n in FEATURES], {"ko_prizes": ko_pz or _active_prizes(dpl)}


def _active_prizes(pl: dict) -> int:
    act = [m for m in pl.get("active") or [] if m]
    return prize_value(act[0]) if act else 1


def _dot(w, x) -> float:
    return sum(a * b for a, b in zip(w, x, strict=False))


def sigmoid(z: float) -> float:
    z = max(-30.0, min(30.0, z))
    return 1.0 / (1.0 + math.exp(-z))


def logit(p: float) -> float:
    p = min(1 - 1e-4, max(1e-4, p))
    return math.log(p / (1 - p))


# ---------------------------------------------------------------- the layers

def attack_layer(obs: dict, me: int) -> dict:
    """Our coming attack and their reply, from the matrix and the learned heads."""
    ours_now = turn_owner(obs["current"]) == me
    x, xi = attack_features(obs, me, "ours", owner_turn=ours_now)
    # their reply: in their turn (a fresh attachment and retreat unless that turn is in progress)
    y, yi = attack_features(obs, me, "theirs", owner_turn=not ours_now)
    return apply_heads(x, xi["ko_prizes"], y, yi["ko_prizes"])


def apply_heads(x: list[float], x_prizes: float, y: list[float], y_prizes: float) -> dict:
    h = tables()["heads"]
    ko = sigmoid(_dot(h["ko"], x)) if x[FEATURES.index("can_attack")] else 0.0
    dmg = max(0.0, _dot(h["damage"], x)) if ko > 0 else 0.0
    rko = sigmoid(_dot(h["reply_ko"], y))
    rdmg = max(0.0, _dot(h["reply_damage"], y))
    return {"damage": dmg, "ko": ko, "prizes": ko * x_prizes, "reply_ko": rko, "reply_damage": rdmg,
            "reply_prizes": rko * y_prizes}


def race_facts(obs: dict, me: int) -> dict:
    """The board facts the race reads (small, so the table builder can keep them per turn)."""
    cur = obs["current"]
    my, op = cur["players"][me], cur["players"][1 - me]
    return {"my_need": len(my.get("prize") or []), "op_need": len(op.get("prize") or []),
            "ours_next": turn_owner(cur) != 1 - me,
            "op_bench": len([m for m in op.get("bench") or [] if m]),
            "my_bench": len([m for m in my.get("bench") or [] if m]), "my_deck": my.get("deckCount") or 0}


def race_layer(obs: dict | None, me: int, att: dict, facts: dict | None = None) -> dict:
    """Turns each side needs to take its last prize, at the coming turn's expected prizes and then
    the learned steady rate, plus the endings that skip prizes (a knockout with an empty bench
    behind it, the deck running out)."""
    f = facts if facts is not None else race_facts(obs, me)
    rate = float(tables().get("rate") or DEFAULT_RATE)

    def turns(need, first):
        if need <= 0:
            return 0.0
        if first >= need:
            return 1.0
        return 1.0 + (need - first) / max(rate, 0.05)

    my_turns, op_turns = turns(f["my_need"], att["prizes"]), turns(f["op_need"], att["reply_prizes"])
    race = (op_turns - my_turns) + (0.5 if f["ours_next"] else -0.5)
    instant_win = att["ko"] if not f["op_bench"] else 0.0
    instant_loss = att["reply_ko"] if not f["my_bench"] else 0.0
    deck_risk = 1.0 if f["my_deck"] <= 1 else (0.5 if f["my_deck"] < min(my_turns, 6) else 0.0)
    return {"my_need": f["my_need"], "op_need": f["op_need"], "my_turns": round(my_turns, 3),
            "op_turns": round(op_turns, 3), "my_rate": round(att["prizes"], 3), "op_rate": round(att["reply_prizes"], 3),
            "race": max(-6.0, min(6.0, race)), "instant_win": instant_win, "instant_loss": instant_loss,
            "deck_risk": deck_risk}


def direct_value(obs: dict, me: int) -> float | None:
    model = value_model.get() if value_model is not None else None
    if model is None:
        return None
    try:
        return float(model.value(obs, me))
    except Exception:  # noqa: BLE001 - the check model must never break a prediction
        return None


def blend_inputs(v: float | None, race: dict) -> list[float]:
    return [1.0, logit(v) if v is not None else 0.0, race["race"], race["instant_win"], race["instant_loss"],
            race["deck_risk"]]


def win_layer(v: float | None, race: dict) -> float:
    tb = tables()
    w = tb["blend"] if v is not None else tb["blend_no_value"]
    return sigmoid(_dot(w, blend_inputs(v, race)))


def _decided(cur: dict, me: int) -> float | None:
    res = cur.get("result", -1)
    if res is None or res < 0:
        return None
    return 0.5 if res == 2 else (1.0 if res == me else 0.0)


# ---------------------------------------------------------------- root -> leaf (exact)

def _counters(pl: dict) -> int:
    return sum(max(0, (m.get("maxHp") or 0) - (m.get("hp") or 0)) for m in mons(pl))


def _lineage(m: dict) -> set:
    return {m.get("id"), *((c or {}).get("id") for c in m.get("preEvolution") or [])}


def vanished(before: dict, after: dict) -> list[dict]:
    """Pokémon in play in `before` and gone in `after` (tools/turn_metrics.py's rule: serials, else
    card ids through preEvolution)."""
    b, a = mons(before), mons(after)
    if b and all("serial" in m for m in b + a):
        left = {m["serial"] for m in a}
        return [m for m in b if m["serial"] not in left]
    pool = [_lineage(m) for m in a]
    gone = []
    for m in b:
        hit = next((i for i, lin in enumerate(pool) if m.get("id") in lin), None)
        if hit is None:
            gone.append(m)
        else:
            pool.pop(hit)
    return gone


def realized(root: dict, leaf: dict, me: int) -> dict:
    """What happened between two positions, from `me`'s side (the labels step 1 scores)."""
    r, l_ = root["current"]["players"], leaf["current"]["players"]
    gone = vanished(r[1 - me], l_[1 - me])
    dmg = max(0, _counters(l_[1 - me]) - _counters(r[1 - me]) + sum(m.get("hp") or 0 for m in gone))
    prizes = len(r[me].get("prize") or []) - len(l_[me].get("prize") or [])
    reply = len(r[1 - me].get("prize") or []) - len(l_[1 - me].get("prize") or [])
    return {"damage": float(dmg), "ko": 1.0 if gone else 0.0, "prizes": float(max(0, prizes)),
            "reply_prizes": float(max(0, reply))}


# ---------------------------------------------------------------- predict

def predict(obs: dict, me: int, root: dict | None = None) -> dict:
    """The chain's prediction from `me`'s side (module docstring). Never raises."""
    try:
        cur = obs["current"]
        done = _decided(cur, me)
        if done is not None:
            out = {"win": done, "prize_diff": 0.0, "damage": 0.0, "ko": 0.0, "prizes": 0.0, "reply_prizes": 0.0,
                   "v_direct": done}
            if root is not None:
                out.update(realized(root, obs, me))
                out["prize_diff"] = out["prizes"] - out["reply_prizes"]
            return out
        att = attack_layer(obs, me)
        race = race_layer(obs, me, att)
        v = direct_value(obs, me)
        win = win_layer(v, race)
        out = {"win": win, "prize_diff": att["prizes"] - att["reply_prizes"], "damage": att["damage"], "ko": att["ko"],
               "prizes": att["prizes"], "reply_prizes": att["reply_prizes"], "v_direct": v,
               "race": {k: race[k] for k in ("my_need", "op_need", "my_rate", "op_rate", "my_turns", "op_turns")},
               "end_risk": {"empty_board_win": race["instant_win"], "empty_board_loss": race["instant_loss"],
                            "deck_out": race["deck_risk"]}}
        if root is not None:
            out.update(realized(root, obs, me))
            out["prize_diff"] = out["prizes"] - out["reply_prizes"]
        return out
    except Exception as e:  # noqa: BLE001 - a prediction must never cost a move
        v = None
        try:
            v = direct_value(obs, me)
        except Exception:  # noqa: BLE001, S110
            pass
        w = 0.5 if v is None else v
        return {"win": w, "prize_diff": 0.0, "damage": 0.0, "ko": 0.0, "prizes": 0.0, "reply_prizes": 0.0,
                "v_direct": v, "error": f"{type(e).__name__}: {str(e)[:60]}"}


def predict_many(leaves: list[dict], me: int, root: dict | None = None) -> list[dict]:
    """predict() for several leaves (one call per leaf for now; the value model batches later)."""
    return [predict(o, me, root) for o in leaves]
