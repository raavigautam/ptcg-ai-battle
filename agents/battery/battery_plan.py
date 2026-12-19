"""V11.4 owner playbook proposals. Return None whenever the learned policy should lead."""

from collections import Counter

BELDUM, METANG, METAGROSS = 639, 640, 641
DRILBUR, EXCADRILL = 1387, 1406
RALTS, KIRLIA, GARDEVOIR = 745, 746, 747
GENESECT, LATIAS = 547, 184
PETREL, POFFIN, TROLLEY, CANDY = 1219, 1086, 1126, 1079
PSYCHIC, METAL = 5, 8
UNDERMINE, DRILLING = 1747, 1748


def energy_need(mon, energy):
    """Prioritize the next threshold without spending a fourth typed slot unnecessarily."""
    e = mon.get("energies") or []
    cid = mon.get("id")
    if cid == EXCADRILL:
        if energy == METAL and e.count(METAL) < 3:
            return 100 + len(e)
        if e.count(METAL) >= 3 and len(e) < 5:
            return 96 + len(e)
        if len(e) < 5 and len(e) - e.count(METAL) < 2:
            return 74
    if cid in (GARDEVOIR, KIRLIA, RALTS) and energy == PSYCHIC and PSYCHIC not in e:
        return 98 if cid == GARDEVOIR else 62
    if cid in (BELDUM, METANG, METAGROSS) and len(e) < 3:
        if energy == METAL and METAL not in e:
            return 83
        if METAL in e or len(e) < 2:
            return 72
    if cid == DRILBUR and energy == METAL and e.count(METAL) < 3:
        return 78
    return 0


def proposal(obs, order, features, garde_ids):
    sel = obs["select"]
    ctx = sel.get("context")
    opts = sel["option"]
    if not opts or sel["maxCount"] < 1:
        return None
    if ctx == 41:
        return next(
            (([i], "choose second") for i, o in enumerate(opts) if o["type"] == 2), None
        )
    if ctx not in (0, 1, 2, 5, 7, 21, 22):
        return None
    st = obs["current"]
    me = st["yourIndex"]
    us, them = st["players"][me], st["players"][1 - me]
    active = us.get("active") or []
    board = [m for m in active + (us.get("bench") or []) if m]
    ids = Counter(m["id"] for m in board)
    hand = Counter(c["id"] for c in us.get("hand") or [] if c)
    attacker = (active or [{}])[0] or {}
    target = (them.get("active") or [{}])[0] or {}
    psychic = sum((m.get("energies") or []).count(PSYCHIC) for m in board)

    def basic(cid):
        if cid == BELDUM:
            return (110, 85, 0)[min(2, ids[BELDUM] + ids[METANG] + ids[METAGROSS])]
        if cid == DRILBUR and not (ids[DRILBUR] + ids[EXCADRILL]):
            return 100
        if cid == RALTS and not (ids[RALTS] + ids[KIRLIA] + ids[GARDEVOIR]):
            return 90
        if cid == GENESECT and not ids[cid]:
            return 95
        return 0

    def card(o):
        if o.get("playerIndex", me) != me:
            return {}
        return features.card_at(obs, o.get("area"), o.get("index"), me) or {}

    if ctx in (1, 2, 5, 7, 21, 22):
        if any(o.get("playerIndex", me) != me for o in opts):
            return None
        cards = [card(o) for o in opts]

        def value(c):
            cid = c.get("id")
            if ctx == 1:
                return {DRILBUR: 110, BELDUM: 80, RALTS: 65, LATIAS: 55}.get(cid, 0)
            if ctx in (2, 5):
                return basic(cid)
            if ctx == 21:
                energy = (sel.get("contextCard") or {}).get("id")
                if energy in (METAL, PSYCHIC):
                    return energy_need(c, energy)
                return 0
            if ctx == 22:
                return 85 if cid in (METAL, PSYCHIC) and not hand[cid] else 0
            if hand[cid]:
                return 0
            if cid == TROLLEY and len(board) <= 3:
                return 125
            if cid == CANDY and ids[BELDUM] and (hand[METAGROSS] or ids[GENESECT]):
                return 120
            if cid == METAGROSS and (ids[METANG] or ids[BELDUM] and hand[CANDY]):
                return 118
            if cid == METANG and ids[BELDUM] and not hand[CANDY]:
                return 110
            if cid == EXCADRILL and ids[DRILBUR]:
                return 106
            if cid == METAGROSS and ids[BELDUM]:
                return 94
            if cid == POFFIN and len(board) <= 3:
                return 88
            return 0

        picks = []
        for _ in range(min(sel["maxCount"], len(opts))):
            best = max(
                (i for i in order if i not in picks), key=lambda i: value(cards[i])
            )
            if value(cards[best]) <= 0:
                break
            picks.append(best)
            cid = cards[best]["id"]
            if ctx in (2, 5):
                ids[cid] += 1
            else:
                hand[cid] += 1
        if picks and len(picks) >= sel["minCount"]:
            return picks, {
                1: "lead",
                2: "bench",
                5: "bench",
                7: "find combo",
                21: "power attacker",
                22: "energy mix",
            }[ctx]
        return None

    priorities = {}

    def offer(i, score, why):
        priorities[i] = (score, why)

    for i in order:
        o = opts[i]
        kind = o["type"]
        if kind == 13:
            attack = o.get("attackId")
            cid = attacker.get("id")
            damage = 0
            if cid == EXCADRILL and attack == DRILLING:
                damage = 330 if len(attacker.get("energies") or []) >= 5 else 200
            if (
                cid == GARDEVOIR
                and attack == garde_ids.get("damage")
                and attack is not None
            ):
                damage = 50 * psychic
            if damage:
                damage = features.cards.effective(damage, attacker, target)
                ko = 0 < target.get("hp", 0) <= damage
                lethal = ko and (
                    features.cards.prize_value(target) >= len(us.get("prize") or [])
                    or not them.get("bench")
                )
                offer(i, 200 if lethal else 88 if ko else 42, "damage threshold")
            if (
                cid == GARDEVOIR
                and attack is not None
                and attack == garde_ids.get("spread")
                and len(board) >= 3
                and psychic < 6
            ):
                offer(i, 50, "spread Psychic")
        if kind == 10:
            cid = card(o).get("id")
            if cid == GENESECT and (ids[BELDUM] or ids[METANG] or ids[DRILBUR]):
                offer(i, 106, "Metallic Signal")
            if cid == METAGROSS and any(
                energy_need(m, e) > 0
                for m in board
                if m["id"] in (641, 640, 639, 1406, 745, 746, 747)
                for e in (METAL, PSYCHIC)
            ):
                offer(i, 95, "X-Boot")
        if kind not in (7, 8, 9):
            continue
        src = features.card_at(obs, 2, o.get("index"), me) or {}
        cid = src.get("id")
        if kind == 9 and cid in (METAGROSS, EXCADRILL, METANG, KIRLIA, GARDEVOIR):
            if cid == METANG and hand[METAGROSS] and hand[CANDY]:
                continue
            offer(i, 112 if cid in (METAGROSS, EXCADRILL) else 92, "evolve")
        if kind == 8 and cid in (METAL, PSYCHIC):
            tgt = (
                features.card_at(obs, o.get("inPlayArea"), o.get("inPlayIndex"), me)
                or {}
            )
            score = energy_need(tgt, cid)
            if score:
                offer(i, 62 + score / 5, "manual energy")
        if kind == 7:
            if cid == TROLLEY and len(board) <= 4:
                offer(i, 135, "Trolley setup")
            elif cid == POFFIN and len(board) <= 4:
                offer(i, 118, "Poffin setup")
            elif cid == PETREL and (
                len(board) <= 3 or ids[BELDUM] and not hand[CANDY] and hand[METAGROSS]
            ):
                offer(i, 115, "Petrel setup")
            elif cid == CANDY and ids[BELDUM] and hand[METAGROSS]:
                offer(i, 125, "Candy into Metagross")
            elif basic(cid):
                offer(i, 100 + basic(cid) / 10, "bench engine")
    if priorities:
        i = max(priorities, key=lambda j: priorities[j][0])
        return [i], priorities[i][1]
    return None
