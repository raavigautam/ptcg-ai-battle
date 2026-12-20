"""Railway-only fixed-action audit. Score the same worlds under both confirmation rules."""

import json
import random
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import battery_guard
from battery_observer import replace_once

# episode, zero-based game and decision, alternative option, actual END option
CASES = {"131198557": [(1, 22, 5, 6)], "131197271": [(2, 27, 0, 8), (2, 72, 0, 1)]}


def stage(folder):
    battery_guard.stage(folder)
    path = folder / "chain.py"
    code = replace_once(
        path.read_text(),
        "        win = win_layer(v, race)",
        """        win = win_layer(v, race)
        weights = tables()["blend" if v is not None else "blend_no_value"]
        terms = dict(zip(BLEND_NAMES, [a*b for a,b in zip(weights, blend_inputs(v, race))]))""",
    )
    code = replace_once(
        code, '        out = {"win": win,', '        out = {"terms": terms, "win": win,'
    )
    compile(code, str(path), "exec")
    path.write_text(code)
    path = folder / "battery_v114_search.py"
    code = replace_once(
        path.read_text(),
        "            pred = dict(pred)",
        """            pred = dict(pred)
            pred["worst"] = kind
            pred["replies"] = {name: val for name,(val,_) in outs}""",
    )
    code = replace_once(
        code,
        "        theirs_model, missed = 0, False",
        "        attacks = []\n        theirs_model, missed = 0, False",
    )
    code = replace_once(
        code,
        "            st = self.step(st, ch)\n        win, pred = self.score(st)",
        """            if who != self.me and d["select"].get("context") == 0:
                for i in ch:
                    option = d["select"]["option"][i]
                    if option.get("type") == 13:
                        attacks.append(option.get("attackId"))
            st = self.step(st, ch)
        win, pred = self.score(st)
        pred = dict(pred, attacks=attacks)""",
    )
    code = replace_once(
        code,
        "        return release_search.split_prizes(pred, self.obs, boundary, leaf, self.me)",
        """        pred = dict(pred)
        for prefix, position in (("before", boundary), ("after", leaf)):
            players = position.get("current", {}).get("players") or []
            if len(players) == 2:
                us = players[self.me]
                board = (us.get("active") or []) + (us.get("bench") or [])
                pred[prefix] = [m.get("id") for m in board if m]
                pred[prefix+"_hand"] = us.get("handCount")
                pred[prefix+"_energy"] = sum(len(m.get("energies") or []) for m in board if m)
        return release_search.split_prizes(pred, self.obs, boundary, leaf, self.me)""",
    )
    code = replace_once(
        code,
        'if turn_player(self.obs["current"]) != self.me:',
        'if self.obs["select"].get("context") != X_MAIN and turn_player(self.obs["current"]) != self.me:',
    )
    code = replace_once(
        code,
        "        j = guard(obs, cands, use, j, info)",
        """        info["paired"] = [[w[i][1] for i in (0,1)] for w in use if 0 in w and 1 in w]
        j = guard(obs, cands, use, j, info)""",
    )
    for call, label in [
        ("ch = policy(d)", '("ours" if policy is self.ours else "theirs")'),
        ("probs = self.theirs_probs(d)", '"opponent_probs"'),
    ]:
        code = replace_once(
            code,
            call + "\n        except Exception:",
            call
            + """
        except Exception as exc:
            if self.stats["policy_errors"] == 0:
                import traceback
                frames = traceback.extract_tb(exc.__traceback__)
                print("POLICY_FAILURE", """
            + label
            + """, type(exc).__name__,
                      str(exc)[:100], d["select"].get("context"),
                      [(x.name,x.lineno) for x in frames[-6:]])""",
        )
    compile(code, str(path), "exec")
    path.write_text(code)


def contributions(rows):
    """Allocate paired win deltas along a straight line in logit space."""
    values = []
    for a, b in rows:
        if not a.get("terms") or a["terms"].keys() != b.get("terms", {}).keys():
            continue
        change = {k: b["terms"][k] - v for k, v in a["terms"].items()}
        total = sum(change.values())
        delta = b["win"] - a["win"]
        slope = delta / total if abs(total) > 1e-10 else a["win"] * (1 - a["win"])
        values.append({k: v * slope for k, v in change.items()})
    return len(values), {
        k: round(statistics.mean(x[k] for x in values), 6)
        for k in (values[0] if values else {})
    }


def summary(rows):
    def avg(xs):
        return round(statistics.mean(xs), 5) if xs else None

    out = []
    for arm in zip(*rows):
        data = {
            key: avg([r[key] for r in arm if isinstance(r.get(key), (int, float))])
            for key in (
                "win",
                "v_direct",
                "turn_prizes",
                "reply_turn_prizes",
                "before_hand",
                "after_hand",
                "after_energy",
            )
        }
        data["worst"] = dict(Counter(r.get("worst", "none") for r in arm))
        data["attacks"] = dict(Counter(str(r.get("attacks")) for r in arm))
        data["reply_n"] = dict(Counter(k for r in arm for k in r.get("replies", {})))
        data["terms_n"] = sum("terms" in r for r in arm)
        for field in ("terms", "replies"):
            data[field] = {
                k: avg([r[field][k] for r in arm if k in r.get(field, {})])
                for k in sorted({k for r in arm for k in r.get(field, {})})
            }
        data["metang_or_better"] = avg(
            [
                int(bool({640, 641}.intersection(r["after"])))
                for r in arm
                if "after" in r
            ]
        )
        out.append(data)
    return out


def compare(ns, cfg, obs, base, alt, end, key):
    opts = obs["select"]["option"]
    assert opts[end]["type"] == 14 and base in ([end], [alt])
    candidates = [base, [alt] if base == [end] else [end]]
    print("CASE", key, candidates, ns["LAST_REASON"], opts[alt])
    rows = []
    clean_batches = 0
    rejected = []
    for rep in range(3):
        ctx = ns["make_ctx"](obs, cfg, base, 12)
        opponent = ns["move_models"]()
        previous = opponent.errors if opponent else 0
        ctx.rng = random.Random(115000 + rep)
        start = time.perf_counter()
        _, info = ns["turn_search"]._run(
            obs,
            ctx,
            candidates,
            start,
            start + 12,
            ctx.rng,
            {"errors": {}, "confirmation": "fresh"},
        )
        fallback_errors = opponent.errors - previous if opponent else None
        print("OPPONENT_FALLBACK_ERRORS", key, rep, fallback_errors)
        print(
            "VOTE",
            key,
            rep,
            info.get("guard", {}).get("original"),
            info.get("chosen"),
            info.get("guard", {}).get("reason"),
            info.get("errors"),
            info.get("policy_errors"),
            info.get("leaf_errors"),
        )
        if (
            fallback_errors != 0
            or info.get("errors")
            or info.get("policy_errors")
            or info.get("leaf_errors")
        ):
            rejected.extend(info.get("paired", []))
            continue
        clean_batches += int(bool(info.get("paired")))
        rows.extend(info.get("paired", []))
    if rejected:
        print("EXCLUDED", key, len(rejected))
        Path("logs", key + "-excluded.json").write_text(
            json.dumps(rejected, default=str)
        )
    if not rows:
        print("INCOMPLETE", key, "no clean pairs")
        return False
    Path("logs", key + ".json").write_text(json.dumps(rows, default=str))
    diff = [b["win"] - a["win"] for a, b in rows]
    print("DRIVERS", key, contributions(rows))
    print(
        "GAIN",
        key,
        len(rows),
        statistics.mean(diff),
        statistics.stdev(diff) / len(rows) ** 0.5 if len(rows) > 1 else None,
    )
    for i, data in enumerate(summary(rows)):
        print("ARM", key, candidates[i], json.dumps(data))
    return clean_batches == 3


def main():
    import kaggle_episodes as k
    import run_matches

    subprocess.run([sys.executable, "tools/build_card_table.py"], check=True)
    run_matches.load_engine()
    done = 0
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "agent"
        stage(folder)
        path = str(folder / "main.py")
        cfg = {"__raw_path__": path}
        for ep, cases in CASES.items():
            k.kaggle("replay", ep, "-p", tmp)
            replay = json.loads(Path(tmp, "episode-" + ep + "-replay.json").read_text())
            seat = k.our_seat(replay, "60132998", ["Bridgerunners", "Gautam Reddy"])
            _, games = k.episode_record(ep, replay, seat, keep_input=True)
            ns = run_matches.load_like_kaggle(path)
            agent = ns["__agent__"]
            agent({"select": None}, cfg)
            ns["maybe_search"] = lambda obs, configuration, choice, reason: (
                choice,
                reason,
            )
            for gi, g in enumerate(games):
                for j, row in enumerate(
                    x for x in g["lines"] if x["event"] == "decision"
                ):
                    if row["player"] != seat:
                        continue
                    obs = row["obs"]
                    base = agent(dict(obs), cfg)
                    for game, index, alt, end in cases:
                        if (gi, j) == (game, index):
                            assert row["choice"] == [end] and ns["turn_searchable"](obs)
                            done += int(
                                compare(ns, cfg, obs, base, alt, end, f"{ep}-{gi}-{j}")
                            )
    print("CLEAN_CASES", done, sum(map(len, CASES.values())))


if __name__ == "__main__":
    main()
