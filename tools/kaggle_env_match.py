"""Play the built submission through Kaggle's own cabt environment (run inside Docker).

This is the reference check: Kaggle's environment code, Kaggle's Linux engine, and the
submission archive unpacked to /kaggle_simulations/agent as on the leaderboard.

Usage (from the repo root):
  ./scripts/build_submission.sh
  ./scripts/docker.sh python tools/kaggle_env_match.py first -n 50
  ./scripts/docker.sh python tools/kaggle_env_match.py random -n 50 --html 1

Opponent: "random", "first", or a path to another agent's main.py.
Seats alternate between matches. Summary goes to logs/runs.jsonl with "env": "kaggle".
--html N saves the first N matches as Kaggle's visual replay in replays/kaggle_env/.
"""

import argparse
import datetime as dt
import json
import shutil
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUBMISSION = ROOT / "dist" / "submission.tar.gz"
AGENT_DIR = Path("/kaggle_simulations/agent")


def unpack_submission() -> str:
    if not SUBMISSION.exists():
        sys.exit("dist/submission.tar.gz not found. Run ./scripts/build_submission.sh first.")
    if AGENT_DIR.exists():
        shutil.rmtree(AGENT_DIR)
    AGENT_DIR.mkdir(parents=True)
    with tarfile.open(SUBMISSION) as tar:
        tar.extractall(AGENT_DIR, filter="data")
    return str(AGENT_DIR / "main.py")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("opponent", help='"random", "first", or path to another main.py')
    ap.add_argument("-n", "--matches", type=int, default=20)
    ap.add_argument("--html", type=int, default=0, help="save the first N matches as HTML replays")
    args = ap.parse_args()

    from kaggle_environments import make

    ours = unpack_submission()
    w = l = d = errors_ours = errors_opp = 0
    game_w = game_l = 0
    t0 = time.time()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for m in range(args.matches):
        seat = m % 2
        players = [ours, args.opponent] if seat == 0 else [args.opponent, ours]
        env = make("cabt", debug=False)
        env.run(players)
        final = env.steps[-1]
        me, opp = final[seat], final[1 - seat]
        if me.status in ("ERROR", "INVALID", "TIMEOUT"):
            errors_ours += 1
            print(f"match {m}: our agent ended with status {me.status}: {env.steps[0][0].get('error', '')}")
        if opp.status in ("ERROR", "INVALID", "TIMEOUT"):
            errors_opp += 1
        if me.reward == 1:
            w += 1
        elif me.reward == -1:
            l += 1
        else:
            d += 1
        result = getattr(env, "result", None) or [0, 0, 0]
        game_w += result[seat]
        game_l += result[1 - seat]
        if m < args.html:
            out = ROOT / "replays" / "kaggle_env" / f"{stamp}_m{m:03d}_seat{seat}.html"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(env.render(mode="html"))

    n = args.matches
    rate = (w + 0.5 * d) / n
    se = (rate * (1 - rate) / n) ** 0.5
    summary = {"run": f"{stamp}_submission-vs-{Path(args.opponent).name}", "env": "kaggle", "time": stamp,
               "a": "dist/submission.tar.gz", "b": args.opponent, "matches": n, "bo": 3,
               "match_win_rate": round(rate, 4), "match_w": w, "match_l": l, "match_d": d,
               "game_w": game_w, "game_l": game_l, "errors_a": errors_ours, "errors_b": errors_opp,
               "seconds": round(time.time() - t0, 1)}
    (ROOT / "logs").mkdir(exist_ok=True)
    with open(ROOT / "logs" / "runs.jsonl", "a") as f:
        f.write(json.dumps(summary) + "\n")
    print(f"[kaggle env] submission vs {args.opponent}: {w}-{l}-{d} in {n} BO3 matches"
          f"  win rate {rate:.1%} ± {1.96 * se:.1%} (95%)")
    print(f"games {game_w}-{game_l}  errors ours/opp {errors_ours}/{errors_opp}  [{summary['seconds']}s]")


if __name__ == "__main__":
    main()
