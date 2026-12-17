"""v11 step 1: top players' leaderboard games as replays, for the measurement layer (docs/strategy/v11.md, 8).

Owner, 2026-12-17: step 1 learns only from leaderboard data. This reads the newest --days daily
playground episode datasets (one whole-day download each, extract_value_features.day_zip), keeps
the top --top-frac of episodes by avg_score (--episodes in total, split evenly over the days),
skips episodes where a seat didn't end DONE, and rebuilds every game into the run_matches replay
format (kaggle_env_match.games_from_env), so tools/turn_metrics.py and tools/turn_regret.py read
them like our own games. Both seats are top players: the result line has no `a_seat`, and the
readers measure both seats' turns.

Each observation keeps `search_begin_input` when Kaggle's log has it (--keep-input, default on);
the summary prints the share of decisions that carry it, which decides whether the forward model
can restart from top players' positions (turn_regret's gap to top players).

Railway (Kaggle token). Usage:
  python tools/daily_turns.py --days 2 --episodes 400 [--top-frac 0.3] [--skip-days 0 | --date 2026-12-16]
Writes replays/<stamp>_daily-top/e<episode>_g<game>.jsonl.gz and prints one summary line.
"""

import argparse
import collections
import datetime as dt
import gzip
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def episode_games(replay: dict, keep_input: bool = True) -> list[dict]:
    """Games of one episode JSON in replay format, or [] if a seat didn't finish DONE."""
    from kaggle_env_match import games_from_env
    from kaggle_episodes import AgentState
    if any(s != "DONE" for s in replay.get("statuses") or []):
        return []
    steps = [[AgentState(a) for a in s] for s in replay.get("steps") or []]
    if len(steps) < 2:
        return []
    return games_from_env(SimpleNamespace(steps=steps), keep_input=keep_input)


def write_game(path: Path, game: dict, meta: dict) -> dict:
    """Write one game; returns counts of decisions and of those carrying search_begin_input."""
    dec = [ln for ln in game["lines"] if ln.get("event") == "decision"]
    with gzip.open(path, "wt") as f:
        for ln in game["lines"]:
            f.write(json.dumps(ln) + "\n")
        f.write(json.dumps({"event": "result", "winner": game["winner"], "a_seat": None,
                            "agents": ["daily-top", "daily-top"], **meta}) + "\n")
    return {"decisions": len(dec), "with_input": sum(1 for ln in dec if ln["obs"].get("search_begin_input"))}


def main() -> int:
    from extract_value_features import INDEX, csv_file, day_zip, zip_member
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--skip-days", type=int, default=0, help="skip the newest N days (e.g. kept for testing)")
    ap.add_argument("--date", default="", help="comma-separated dataset dates (YYYY-MM-DD) to read instead of the "
                                               "newest days, e.g. a day held out from a model being measured")
    ap.add_argument("--episodes", type=int, default=400, help="episodes in total")
    ap.add_argument("--top-frac", type=float, default=0.3)
    ap.add_argument("--no-keep-input", action="store_true", help="drop search_begin_input (smaller files)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = Path(args.out or ROOT / "replays" / f"{stamp}_daily-top")
    out.mkdir(parents=True, exist_ok=True)
    index = sorted(csv_file(INDEX, "manifest.csv"), key=lambda r: r["date"], reverse=True)
    index = [d for d in index if not d["daily_dataset_slug"].endswith("-index")]
    if args.date:
        want = {d.strip() for d in args.date.split(",") if d.strip()}
        index = [d for d in index if d["date"][:10] in want]
        missing = want - {d["date"][:10] for d in index}
        if missing:
            print(f"dates not in the index: {sorted(missing)}", flush=True)
    else:
        index = index[args.skip_days: args.skip_days + args.days]
    per_day = max(1, args.episodes // max(1, len(index)))
    c = collections.Counter()
    for day in index:
        ref = f"kaggle/{day['daily_dataset_slug']}"
        rows = sorted(csv_file(ref, "manifest.csv"), key=lambda r: float(r.get("avg_score") or 0), reverse=True)
        top = rows[: max(1, int(len(rows) * args.top_frac))][:per_day]
        if not top:
            continue
        print(f"{day['date']}: {len(rows)} episodes, taking {len(top)} (avg_score "
              f"{float(top[-1]['avg_score']):.0f}-{float(top[0]['avg_score']):.0f})", flush=True)
        try:
            zp = day_zip(ref)
        except Exception as e:  # noqa: BLE001 - a day Kaggle doesn't serve yet is skipped
            print(f"  skipping {ref}: {e}", flush=True)
            continue
        for r in top:
            ep = int(r["episode_id"])
            try:
                games = episode_games(json.loads(zip_member(str(zp), f"{ep}.json")), not args.no_keep_input)
            except Exception as e:  # noqa: BLE001 - one bad episode is counted, the run goes on
                c["errors"] += 1
                if c["errors"] <= 5:
                    print(f"  episode {ep}: {type(e).__name__}: {str(e)[:120]}", flush=True)
                continue
            if not games:
                c["not_done"] += 1
                continue
            c["episodes"] += 1
            for g, game in enumerate(games):
                got = write_game(out / f"e{ep}_g{g}.jsonl.gz", game,
                                 {"episode": ep, "score": float(r["avg_score"]), "date": day["date"]})
                c["games"] += 1
                c.update(got)
        shutil.rmtree(zp.parent, ignore_errors=True)
    share = c["with_input"] / max(c["decisions"], 1)
    print(f"daily_turns: {c['episodes']} episodes, {c['games']} games, {c['not_done']} not done, "
          f"{c['errors']} errors; {c['decisions']} decisions, {share:.1%} with search_begin_input -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
