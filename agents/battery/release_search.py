"""V11.4 search helpers used only in the staged Battery release."""

import random
import time


def winning_routes(obs, cards):
    """Nominate legal first steps. The simulator verifies the actual finish."""
    sel = obs["select"]
    if sel.get("context") != 0 or sel["maxCount"] != 1:
        return []
    cur = obs["current"]
    me = cur["yourIndex"]
    us, them = cur["players"][me], cur["players"][1 - me]
    active = (us.get("active") or [None])[0]
    target = (them.get("active") or [None])[0]
    if not active or not target or not us.get("prize"):
        return []
    need = len(us["prize"])
    bench = [m for m in us.get("bench") or [] if m]
    psychic = sum((m.get("energies") or []).count(5) for m in [active, *bench])

    def wins(mon, defender, extra=None):
        if not defender or cards.prize_value(defender) < need:
            return False
        energy = list(mon.get("energies") or [])
        if extra:
            energy.append(extra)
        if mon["id"] == 1406 and energy.count(8) >= 3:
            damage = cards.effective(330 if len(energy) >= 5 else 200, mon, defender)
        elif mon["id"] == 747 and 5 in energy:
            damage = cards.effective(50 * (psychic + int(extra == 5)), mon, defender)
        elif extra:
            return False
        else:
            damage = cards.best_attack(mon, defender)[0]
        return 0 < defender.get("hp", 0) <= damage

    routes = []
    hand = us.get("hand") or []
    for i, opt in enumerate(sel["option"]):
        kind = opt["type"]
        idx = opt.get("index")
        if kind == 12 and any(wins(m, target) for m in bench):
            routes.append([i])
        if kind not in (7, 8) or not isinstance(idx, int) or not 0 <= idx < len(hand):
            continue
        cid = (hand[idx] or {}).get("id")
        if (
            kind == 8
            and cid in (5, 8)
            and opt.get("inPlayArea") == 4
            and wins(active, target, cid)
            and not wins(active, target)
        ):
            routes.append([i])
        if kind == 7 and cid == 1123 and any(wins(m, target) for m in bench):
            routes.append([i])
        if (
            kind == 7
            and cid == 1182
            and any(wins(active, m) for m in them.get("bench") or [])
        ):
            routes.append([i])
    return routes


def confirm(run, obs, ctx, candidates, start, deadline, rng, info):
    """Screen once. Reset candidate indices and statistics before independent scoring."""
    seed = rng.getrandbits(128)
    screen = {"errors": {}}
    move, screen = run(
        obs, ctx, candidates, start, start + (deadline - start) / 2, rng, screen
    )
    default = candidates[0]
    if move is None or move == default or screen["errors"]:
        screen["confirmation"] = "no challenger"
        return move, screen
    info.update(
        confirmation="fresh",
        screen_gain=screen.get("diff"),
        screen_worlds=screen.get("worlds"),
        screen_candidates=candidates,
        screen_ms=screen.get("ms"),
    )
    chosen, result = run(
        obs,
        ctx,
        [default, move],
        time.perf_counter(),
        deadline,
        random.Random(seed),
        info,
    )
    for key in (
        "steps",
        "leaves",
        "leaf_errors",
        "policy_errors",
        "invalid",
        "lines",
        "replies",
        "goal_replies",
        "worst_goal",
        "worst_greedy",
        "worst_sampled",
        "reply_spread",
        "cache_hits",
        "leaf_ms",
        "step_ms",
        "policy_ms",
        "reply_generic",
        "ours_generic",
    ):
        result[key] = result.get(key, 0) + screen.get(key, 0)
    result["ms"] = round(1000 * (time.perf_counter() - start), 1)
    result["fresh_pairs"] = result.get("pairs", {}).get("1", 0)
    result["confirmed"] = chosen == move and not result["errors"]
    if result["fresh_pairs"]:
        means = result["means"]
        result["fresh_gain"] = round(means["1"] - means["0"], 4)
    return (chosen if result["confirmed"] else default), result


def split_prizes(prediction, root, boundary, leaf, player):
    """Leave missing snapshots unknown. Avoid counting checkup HP loss as attack damage."""
    states = [s.get("current", {}).get("players") for s in (root, boundary, leaf)]
    if not all(states):
        return prediction
    result = dict(prediction)
    for side, before, after, key in (
        (player, 0, 1, "turn_prizes"),
        (1 - player, 1, 2, "reply_turn_prizes"),
    ):
        a = states[before][side].get("prize")
        b = states[after][side].get("prize")
        if a is not None and b is not None:
            result[key] = max(0, len(a) - len(b))
    return result
