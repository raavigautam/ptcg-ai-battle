"""Summarise a whole-turn search log (v11 step 4): what a game costs and what the search does.

    python tools/turn_search_report.py logs/turn_search.jsonl

Reads the {"kind": "turn_search"} lines tools/turn_search_dev/main.py (and later agent/main.py) writes
to SEARCH_SMOKE_LOG. Prints, per game (instance + game number): decisions of ours, decisions searched,
search seconds; then over all searches: worlds, branching, ms per world and per leaf, cache hits, how
often the search changed the policy's move (and by how much win chance), skip reasons, errors; and the
same by decision kind (main step, other single picks, multi-card picks). No engine or card data needed.
"""

import argparse
import json
import statistics as stats
from collections import Counter, defaultdict


def load(path: str) -> list[dict]:
    out = []
    with open(path) as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") == "turn_search":
                out.append(r)
    return out


def kind(r: dict) -> str:
    if r.get("multi"):
        return "multi"
    return "main" if r.get("context") == 0 else "single"


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else 0


def summary(recs: list[dict]) -> dict:
    games: dict = defaultdict(lambda: {"decisions": 0, "searched": 0, "ms": 0.0, "turns": set()})
    for r in recs:
        g = games[(r.get("inst"), r.get("game"))]
        g["decisions"] += 1
        g["turns"].add(r.get("turn"))
        if "skipped" not in r:
            g["searched"] += 1
            g["ms"] += r.get("ms") or 0.0
    searched = [r for r in recs if "skipped" not in r]
    out = {"records": len(recs), "games": len(games), "searched": len(searched),
           "skipped": dict(Counter(r["skipped"] for r in recs if "skipped" in r))}
    if games:
        dec = [g["decisions"] for g in games.values()]
        srch = [g["searched"] for g in games.values()]
        secs = [g["ms"] / 1000 for g in games.values()]
        per_turn = [g["searched"] / max(1, len(g["turns"])) for g in games.values()]
        out["per_game"] = {"decisions_mean": round(stats.mean(dec), 1), "decisions_max": max(dec),
                           "searched_mean": round(stats.mean(srch), 1), "searched_max": max(srch),
                           "searched_per_turn": round(stats.mean(per_turn), 2),
                           "search_s_mean": round(stats.mean(secs), 1), "search_s_max": round(max(secs), 1)}
    out["by_kind"] = {}
    for k in ("main", "single", "multi"):
        rs = [r for r in searched if kind(r) == k]
        if not rs:
            continue
        changed = [r for r in rs if r.get("changed")]
        wms = [r["ms"] / max(1, r.get("worlds") or 1) for r in rs if r.get("worlds")]
        out["by_kind"][k] = {
            "n": len(rs), "cands_mean": round(stats.mean(len(r.get("cands") or []) for r in rs), 1),
            "worlds_mean": round(stats.mean(r.get("worlds") or 0 for r in rs), 1),
            "worlds_p10": q([r.get("worlds") or 0 for r in rs], 0.1),
            "wide_share": round(sum(1 for r in rs if (r.get("width") or 1) > 1) / len(rs), 3),
            "ms_mean": round(stats.mean(r.get("ms") or 0 for r in rs), 1),
            "ms_max": round(max(r.get("ms") or 0 for r in rs), 1),
            "ms_per_world": round(stats.mean(wms), 1) if wms else None,
            "leaves_mean": round(stats.mean(r.get("leaves") or 0 for r in rs), 1),
            "leaf_ms_per_leaf": round(sum(r.get("leaf_ms") or 0 for r in rs)
                                      / max(1, sum(r.get("leaves") or 0 for r in rs)), 2),
            "cache_hit_share": round(sum(r.get("cache_hits") or 0 for r in rs)
                                     / max(1, sum(r.get("lines") or 0 for r in rs)), 3),
            "steps_mean": round(stats.mean(r.get("steps") or 0 for r in rs), 1),
            "changed_share": round(len(changed) / len(rs), 3),
            "changed_gain_mean": round(stats.mean(r.get("diff") or 0 for r in changed), 4) if changed else None,
        }
    errs: Counter = Counter()
    for r in recs:
        for k, v in (r.get("errors") or {}).items():
            errs[k] += v
    out["errors"] = dict(errs)
    for k in ("policy_errors", "invalid", "leaf_errors"):
        out[k] = sum(r.get(k) or 0 for r in searched)
    out["move_models"] = sum(1 for r in recs if r.get("move_models"))
    out["move_error"] = next((r["move_error"] for r in recs if r.get("move_error")), None)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("log")
    a = ap.parse_args()
    print(json.dumps(summary(load(a.log)), indent=2, default=str))


if __name__ == "__main__":
    main()
