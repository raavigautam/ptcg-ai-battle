"""Diagnostics for v7's search from a run's replays and search log (owner's request, step 4).

Usage: python tools/search_diagnostics.py replays/<run> logs/<search>.jsonl [--examples 3] [--margin 40]

Prints:
1. Per turn (one player's turn of one game): engine decisions by both players, our
   decisions, and our searched decisions: mean / p95 / max.
2. 2-ply check: per simulated branch (one candidate in one world), the decisions our side
   and the opponent made in the rollout. The opponent's count > 0 shows their reply turn
   is simulated. Counts include the last, unfinished world of a search, so they run a
   little high.
3. Overrides: the first N decisions where search replaced v6's move by >= margin points,
   with both moves (names from the card data, so on Railway) and their mean scores.
Replay decisions don't name a search record, so an override is matched to its record by
(round, turn, v6's option, chosen option, option count); the tool says how many matched
exactly one record. Newer records also store the candidate options (`opts`).
"""

import argparse
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

import narrate

OVERRIDE = re.compile(r"^search: option (\d+) over v6's (\d+)")


def stats(xs: list[float]) -> str:
    if not xs:
        return "n=0"
    s = sorted(xs)
    p95 = s[min(len(s) - 1, int(0.95 * len(s)))]
    return f"n={len(s):<6} mean {sum(s) / len(s):6.2f}  p95 {p95:6.1f}  max {s[-1]:6.1f}"


def read_replays(folder: Path):
    """Yield (file name, round, a_seat, lines) per game file."""
    for path in sorted(folder.glob("*.jsonl.gz")):
        m = re.search(r"_g(\d+)_aseat(\d)", path.name)
        if not m:
            continue
        with gzip.open(path, "rt") as fh:
            lines = [json.loads(x) for x in fh]
        yield path.name, int(m.group(1)) + 1, int(m.group(2)), lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("replays")
    ap.add_argument("search_log")
    ap.add_argument("--examples", type=int, default=3)
    ap.add_argument("--margin", type=float, default=40.0)
    a = ap.parse_args()
    with open(a.search_log) as fh:
        recs = [json.loads(x) for x in fh if x.strip()]
    recs = [r for r in recs if r.get("kind") == "search"]

    # 1. per-turn counts
    all_per_turn, ours_per_turn, overrides = [], [], []
    for name, rnd, seat, lines in read_replays(Path(a.replays)):
        by_turn: dict = defaultdict(lambda: [0, 0])
        for ln in lines:
            if ln.get("event") != "decision":
                continue
            by_turn[ln["turn"]][0] += 1
            if ln["player"] == seat:
                by_turn[ln["turn"]][1] += 1
                mo = OVERRIDE.match(ln.get("reason") or "")
                if mo:
                    overrides.append((name, rnd, ln, int(mo.group(1)), int(mo.group(2))))
        for n_all, n_ours in by_turn.values():
            all_per_turn.append(n_all)
            if n_ours:
                ours_per_turn.append(n_ours)
    searched: dict = defaultdict(int)
    for r in recs:
        if "skipped" not in r:
            c = r["ctx"]
            searched[(c["instance"], c.get("decks"), r.get("round"), r.get("turn"))] += 1
    print("1. per turn (one player's turn of one game)")
    print(f"   engine decisions, both players:  {stats(all_per_turn)}")
    print(f"   our decisions (our turns):       {stats(ours_per_turn)}")
    print(f"   our searched decisions (turns with a search): {stats(list(searched.values()))}")

    # 2. 2-ply check
    ours_b, theirs_b, with_reply = [], [], 0
    for r in recs:
        if "skipped" in r or not r.get("worlds"):
            continue
        d = (r.get("stats") or {}).get("decisions") or [0, 0]
        branches = r["worlds"] * len(r.get("candidates") or [1])
        ours_b.append(d[0] / branches)
        theirs_b.append(d[1] / branches)
        with_reply += d[1] > 0
    print("2. per simulated branch (one candidate in one world): rollout decisions")
    print(f"   ours (rest of our turn):  {stats(ours_b)}")
    print(f"   theirs (their reply):     {stats(theirs_b)}")
    print(f"   searches whose rollouts include the opponent's reply: {with_reply} of {len(ours_b)}")

    # 3. overrides by >= margin
    print(f"3. overrides by >= {a.margin:.0f} points ({len(overrides)} overrides in the replays)")
    shown = matched = 0
    for name, rnd, ln, chosen, v6 in overrides:
        if shown >= a.examples:
            break
        sel = ln["obs"]["select"]
        cands = [r for r in recs if r.get("round") == rnd and r.get("turn") == ln["turn"]
                 and r.get("chosen") == chosen and r.get("v6") == v6 and r.get("options") == len(sel["option"])]
        if len(cands) != 1:
            continue
        matched += 1
        r = cands[0]
        means = r.get("means") or {}
        s_v6, s_ch = means.get(str(v6)), means.get(str(chosen))
        if s_v6 is None or s_ch is None or s_ch - s_v6 < a.margin:
            continue
        shown += 1
        st, me = ln["obs"]["current"], ln["player"]
        print(f"   [{name} turn {ln['turn']}, context {narrate.CONTEXT.get(sel.get('context'), sel.get('context'))},"
              f" {r['worlds']} worlds, {len(r['candidates'])} candidates]")
        print(narrate.board(st, me))
        print(f"     v6:     option {v6}: {narrate.describe_option(sel['option'][v6], st, me):<40} mean {s_v6:8.1f}")
        print(f"     search: option {chosen}: {narrate.describe_option(sel['option'][chosen], st, me):<40} mean {s_ch:8.1f}"
              f"  (+{s_ch - s_v6:.1f})")
        others = {k: v for k, v in means.items() if k not in (str(v6), str(chosen))}
        if others:
            print("     others: " + ", ".join(
                f"{narrate.describe_option(sel['option'][int(k)], st, me)} {v:.1f}" for k, v in others.items()))
    print(f"   ({matched} overrides matched one search record; {shown} shown)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
