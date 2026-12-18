"""Download a submission's leaderboard episodes from Kaggle and turn them into replays.

Runs where the Kaggle token is (Railway). For each finished episode of the submission it
downloads Kaggle's replay JSON and our agent's logs, then rebuilds every game in the
local runner's replay format (the same rebuild as tools/kaggle_env_match.py), so
tools/replay_pages.py and tools/analyze_losses.py work on real leaderboard games, with
the opponent's real deck.

Usage (from the repo root):
  python tools/kaggle_episodes.py 59849224            # all episodes of submission 59849224
  python tools/kaggle_episodes.py 59849224 --limit 50

Writes:
  replays/<stamp>_kaggle-ladder-<sub>/ep<episode>_g<game>_aseat<seat>.jsonl.gz
  logs/kaggle_episodes/<sub>/episode-<id>-replay.json and our agent's logs (raw)
  logs/kaggle_episodes/<sub>/episodes.jsonl: one line per episode (opponent, seat, result,
  statuses, game score, opponent deck)
and prints a table of episodes and a summary (also appended to logs/runs.jsonl).
"""

import argparse
import collections
import csv
import datetime as dt
import gzip
import io
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from kaggle_env_match import games_from_env

TIMEOUT = 120  # seconds per Kaggle CLI call


class AgentState(dict):
    """A step's agent entry from replay JSON, readable like kaggle_environments' Struct."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as e:
            raise AttributeError(name) from e


def kaggle(*args: str) -> str:
    r = subprocess.run(["kaggle", "competitions", *args], capture_output=True, text=True, timeout=TIMEOUT,
                       check=False)
    if r.returncode != 0:
        raise RuntimeError(f"kaggle competitions {' '.join(args)} failed: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def list_episodes(sub: str) -> list[dict]:
    out = kaggle("episodes", sub, "-v")
    lines = out.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith("id,")), 0)  # skip CLI warnings
    rows = list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))
    rows = [r for r in rows if str(r.get("id", "")).isdigit()]  # drop the CLI's trailing hint line
    return sorted(rows, key=lambda r: r.get("createTime", ""), reverse=True)


def our_seat(replay: dict, sub: str, teams: list[str]) -> int | None:
    info = replay.get("info") or {}
    for i, a in enumerate(info.get("Agents") or []):
        if str((a or {}).get("SubmissionId", "")) == sub:
            return i
    names = info.get("TeamNames") or []
    ours = [i for i, n in enumerate(names) if n in teams]
    if len(ours) == 1:
        return ours[0]
    if len(ours) == 2:
        return 0  # self-play (validation episode): both seats are us
    return None


def episode_record(ep_id: str, replay: dict, seat: int | None, keep_input: bool = False) -> tuple[dict, list[dict]]:
    steps = [[AgentState(a) for a in step] for step in replay.get("steps") or []]
    names = (replay.get("info") or {}).get("TeamNames") or ["?", "?"]
    rewards = replay.get("rewards") or [None, None]
    last = steps[-1] if steps else []
    statuses = [a.get("status") for a in last]
    games = games_from_env(SimpleNamespace(steps=steps), keep_input=keep_input) if steps else []
    winners = [g["winner"] for g in games]
    rec = {"episode": ep_id, "teams": names, "seat": seat, "rewards": rewards, "statuses": statuses,
           "game_winners": winners, "steps": len(steps)}
    if seat is not None:
        rec["opponent"] = names[1 - seat] if len(names) > 1 else "?"
        r = rewards[seat] if seat < len(rewards) else None
        rec["result"] = "won" if r == 1 else "lost" if r == -1 else "draw" if r == 0 else "?"
        rec["games"] = f"{winners.count(seat)}-{winners.count(1 - seat)}"
        rec["our_status"] = statuses[seat] if seat < len(statuses) else None
        if len(steps) > 1:
            rec["opponent_deck"] = list(steps[1][1 - seat].get("action") or [])
    return rec, games


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("submission", help="Kaggle submission id (see evals/submissions.md)")
    ap.add_argument("--limit", type=int, default=0, help="newest N episodes only (default: all)")
    ap.add_argument("--team", default="Bridgerunners,Gautam Reddy",
                    help="our team name(s), comma-separated; Kaggle replays carry names, not submission ids, "
                         "and a renamed team shows its old name in older episodes")
    ap.add_argument("--keep-input", action="store_true",
                    help="keep each observation's search input, so an agent can be re-run on the positions "
                         "(tools/model_replay.py); replays are much larger")
    args = ap.parse_args()
    sub = args.submission
    teams = [t.strip() for t in args.team.split(",") if t.strip()]

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    raw_dir = ROOT / "logs" / "kaggle_episodes" / sub
    raw_dir.mkdir(parents=True, exist_ok=True)
    replay_dir = ROOT / "replays" / f"{stamp}_kaggle-ladder-{sub}"
    replay_dir.mkdir(parents=True, exist_ok=True)

    episodes = list_episodes(sub)
    print(f"Submission {sub}: {len(episodes)} episodes listed")
    if episodes:
        print("columns:", ", ".join(episodes[0].keys()))
        print("states:", dict(collections.Counter(e.get("state") for e in episodes)),
              "types:", dict(collections.Counter(e.get("type") for e in episodes)))
    if args.limit:
        episodes = episodes[: args.limit]

    records = []
    for e in episodes:
        ep = str(e.get("id"))
        try:
            kaggle("replay", ep, "-p", str(raw_dir))
            path = raw_dir / f"episode-{ep}-replay.json"
            replay = json.loads(path.read_text())
        except Exception as ex:  # noqa: BLE001 - one bad episode must not stop the rest
            print(f"episode {ep}: replay not downloaded: {ex}")
            continue
        seat = our_seat(replay, sub, teams)
        try:
            rec, games = episode_record(ep, replay, seat, keep_input=args.keep_input)
        except Exception as ex:  # noqa: BLE001
            print(f"episode {ep}: could not rebuild games: {type(ex).__name__}: {ex}")
            continue
        rec.update({"type": e.get("type"), "created": e.get("createTime")})
        if seat is not None:
            try:
                kaggle("logs", ep, str(seat), "-p", str(raw_dir))
            except Exception as ex:  # noqa: BLE001
                print(f"episode {ep}: agent logs not downloaded: {ex}")
            for g, game in enumerate(games):
                with gzip.open(replay_dir / f"ep{ep}_g{g}_aseat{seat}.jsonl.gz", "wt") as f:
                    for line in game["lines"]:
                        f.write(json.dumps(line) + "\n")
                    f.write(json.dumps({"event": "result", "winner": game["winner"], "a_seat": seat,
                                        "agents": rec["teams"], "episode": ep}) + "\n")
        else:
            print(f"episode {ep}: can't tell which seat is ours; info = {json.dumps(replay.get('info'))[:300]}")
        records.append(rec)

    with open(raw_dir / "episodes.jsonl", "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in records)

    print(f"\n{'episode':>10}  {'type':<10} {'seat':>4}  {'result':<6} {'games':<5} {'status':<8} opponent")
    for r in records:
        print(f"{r['episode']:>10}  {str(r.get('type')).rsplit('_', 1)[-1][:10]:<10} {r.get('seat')!s:>4}  "
              f"{r.get('result', '?'):<6} {r.get('games', '?'):<5} {str(r.get('our_status'))[:8]:<8} "
              f"{r.get('opponent', '?')}")

    ladder = [r for r in records if r.get("seat") is not None and r.get("opponent") not in (None, "?")
              and "validation" not in str(r.get("type", "")).lower()]
    res = collections.Counter(r["result"] for r in ladder)
    bad = [r for r in records if r.get("our_status") not in (None, "DONE")]
    print(f"\nLadder episodes: {len(ladder)}  won {res['won']}  lost {res['lost']}  draw {res['draw']}")
    print(f"Episodes where our agent ended not DONE (error/timeout/invalid): {len(bad)}")
    for r in bad:
        print(f"  episode {r['episode']}: statuses {r['statuses']}")
    by_opp = collections.defaultdict(lambda: [0, 0])
    for r in ladder:
        by_opp[r["opponent"]][0 if r["result"] == "won" else 1] += 1
    for opp, (w, l) in sorted(by_opp.items(), key=lambda kv: -sum(kv[1])):
        print(f"  vs {opp}: {w}-{l}")

    decks = collections.Counter(tuple(sorted(r["opponent_deck"])) for r in ladder if r.get("opponent_deck"))
    print(f"Distinct opponent decks: {len(decks)} (lists are in the viewer and episodes.jsonl)")

    summary = {"run": replay_dir.name, "env": "kaggle-ladder", "time": stamp, "submission": sub,
               "episodes": len(records), "ladder": len(ladder), "won": res["won"], "lost": res["lost"],
               "not_done": len(bad), "replays": str(replay_dir.relative_to(ROOT))}
    with open(ROOT / "logs" / "runs.jsonl", "a") as f:
        f.write(json.dumps(summary) + "\n")


if __name__ == "__main__":
    main()
