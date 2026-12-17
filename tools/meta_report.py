"""Which decks win on the playground ladder, from Kaggle's daily episode datasets (owner, 2026-12-16).

Runs on Railway (Kaggle token; card data for names):
  python tools/build_card_table.py && python tools/meta_report.py --days 7

Reads every episode of the newest --days daily playground datasets (whole-day zips, as
extract_value_features.py --whole-day; each replay holds both players' 60 cards and the match
result in `rewards`), and groups decks into archetypes by their main attacker: the Pokémon with
the most prizes, then copies, then stage (an evolved ex line names the deck; card table numbers).
Per archetype: seats, match wins and losses, win rate with a 95% margin, the same for seats in the
top half of each day by avg_score, how many teams play it, and its most common exact 60-card list
(`DECK` lines, card ids, ready for deck.csv) plus core cards (in at least half its lists).
Episodes not ending DONE for both seats are skipped. Mirrors count for both sides (each 50%).

Writes reports/artifacts/meta_report.md and .json (private links after upload). The decks it
prints are leads for a deck change (docs/deck.md, a strategy doc first), and Mode A of
tools/train_deck_policy.py can then clone that archetype's top players (anchor cards).
"""

import argparse
import collections
import json
import math
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))

import value_features as vf

OUT = ROOT / "reports" / "artifacts"


def main_attacker(deck: list[int]) -> int | None:
    """The deck's Pokémon with the most prizes, then copies, then stage; None if no Pokémon is known."""
    tab = vf.table()
    c = collections.Counter(deck)
    mons = [(row[vf.K_PRIZES], n, row[vf.K_STAGE], -cid, cid) for cid, n in c.items()
            if (row := tab.get(cid)) and row[vf.K_KIND] == 0]
    return max(mons)[-1] if mons else None


def wilson(w: int, n: int) -> tuple[float, float]:
    """Win rate and its 95% margin (normal approximation, as run_matches prints)."""
    if not n:
        return 0.0, 0.0
    p = w / n
    return p, 1.96 * math.sqrt(p * (1 - p) / n)


def episode(spec: dict) -> dict:
    from extract_value_features import zip_member
    try:
        replay = json.loads(zip_member(spec["zip"], spec["file"]))
    except Exception as e:  # noqa: BLE001 - one bad file is counted
        return {"error": f"{type(e).__name__}"}
    if any(s != "DONE" for s in replay.get("statuses") or []):
        return {"skip": "not_done"}
    steps = replay.get("steps") or []
    if len(steps) < 2:
        return {"skip": "short"}
    info = replay.get("info") or {}
    names = info.get("TeamNames") or [(a or {}).get("Name", "") for a in info.get("Agents") or []]
    rewards = replay.get("rewards") or [None, None]
    seats = []
    for j in range(2):
        deck = list((steps[1][j] or {}).get("action") or [])
        if len(deck) != 60:
            continue
        r = rewards[j] if j < len(rewards) else None
        seats.append({"deck": deck, "team": str(names[j]) if j < len(names) else "?",
                      "result": 1 if r == 1 else 0 if r == -1 else 0.5, "top": spec["top"]})
    out = {"seats": seats}
    if len(seats) == 2:  # one real matchup: main attacker vs main attacker, match result of seat 0
        out["match"] = {"a": main_attacker(seats[0]["deck"]), "b": main_attacker(seats[1]["deck"]),
                        "result": seats[0]["result"], "top": spec["top"]}
    return out


def summarize(seats: list[dict], min_seats: int, names: dict) -> list[dict]:
    groups: dict = collections.defaultdict(list)
    for s in seats:
        groups[main_attacker(s["deck"])].append(s)
    out = []
    for key, ss in groups.items():
        n = len(ss)
        if n < min_seats:
            continue
        wins = sum(s["result"] for s in ss)
        top = [s for s in ss if s["top"]]
        lists = collections.Counter(tuple(sorted(s["deck"])) for s in ss)
        modal, modal_n = lists.most_common(1)[0]
        # the most common list among the archetype's winning top-half seats, if any
        best = collections.Counter(tuple(sorted(s["deck"])) for s in top if s["result"] == 1)
        counts = collections.Counter()
        for s in ss:
            counts.update(set(s["deck"]))
        core = sorted(c for c, k in counts.items() if k >= n / 2)
        p, m = wilson(wins, n)
        tp, tm = wilson(sum(s["result"] for s in top), len(top))
        out.append({"attacker": key, "name": names.get(key, "?") if key is not None else "unknown",
                    "seats": n, "share": 0.0, "wins": wins, "win_rate": round(p, 4), "margin": round(m, 4),
                    "top_seats": len(top), "top_win_rate": round(tp, 4), "top_margin": round(tm, 4),
                    "teams": len({s["team"] for s in ss}),
                    "top_teams": collections.Counter(s["team"] for s in top).most_common(3),
                    "modal_deck": list(modal), "modal_count": modal_n, "distinct_lists": len(lists),
                    "best_top_deck": list(best.most_common(1)[0][0]) if best else None, "core": core})
    total = sum(g["seats"] for g in out) or 1
    for g in out:
        g["share"] = round(g["seats"] / total, 4)
    return sorted(out, key=lambda g: (-g["win_rate"], -g["seats"]))


def deck_text(deck: list[int], names: dict) -> str:
    c = collections.Counter(deck)
    return ", ".join(f"{n} {names.get(cid, cid)}" for cid, n in sorted(c.items(), key=lambda x: (-x[1], x[0])))


def report(groups: list[dict], summary: dict, names: dict, ours: list[int] | None) -> str:
    lines = ["# Playground meta report", "", "```", json.dumps(summary, indent=1), "```", "",
             ("Archetype = the deck's main attacker (most prizes, then copies, then stage). Win rate = match wins "
              "(Bo3) per seat; top = seats in the top half of their day by avg_score."), "",
             "| main attacker | seats | share | win rate | top-half seats | top-half win rate | teams | lists |",
             "|---|---|---|---|---|---|---|---|"]
    for g in groups:
        lines.append(f"| {g['name']} ({g['attacker']}) | {g['seats']} | {g['share']:.1%} | {g['win_rate']:.1%} ± "
                     f"{g['margin']:.1%} | {g['top_seats']} | {g['top_win_rate']:.1%} ± {g['top_margin']:.1%} | "
                     f"{g['teams']} | {g['distinct_lists']} |")
    if ours:
        lines += ["", f"Our deck's main attacker: {names.get(main_attacker(ours), main_attacker(ours))}"]
    lines += ["", "## Lists (most common exact list per archetype, by win rate)", ""]
    for g in groups[:8]:
        lines += [f"### {g['name']} ({g['attacker']}): {g['win_rate']:.1%} over {g['seats']} seats",
                  f"Most common list ({g['modal_count']} of {g['seats']} seats): {deck_text(g['modal_deck'], names)}", ""]
        if g["best_top_deck"]:
            lines += [f"Most common winning top-half list: {deck_text(g['best_top_deck'], names)}", ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--min-seats", type=int, default=20, help="archetypes with fewer seats are left out")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--write-decks", type=Path, default=None,
                    help="also write the most-played archetypes' most common lists to DIR/meta-<attacker>.csv "
                         "and DIR/meta.json (seats, field share, win rate): the calibrated test's opponents (v11)")
    ap.add_argument("--decks-k", type=int, default=10, help="with --write-decks: how many archetypes (most seats)")
    ap.add_argument("--min-share", type=float, default=0.01, help="with --write-decks: smallest field share kept")
    args = ap.parse_args()
    if not vf.has_table():
        raise SystemExit("agent/card_table.json missing: run tools/build_card_table.py first")
    from extract_value_features import INDEX, csv_file, day_zip
    from opponent_pool import card_names
    names = card_names()
    index = sorted(csv_file(INDEX, "manifest.csv"), key=lambda r: r["date"], reverse=True)
    index = [d for d in index if not d["daily_dataset_slug"].endswith("-index")]
    seats, skipped, t0, used, matches = [], collections.Counter(), time.time(), [], []
    for day in index:
        if len(used) == args.days:
            break
        ref = f"kaggle/{day['daily_dataset_slug']}"
        try:  # the index lists a day before Kaggle serves it (lessons learned, 2026-12-17): skip it
            manifest = sorted(csv_file(ref, "manifest.csv"), key=lambda r: float(r.get("avg_score") or 0),
                              reverse=True)
            z = day_zip(ref)
        except Exception as e:  # noqa: BLE001 - any day that can't be read is skipped, the next one is used
            print(f"  {day['date']}: skipped ({type(e).__name__}: {str(e)[:120]})", flush=True)
            continue
        used.append(day)
        half = len(manifest) // 2
        specs = [{"zip": str(z), "file": f"{r['episode_id']}.json", "top": i < half} for i, r in enumerate(manifest)]
        n0 = len(seats)
        with ProcessPoolExecutor(args.workers or os.cpu_count()) as ex:
            for res in ex.map(episode, specs, chunksize=8):
                seats += res.get("seats", [])
                if "match" in res:
                    matches.append(res["match"])
                if "skip" in res or "error" in res:
                    skipped[res.get("skip") or res.get("error")] += 1
        print(f"  {day['date']}: {len(manifest)} episodes, {len(seats) - n0} seats", flush=True)
        shutil.rmtree(z.parent, ignore_errors=True)
    groups = summarize(seats, args.min_seats, names)
    ours = [int(x) for x in (ROOT / "agent/deck.csv").read_text().split()]
    index = used
    summary = {"days": [d["date"] for d in index], "seats": len(seats), "skipped": dict(skipped),
               "archetypes_shown": len(groups), "seconds": round(time.time() - t0)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "meta_report.json").write_text(json.dumps({"summary": summary, "archetypes": groups}, indent=1))
    text = report(groups, summary, names, ours)
    (OUT / "meta_report.md").write_text(text)
    print(text, flush=True)
    for g in groups[:8]:
        print(f"DECK meta-{g['attacker']} {' '.join(map(str, g['best_top_deck'] or g['modal_deck']))}", flush=True)
    if args.write_decks:
        write_decks(groups, args.write_decks, args.decks_k, args.min_share, summary, matches)
    return 0


def matchup_matrix(matches: list[dict], attackers: list[int]) -> list[dict]:
    """The real deck-vs-deck results among the field decks (v11 step 0's check): for each ordered pair
    (a, b), a != b, a's match win rate against b over every real match between them (draws count half),
    with its 95% margin, overall and in each day's top half. Mirrors are left out."""
    keep = set(attackers)
    tally: dict[tuple, list] = collections.defaultdict(lambda: [0.0, 0, 0.0, 0])
    for m in matches:
        a, b, r = m["a"], m["b"], m["result"]
        if a not in keep or b not in keep or a == b:
            continue
        for x, y, rx in ((a, b, r), (b, a, 1 - r)):
            t = tally[(x, y)]
            t[0] += rx
            t[1] += 1
            if m["top"]:
                t[2] += rx
                t[3] += 1
    out = []
    for (a, b), (w, n, tw, tn) in sorted(tally.items()):
        _, margin = wilson(w, n)
        out.append({"a": a, "b": b, "matches": n, "win_rate": round(w / n, 4), "margin95": round(margin, 4),
                    "top_matches": tn, "top_win_rate": round(tw / tn, 4) if tn else None})
    return out


def write_decks(groups: list[dict], folder: Path, k: int, min_share: float, summary: dict,
                matches: list[dict] | None = None) -> None:
    """The field the calibrated test plays (v11 step 0): the k most-played archetypes, each as its most
    common exact list (what an opponent of that archetype most likely brings), weighted by field share."""
    folder.mkdir(parents=True, exist_ok=True)
    keep = [g for g in sorted(groups, key=lambda g: -g["seats"]) if g["attacker"] is not None
            and g["share"] >= min_share][:k]
    decks = []
    for g in keep:
        name = f"meta-{g['attacker']}"
        (folder / f"{name}.csv").write_text("\n".join(map(str, sorted(g["modal_deck"]))) + "\n")
        decks.append({"file": f"{name}.csv", "attacker": g["attacker"], "name": g["name"], "seats": g["seats"],
                      "share": g["share"], "win_rate": g["win_rate"], "top_win_rate": g["top_win_rate"],
                      "modal_count": g["modal_count"], "teams": g["teams"]})
    total = sum(d["share"] for d in decks) or 1
    for d in decks:
        d["weight"] = round(d["share"] / total, 4)  # share renormalised over the decks kept
    matrix = matchup_matrix(matches or [], [d["attacker"] for d in decks])
    (folder / "meta.json").write_text(json.dumps({"days": summary["days"], "decks": decks, "matchups": matrix},
                                                 indent=1))
    print(f"Wrote {len(decks)} meta decks to {folder} (field share covered {total:.1%})", flush=True)
    for d in decks:
        print(f"META {d['file']} weight {d['weight']:.3f} seats {d['seats']} win {d['win_rate']:.3f}  "
              f"{' '.join((folder / d['file']).read_text().split())}", flush=True)
    for m in matrix:
        top = f"top {m['top_win_rate']:.3f} over {m['top_matches']}" if m["top_matches"] else "top -"
        print(f"MATCHUP {m['a']} vs {m['b']}: {m['win_rate']:.3f} ± {m['margin95']:.3f} over {m['matches']} matches, "
              f"{top}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
