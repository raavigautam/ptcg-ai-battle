"""v11 step 0 (docs/strategy/v11.md §12): compare the pilots' deck-vs-deck results with the real ones.

Reads the field (DECKS/meta.json: the decks and the real matchup matrix from the daily leaderboard
games, written by tools/meta_report.py --write-decks) and the pilot-vs-pilot matches that
scripts/field_check.sh played (logs/runs.jsonl lines since --since, players named meta-<attacker>).
For each pair with at least --min-real real matches: real match win rate vs the pilots', and over all
such pairs the mean absolute error, the share of pairs inside the combined 95% margin, and the rank
correlation. Writes reports/artifacts/field_check.md and .json (card ids and numbers only).

    python tools/field_check.py --since 20261217-070000 --decks decks/meta
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "artifacts"


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else None


def attacker(path: str) -> int | None:
    m = re.search(r"meta-(\d+)", str(path))
    return int(m.group(1)) if m else None


def pilot_results(lines: list[dict], since: str) -> dict[tuple, dict]:
    """(a, b) -> a's match wins and matches over the pilot games, both orders folded together."""
    out: dict[tuple, dict] = {}
    for r in lines:
        if str(r.get("time", "")) < since:
            continue
        a, b = attacker(r.get("a", "")), attacker(r.get("b", ""))
        if a is None or b is None or a == b:
            continue
        n = r.get("matches") or 0
        w = (r.get("match_win_rate") or 0) * n
        for x, y, wx in ((a, b, w), (b, a, n - w)):
            t = out.setdefault((x, y), {"w": 0.0, "n": 0, "errors": 0})
            t["w"] += wx
            t["n"] += n
            t["errors"] += (r.get("errors_a") or 0) + (r.get("errors_b") or 0)
    return out


def compare(real: list[dict], pilots: dict[tuple, dict], min_real: int) -> dict:
    rows = []
    for m in real:
        key = (m["a"], m["b"])
        if m["a"] > m["b"] or m["matches"] < min_real or key not in pilots or not pilots[key]["n"]:
            continue  # each unordered pair once
        p = pilots[key]
        pr = p["w"] / p["n"]
        pm = 1.96 * math.sqrt(max(pr * (1 - pr), 0.01) / p["n"])
        margin = math.sqrt(m["margin95"] ** 2 + pm ** 2)
        rows.append({"a": m["a"], "b": m["b"], "real": m["win_rate"], "real_matches": m["matches"],
                     "pilot": round(pr, 4), "pilot_matches": p["n"], "diff": round(pr - m["win_rate"], 4),
                     "inside": abs(pr - m["win_rate"]) <= margin, "errors": p["errors"]})
    mae = sum(abs(r["diff"]) for r in rows) / len(rows) if rows else None
    rho = spearman([r["real"] for r in rows], [r["pilot"] for r in rows])
    return {"pairs": rows, "mae": mae, "inside_share": (sum(r["inside"] for r in rows) / len(rows)) if rows else None,
            "spearman": rho, "errors": sum(r["errors"] for r in rows)}


def report(res: dict, meta: dict) -> str:
    lines = ["# v11 step 0: pilots vs real leaderboard matchups", "",
             f"Field days: {', '.join(meta.get('days', []))}. Pairs compared: {len(res['pairs'])}.", "",
             "| deck A | deck B | real A win | real matches | pilots' A win | pilot matches | diff | inside margin |",
             "|---|---|---|---|---|---|---|---|"]
    for r in sorted(res["pairs"], key=lambda r: -abs(r["diff"])):
        lines.append(f"| {r['a']} | {r['b']} | {r['real']:.3f} | {r['real_matches']} | {r['pilot']:.3f} | "
                     f"{r['pilot_matches']} | {r['diff']:+.3f} | {'yes' if r['inside'] else 'no'} |")
    fmt = (lambda v, f: f.format(v) if v is not None else "n/a")
    lines += ["", f"Mean absolute error: {fmt(res['mae'], '{:.3f}')}",
              f"Pairs inside the combined 95% margin: {fmt(res['inside_share'], '{:.0%}')}",
              f"Rank correlation (Spearman): {fmt(res['spearman'], '{:.2f}')}",
              f"Errors in pilot games: {res['errors']}",
              ("Pass (§6): rank correlation >= 0.8 and the error within the real rates' own noise "
               "(most pairs inside the margin).")]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="", help="only runs.jsonl lines at or after this time (YYYYmmdd-HHMMSS)")
    ap.add_argument("--decks", type=Path, default=ROOT / "decks" / "meta")
    ap.add_argument("--runs", type=Path, default=ROOT / "logs" / "runs.jsonl")
    ap.add_argument("--min-real", type=int, default=30, help="pairs with fewer real matches are left out")
    args = ap.parse_args()
    meta = json.loads((args.decks / "meta.json").read_text())
    lines = [json.loads(x) for x in args.runs.read_text().splitlines()] if args.runs.exists() else []
    res = compare(meta.get("matchups", []), pilot_results(lines, args.since), args.min_real)
    text = report(res, meta)
    print(text, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "field_check.md").write_text(text + "\n")
    (OUT / "field_check.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
