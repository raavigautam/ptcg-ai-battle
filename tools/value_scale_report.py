"""Compare the learned value's search scores with v7's heuristic on the same leaves (v8 step 3).

Usage: python tools/value_scale_report.py logs/v8_on.jsonl

Reads search records that carry both `means` (learned value) and `means_h` (v7's heuristic,
logged on the same rollouts) and prints, for each scorer:
- the gap between the best candidate and v6's move (what SEARCH_MARGIN is compared with),
  and how often it clears the margin;
- the spread between the best and worst candidate;
- how often the two scorers rank the same candidate first, ignoring the margin;
- the model margin that would switch away from v6 as often as the heuristic does at its margin.
A margin tuned for one score scale can be far too strict or loose for the other.
"""

import json
import sys

MARGIN = 40.0


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else float("nan")


def summary(name: str, xs: list[float]) -> str:
    return (f"{name:<28} median {pct(xs, 0.5):8.1f}  p75 {pct(xs, 0.75):8.1f}  p90 {pct(xs, 0.9):8.1f}"
            f"  p99 {pct(xs, 0.99):8.1f}")


def gaps(recs: list[dict], key: str) -> tuple[list[float], list[float]]:
    gap, spread = [], []
    for r in recs:
        m = {int(k): v for k, v in r[key].items()}
        v6 = r["v6"]
        if v6 not in m:
            continue
        gap.append(max(m.values()) - m[v6])
        spread.append(max(m.values()) - min(m.values()))
    return gap, spread


def main(paths: list[str]) -> int:
    recs = []
    for p in paths:
        with open(p) as f:
            for ln in f:
                if ln.strip():
                    r = json.loads(ln)
                    if r.get("kind") == "search" and r.get("means") and r.get("means_h"):
                        recs.append(r)
    if not recs:
        print("value scale: no records with both means and means_h")
        return 1
    print(f"value scale: {len(recs)} searches scored by both the model and the heuristic")
    gm, sm = gaps(recs, "means")
    gh, sh = gaps(recs, "means_h")
    print(summary("model: best - v6", gm))
    print(summary("heuristic: best - v6", gh))
    print(summary("model: best - worst", sm))
    print(summary("heuristic: best - worst", sh))
    fm = sum(g >= MARGIN for g in gm) / len(gm)
    fh = sum(g >= MARGIN for g in gh) / len(gh)
    print(f"clears margin {MARGIN:g}: model {fm:.1%}, heuristic {fh:.1%}")
    same = 0
    for r in recs:
        m, h = r["means"], r["means_h"]
        same += max(m, key=m.get) == max(h, key=h.get)
    print(f"same top candidate (no margin): {same / len(recs):.1%}")
    # the model margin with the heuristic's switch rate
    target = sorted(gm, reverse=True)
    k = int(fh * len(target))
    if 0 < k < len(target):
        print(f"model margin matching the heuristic's switch rate ({fh:.1%}): {target[k]:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
