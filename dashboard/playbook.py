"""Battery deck diagnostics from recorded decisions. No changes to live play."""

from collections import Counter, defaultdict

RUNS = {
    "matched": ("20261219-153215_06ffaa7b-18bf-49", 113, "Matched search"),
    "pilot": ("20261219-152801_9ae597d1-c454-4f", 127, "Initial pilot"),
}
LABELS = {
    "beldum": "Two Beldum on our first turn",
    "board": "Two Beldum, Drilbur, Ralts and Genesect together on turn one",
    "petrel": "Petrel followed by Trolley on the same turn",
    "genesect": "Metallic Signal selected",
    "early": "Metagross by our second turn",
    "metagross": "Metagross reached play",
    "boot": "X-Boot selected",
    "double": "X-Boot selected twice in one turn",
    "recycle": "Recycler before X-Boot on the same turn",
    "exc": "Mega Excadrill reached play",
    "loaded": "Excadrill with three Metal and five total Energy",
    "gard": "Mega Gardevoir reached play",
    "psychic": "Gardevoir with Psychic attached and six Psychic in play",
    "dual": "Both Mega lines in play together",
    "danger": "Benched Mega while the opponent needs three or fewer Prizes",
    "switch": "Switch played with an Evolution Active",
    "three": "Three Prizes twice",
    "two": "Two Prizes three times",
    "blank": "Lost without taking a Prize",
}
ACTIONS = {
    641: "X-Boot",
    547: "Metallic Signal",
    1126: "Precious Trolley",
    1079: "Rare Candy",
    1086: "Buddy-Buddy Poffin",
}


def source(option, player):
    kind = option.get("type")
    if kind == 7:
        zone = "hand"
    elif kind == 10:
        zone = {4: "active", 5: "bench"}.get(option.get("area"))
    else:
        return None
    cards = player.get(zone) or []
    i = option.get("index", 0)
    if isinstance(i, int) and 0 <= i < len(cards):
        return (cards[i] or {}).get("id")
    return None


def inspect_game(lines):
    result = lines[-1]
    seat = result["a_seat"]
    if result["event"] != "result" or seat not in (0, 1):
        raise ValueError("Missing seat")
    turns = set()
    first = None
    step = -1
    flags = {}
    offered = {}
    played = defaultdict(Counter)
    gains = []
    remaining = 6
    final = False
    for row in lines:
        event = row["event"]
        if event not in ("decision", "final"):
            continue
        step += 1
        state = row["obs"]["current"]
        us = state["players"][seat]
        if event == "final":
            final = True
        if event == "decision" and row["obs"]["select"]["context"] != 0:
            continue
        left = len(us["prize"] or [])
        if left < remaining:
            gains.append(remaining - left)
        remaining = left
        if event == "final":
            continue
        if first is None:
            first = row["player"]
        if row["player"] != seat:
            continue
        turn = state["turn"]
        turns.add(turn)
        active = us.get("active") or []
        bench = us.get("bench") or []
        board = active + bench
        ids = Counter(m["id"] for m in board)

        def mark(name, condition, position=step):
            if condition:
                flags.setdefault(name, position)

        mark("beldum", len(turns) == 1 and ids[639] >= 2)
        mark(
            "board",
            len(turns) == 1 and ids[639] >= 2 and all(ids[c] for c in (1387, 745, 547)),
        )
        mark("early", len(turns) <= 2 and ids[641])
        mark("metagross", ids[641])
        mark("exc", ids[1406])
        mark("gard", ids[747])
        mark("dual", ids[747] and ids[1406])
        mark(
            "danger",
            len(state["players"][1 - seat]["prize"] or []) <= 3
            and any(m["id"] in (747, 1406) for m in bench),
        )
        psychic = sum((m.get("energies") or []).count(5) for m in board)
        for m in board:
            energy = m.get("energies") or []
            mark(
                "loaded", m["id"] == 1406 and len(energy) >= 5 and energy.count(8) >= 3
            )
            mark("psychic", m["id"] == 747 and 5 in energy and psychic >= 6)
        actions = played[turn]
        for i, opt in enumerate(row["obs"]["select"]["option"]):
            cid = source(opt, us)
            if cid in ACTIONS:
                offered.setdefault((turn, cid), step)
            if i not in row["choice"] or cid is None:
                continue
            actions[cid] += 1
            mark("petrel", cid == 1126 and actions[1219])
            mark("genesect", cid == 547)
            mark("boot", cid == 641)
            mark("double", cid == 641 and actions[641] >= 2)
            mark("recycle", cid == 641 and actions[1139])
            mark(
                "switch",
                cid == 1123
                and active
                and active[0]["id"] in (640, 641, 746, 747, 1406),
            )
    if not final or first is None:
        raise ValueError("Incomplete game")
    won = result["winner"] == seat
    if gains == [3, 3]:
        flags["three"] = step
    if gains == [2, 2, 2]:
        flags["two"] = step
    if result["winner"] == 1 - seat and remaining == 6:
        flags["blank"] = step
    misses = {}
    for (turn, cid), i in offered.items():
        if not played[turn][cid]:
            misses.setdefault(str(cid), i)
    return {
        "order": "first" if first == seat else "second",
        "won": won,
        "flags": flags,
        "misses": misses,
        "offered": sorted({str(cid) for _, cid in offered}),
    }


def aggregate(rows):
    counts = Counter()
    examples = defaultdict(list)
    for stem, game in rows:
        counts["games"] += 1
        counts[game["order"]] += 1
        counts[game["order"] + "_wins"] += int(game["won"])
        counts["wins"] += int(game["won"])
        for key in game["offered"]:
            counts["offered_" + key] += 1
        for key, index in {**game["flags"], **game["misses"]}.items():
            counts[key] += 1
            examples[key].append([stem, index, game["won"]])
    return {"counts": dict(counts), "examples": dict(examples)}
