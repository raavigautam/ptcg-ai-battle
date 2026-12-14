"""Compare a ladder run with the agent's real Kaggle results against the same decks.

Reads the ladder's lines in logs/runs.jsonl (one per pool deck) and `kaggle_v2` in
decks/pool/pool.json (sub-v1's result against that player on the leaderboard). The ladder
is trusted to stand in for the leaderboard when, for the agent that played on Kaggle (v2):
- its mean ladder win rate over the real decks is close to its Kaggle record (8-17, 32%);
- decks it lost to on Kaggle rank below decks it beat (AUC: the chance that a Kaggle-won
  deck has a higher ladder win rate than a Kaggle-lost one; 0.5 = no signal).

  python tools/ladder_calibration.py [--since YYYYmmdd-HHMMSS]
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def auc(won: list[float], lost: list[float]) -> float | None:
    if not won or not lost:
        return None
    pairs = [(w > lo) + 0.5 * (w == lo) for w in won for lo in lost]
    return sum(pairs) / len(pairs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="", help="only ladder lines from runs at or after this stamp")
    args = ap.parse_args()
    pool = json.loads((ROOT / "decks/pool/pool.json").read_text())
    kaggle = {Path(d["file"]).stem: d.get("kaggle_v2") for d in pool["decks"]}
    rows = {}
    runs = ROOT / "logs" / "runs.jsonl"
    for line in runs.read_text().splitlines() if runs.exists() else []:
        r = json.loads(line)
        deck = str(r.get("b", "")).rstrip("/").rsplit("/", 1)[-1]
        if deck in kaggle and str(r.get("time", "")) >= args.since:
            rows[deck] = r
    print("== LADDER CALIBRATION (ladder win rate vs Kaggle result of v2)")
    won, lost = [], []
    for deck, r in sorted(rows.items(), key=lambda kv: kv[1]["match_win_rate"]):
        k = kaggle[deck]
        print(f"  {r['match_win_rate'] * 100:5.1f}%  kaggle {k or '-':5}  {deck}  "
              f"(errors {r.get('errors_a')}/{r.get('errors_b')}, fallbacks b {r.get('fallbacks_b')}, "
              f"ms/move b {r.get('avg_ms_b')} max {r.get('max_ms_b')})")
        if k == "won":
            won.append(r["match_win_rate"])
        elif k == "lost":
            lost.append(r["match_win_rate"])
    real = won + lost
    if real:
        print(f"  real decks: {len(real)}, mean ladder win rate {sum(real) / len(real) * 100:.1f}% "
              f"(Kaggle: {len(won)}-{len(lost)}, {len(won) / len(real) * 100:.0f}%)")
        a = auc(won, lost)
        print(f"  AUC (Kaggle-won decks rank above Kaggle-lost decks): {a:.2f}" if a is not None else "  AUC: n/a")


if __name__ == "__main__":
    main()
