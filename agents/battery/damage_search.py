"""Candidate C. Score attack windows, including resolution prompts and spread."""


def board(player):
    return [m for zone in ("active", "bench") for m in player.get(zone) or [] if m]


def prizes(before, after, seat):
    return max(0, len(before[seat]["prize"]) - len(after[seat]["prize"]))


def effective(before, after, attacker):
    pool = board(after[1 - attacker])
    removed = 0
    missing = []
    for old in board(before[1 - attacker]):
        serial = old.get("serial")
        for i, new in enumerate(pool):
            if serial is not None and new.get("serial") is not None:
                match = serial == new["serial"]
            else:
                match = old["id"] in [
                    new["id"],
                    *(m.get("id") for m in new.get("preEvolution") or [] if m),
                ]
            if match:
                pool.pop(i)
                hp = max(0, old["hp"])
                change = hp - new["hp"] + new.get("maxHp", 0) - old.get("maxHp", 0)
                removed += min(hp, max(0, change))
                break
        else:
            missing.append(max(0, old["hp"]))
    return removed + sum(sorted(missing)[: prizes(before, after, attacker)])


def evaluate(outgoing, incoming, taken, lost, win, terminal):
    total = sum(outgoing)
    received = sum(incoming)
    hits = sum(v > 0 for v in outgoing)
    utility = (
        0.55 * min(1, total / 1320)
        + 0.10 * (1 - min(1, received / 1320))
        + 0.15 * (6 + taken - lost) / 12
        + 0.10 * hits / 4
        + 0.10 * win
    )
    score = win if terminal else 0.01 + 0.98 * utility
    metrics = {
        "win": win,
        "utility": score,
        "effective_damage": total,
        "incoming_damage": received,
        "damaging_turns": hits,
        "taken": taken,
        "conceded": lost,
        "terminal": int(terminal),
    }
    for i in range(4):
        metrics[f"dealt_{i}"] = outgoing[i]
        metrics[f"received_{i}"] = incoming[i]
    return score, metrics, []


def rollout(s, st, choice, engine):
    root = s.obs["current"]["players"]
    damage = [[0] * 4 for _ in range(2)]
    previous = s.obs
    first = s.obs["current"].get("firstPlayer")
    start = s.turn + int(
        getattr(engine, "shared", False)
        and first is not None
        and (first ^ ((s.turn - 1) % 2)) != s.me
    )
    window = None
    for _ in range(engine.MAX_STEPS):
        s._check_time()
        cur = previous["current"]
        offset = cur["turn"] - start
        sel = previous["select"]
        if (
            offset >= 0
            and sel.get("context") == 0
            and choice
            and sel["option"][choice[0]]["type"] == engine.T_ATTACK
        ):
            window = cur["players"]
        d = engine._to_dict(st.observation)
        turn, who, result = engine._cur(d)
        players = d["current"]["players"]
        if window is not None and (turn != cur["turn"] or result >= 0):
            side = offset % 2
            damage[side][offset // 2] += effective(window, players, s.me ^ side)
            window = None
        if result >= 0 or turn >= start + 8:
            win, _ = s.score(st)
            s._check_time()
            return evaluate(
                *damage,
                prizes(root, players, s.me),
                prizes(root, players, 1 - s.me),
                win,
                result >= 0,
            )
        if who == s.me:
            choice = s._ask(s.ours, d)
        else:
            choice, _ = s._theirs_choice(d, who, "sampled")
        s._check_time()
        previous = d
        st = s.step(st, choice)
    raise engine.OutOfTime
