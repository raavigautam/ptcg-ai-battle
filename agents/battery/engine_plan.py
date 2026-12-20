"""V11.6 proposals. Only the staged candidate imports this module."""

from collections import Counter

import battery_plan as base

HEATRAN = 118
SWITCH = 1123


def damage(cards, mon, target, board):
    energy = mon.get("energies") or []
    if mon.get("id") == base.EXCADRILL and energy.count(base.METAL) >= 3:
        return cards.effective(330 if len(energy) >= 5 else 200, mon, target)
    if mon.get("id") == base.GARDEVOIR and base.PSYCHIC in energy:
        return cards.effective(
            50 * sum((m.get("energies") or []).count(base.PSYCHIC) for m in board),
            mon,
            target,
        )
    return cards.best_attack(mon, target)[0]


def proposal(obs, order, features, garde_ids):
    sel = obs["select"]
    ctx = sel.get("context")
    if ctx not in (0, 1, 2, 3, 4, 5, 7, 21) or not order:
        return base.proposal(obs, order, features, garde_ids)
    st = obs["current"]
    me = st["yourIndex"]
    us, them = st["players"][me], st["players"][1 - me]
    active = (us.get("active") or [{}])[0] or {}
    target = (them.get("active") or [{}])[0] or {}
    board = [m for m in (us.get("active") or []) + (us.get("bench") or []) if m]
    ids = Counter(m["id"] for m in board)
    hand = Counter(m["id"] for m in us.get("hand") or [] if m)
    opts = sel["option"]

    def owner(o):
        return me if o.get("playerIndex") is None else o["playerIndex"]

    def card(o):
        return features.card_at(obs, o.get("area") or 2, o.get("index"), owner(o)) or {}

    def recipient(o):
        return (
            features.card_at(obs, o.get("inPlayArea"), o.get("inPlayIndex"), me) or {}
        )

    def pick(i, why):
        return [i], why

    def prior():
        return base.proposal(obs, order, features, garde_ids)

    cards = features.cards
    if ctx == 1 and hand[base.BELDUM] and hand[base.CANDY] and hand[base.METAGROSS]:
        for i in order:
            if card(opts[i]).get("id") == HEATRAN:
                return pick(i, "Heatran lead protects Candy line")
    if ctx == 4 and target.get("hp"):
        pool = [
            i
            for i in order
            if opts[i].get("area") == 5 and owner(opts[i]) == me and card(opts[i])
        ]

        def promotion(i):
            m = card(opts[i])
            hit = damage(cards, m, target, board)
            ko = hit >= target["hp"]
            return (ko, -cards.prize_value(m) if ko else 0, hit)

        if pool:
            i = max(pool, key=promotion)
            if promotion(i)[2] > 0:
                return pick(i, "ready attacker before retreat")
    if ctx == 3 and active and all(owner(o) != me and o.get("area") == 5 for o in opts):

        def gust(i):
            mon = card(opts[i])
            ko = 0 < (mon.get("hp") or 0) <= damage(cards, active, mon, board)
            return (
                ko,
                cards.prize_value(mon) if ko else 0,
                -cards.best_attack(mon, active)[0],
                -cards.energy_count(mon),
                cards.field(mon.get("id"), cards.K_RETREAT),
            )

        if all(card(o) for o in opts):
            return pick(max(order, key=gust), "KO or reduce immediate retaliation")
    if ctx in (2, 5) and all(owner(o) == me for o in opts):
        result = prior()
        picked = result[0] if result else order[: sel["minCount"]]
        kept = []
        have = bool(ids[base.DRILBUR] or ids[base.EXCADRILL])
        for i in picked:
            if card(opts[i]).get("id") == base.DRILBUR:
                if have:
                    continue
                have = True
            kept.append(i)
        if len(kept) < len(picked) and len(kept) >= sel["minCount"]:
            return kept, "reserve Bench space"
        return result
    if ctx == 7 and all(owner(o) == me for o in opts):
        by_id = {card(opts[i]).get("id"): i for i in order}
        if sel["maxCount"] == 1:
            if base.TROLLEY in by_id and len(board) <= 3 and not hand[base.TROLLEY]:
                return pick(by_id[base.TROLLEY], "fill open Bench")
            if (
                SWITCH in by_id
                and not hand[SWITCH]
                and target.get("hp")
                and damage(cards, active, target, board) < target["hp"]
                and any(
                    damage(cards, m, target, board) >= target["hp"]
                    for m in us.get("bench") or []
                    if m
                )
            ):
                return pick(by_id[SWITCH], "Switch into available KO")
            if (
                base.GARDEVOIR in by_id
                and ids[base.KIRLIA]
                and not hand[base.GARDEVOIR]
                and not ids[base.GARDEVOIR]
            ):
                return pick(by_id[base.GARDEVOIR], "complete Kirlia line")
        if (
            sel["maxCount"] == 2
            and not hand[base.CANDY]
            and ids[base.BELDUM] > hand[base.METANG]
            and base.METANG in by_id
        ):
            picks = [i for i in order if card(opts[i]).get("id") == base.METANG][
                : min(2, ids[base.BELDUM] - hand[base.METANG])
            ]
            if len(picks) < 2 and not hand[base.METAGROSS] and base.METAGROSS in by_id:
                picks.append(by_id[base.METAGROSS])
            if len(picks) >= sel["minCount"]:
                return picks, "cover separate Beldum lines"
    if ctx != 0:
        return prior()
    prev = prior()
    if (
        prev
        and prev[1] == "damage threshold"
        and target.get("hp")
        and damage(cards, active, target, board) >= target["hp"]
    ):
        return prev
    blocked = set()
    metang = []
    for i in order:
        o = opts[i]
        if o["type"] not in (7, 8, 9):
            continue
        cid = features.card_at(obs, 2, o.get("index"), me) or {}
        cid = cid.get("id")
        if (
            o["type"] == 7
            and cid == base.DRILBUR
            and (ids[base.DRILBUR] or ids[base.EXCADRILL])
        ):
            blocked.add(i)
        if (
            o["type"] == 9
            and cid == base.METANG
            and not (hand[base.CANDY] and hand[base.METAGROSS])
        ):
            metang.append(i)
        if (
            o["type"] == 9
            and cid == base.EXCADRILL
            and o.get("inPlayArea") == 5
            and not ids[base.METAGROSS]
            and not recipient(o).get("energies")
        ):
            blocked.add(i)
        if (
            o["type"] == 8
            and cid == base.METAL
            and o.get("inPlayArea") == 4
            and active.get("id") == HEATRAN
            and (active.get("energies") or []).count(base.METAL) < 3
            and not ids[base.METAGROSS]
            and not prev
        ):
            return pick(i, "power Active Heatran")
    if (
        metang
        and not ids[base.METAGROSS]
        and (not prev or prev[1] in ("evolve", "manual energy"))
    ):
        return pick(
            max(metang, key=lambda i: opts[i].get("inPlayArea") == 5),
            "protect Metang on Bench",
        )
    if (prev[0][0] if prev and prev[0] else order[0]) in blocked:
        available = [i for i in order if i not in blocked]
        if available:
            return base.proposal(obs, available, features, garde_ids) or pick(
                available[0], "reserve Bench and defer unpowered Mega"
            )
    return prev
