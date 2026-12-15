"""Summarize v7 search-smoke probes (agent/search_core.py, SEARCH_SMOKE_LOG).

Usage: python tools/search_smoke_report.py logs/search_smoke.jsonl [more.jsonl ...]

Prints, for the smoke test in docs/strategy/v7.md:
- probes, branches, steps, and every search error by kind (must be 0 for the gate);
- milliseconds for search_begin, one step, one branch rolled to our next turn, one probe
  (median, 95th percentile, max), and steps per branch;
- which libcg libraries the process had loaded (one or two engine copies);
- match memory: whether one agent instance saw more than one round (game) of a match,
  and how many deck requests it got, i.e. whether module state lasts across a best of 3;
- v7 step 3 searches (records with "kind": "search"): searches, moves changed from v6's,
  worlds per search, ms per search and its budget, engine errors, rollout policy errors and
  invalid answers, and the game clock (our charged seconds) per game;
- v7 step 2 checks (each must be 0): the rules choosing a different move from the engine's
  rebuilt observation (root mismatches), searches that changed the live memory, and rollout
  policy errors and invalid answers, with the rollout decisions per side.
"""

import json
import sys
from collections import Counter


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return float("nan")
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def line(name: str, xs: list[float]) -> str:
    return (f"{name:<22} n={len(xs):<7} median {pct(xs, 0.5):8.3f}  p95 {pct(xs, 0.95):8.3f}"
            f"  max {max(xs) if xs else float('nan'):8.3f}")


def report_searches(recs: list[dict]) -> None:
    ran = [r for r in recs if "skipped" not in r]
    changed = sum(1 for r in ran if r.get("changed"))
    errors: Counter = Counter()
    for r in recs:
        errors.update(r.get("errors") or {})
    stats = [r.get("stats") or {} for r in ran]
    print(f"searches: {len(recs)} decisions, {len(ran)} searched, {changed} moves changed from v6's"
          f" ({changed / max(len(ran), 1):.1%}); skipped {dict(Counter(r['skipped'] for r in recs if 'skipped' in r))}")
    print(f"search errors: {sum(errors.values())}")
    for k, v in errors.most_common(10):
        print(f"  {v:6d}  {k}")
    print(line("  worlds per search", [r["worlds"] for r in ran]))
    print(line("  ms per search", [r["ms"] for r in ran if "ms" in r]))
    print(line("  budget s", [r["budget_s"] for r in ran]))
    print(f"  rollout policy errors {sum(x.get('policy_errors', 0) for x in stats)},"
          f" invalid answers {sum(x.get('invalid', 0) for x in stats)}")
    by_ctx = Counter((r.get("context"), bool(r.get("changed"))) for r in ran)
    print(f"  by context (context, changed): {dict(sorted(by_ctx.items()))}")
    # game clock: the largest clock seen per (instance, deck request, round) ~ one game
    games: dict = {}
    for r in recs:
        key = (r["ctx"]["instance"], r["ctx"].get("decks"), r.get("round"))
        games[key] = max(games.get(key, 0.0), r.get("clock_s", 0.0))
    print(line("  clock s per game (at last search)", list(games.values())))
    # v7 step 4: round_reset in play (ctx.resets = new games started in this match so far,
    # ctx.walls = walls known when searching)
    with_reset = [r for r in recs if (r["ctx"].get("resets") or 0) > 0]
    carried = [r for r in with_reset if (r["ctx"].get("walls") or 0) > 0]
    matches = {(r["ctx"]["instance"], r["ctx"].get("decks")) for r in with_reset}
    print(f"  memory: {len(matches)} matches reached a 2nd game (reset fired);"
          f" {len(carried)} searches in later games knew walls from earlier ones"
          f" (max walls {max((r['ctx'].get('walls') or 0 for r in recs), default=0)})")


def main(paths: list[str]) -> int:
    recs = []
    for p in paths:
        with open(p) as f:
            recs += [json.loads(ln) for ln in f if ln.strip()]
    searches = [r for r in recs if r.get("kind") == "search"]
    recs = [r for r in recs if r.get("kind") != "search"]
    if searches:
        report_searches(searches)
    if not recs:
        if not searches:
            print("search smoke: no probe records")
        return 0 if searches else 1
    errors: Counter = Counter()
    for r in recs:
        errors.update(r["errors"])
    begin = [r["begin_ms"] for r in recs if "begin_ms" in r]
    rollout = [x for r in recs for x in r["rollout_ms"]]
    total = [r["total_ms"] for r in recs]
    branches = sum(r["branches"] for r in recs)
    steps = sum(r["steps"] for r in recs)
    full = sum(1 for r in recs if r["branches"] == r["options"])
    print(f"search smoke: {len(recs)} probes, {branches} branches, {steps} steps;"
          f" every option branched in {full} probes ({full / len(recs):.0%})")
    print(f"search errors: {sum(errors.values())}")
    for k, v in errors.most_common(10):
        print(f"  {v:6d}  {k}")
    print("milliseconds:")
    print(line("  search_begin", begin))
    print(line("  branch to next turn", rollout))
    print(line("  probe (all branches)", total))
    if steps and total:
        print(f"  ~{sum(total) / max(steps, 1):.3f} ms per step incl. Python;"
              f" {steps / max(branches, 1):.1f} steps per branch")
    engines = {tuple(r["engines"]) for r in recs if "engines" in r}
    for e in engines:
        print(f"libcg loaded: {len(e)} copy(ies): {list(e)}")
    inst: dict = {}
    for r in recs:
        c = r["ctx"]
        i = inst.setdefault(c["instance"], {"rounds": set(), "decks": 0})
        i["rounds"].update(x for x in c["rounds"] if x is not None)
        i["decks"] = max(i["decks"], c["decks"])
    multi = sum(1 for i in inst.values() if len(i["rounds"]) > 1)
    decks = Counter(i["decks"] for i in inst.values())
    print(f"match memory: {len(inst)} agent instances; {multi} saw 2+ rounds of a match;"
          f" deck requests per instance {dict(sorted(decks.items()))}")
    if not any(i["rounds"] for i in inst.values()):
        print("  (no round numbers in the observation: this runner doesn't report rounds)")
    root = [r["root_same"] for r in recs if "root_same" in r]
    if root:
        print(f"root check: {len(root)} probes, {root.count(False)} mismatches;"
              f" {line('root check ms', [r['root_check_ms'] for r in recs if 'root_check_ms' in r]).strip()}")
    mem = [r["memory_same"] for r in recs if "memory_same" in r]
    if mem:
        print(f"live memory changed by search: {mem.count(False)} of {len(mem)} probes")
    rs = [r.get("rollout_stats") or {} for r in recs]
    if any(rs):
        dec = [sum(x.get("decisions", [0, 0])[k] for x in rs) for k in (0, 1)]
        print(f"rollouts ({Counter(r.get('policy', '?') for r in recs).most_common()}): decisions ours {dec[0]},"
              f" theirs {dec[1]}; policy errors {sum(x.get('policy_errors', 0) for x in rs)},"
              f" invalid answers {sum(x.get('invalid', 0) for x in rs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
