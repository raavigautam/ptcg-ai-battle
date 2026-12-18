"""Play the built submission through Kaggle's own cabt environment (run inside Docker).

This is the reference check: Kaggle's environment code, Kaggle's Linux engine, and the
submission archive unpacked to /kaggle_simulations/agent as on the leaderboard.

Usage (from the repo root):
  ./scripts/build_submission.sh
  ./scripts/docker.sh python tools/kaggle_env_match.py first -n 50
  ./scripts/docker.sh python tools/kaggle_env_match.py random -n 50 --html 1

Opponent: "random", "first", or a path to another agent's main.py.
Seats alternate between matches. Summary goes to logs/runs.jsonl with "env": "kaggle".
--replays all|losses|none writes each game to replays/<run>/ in the local runner's format,
rebuilt from Kaggle's own step log, so tools/analyze_losses.py and tools/replay_pages.py
read it. Kaggle runs the agent in its own namespace, so the agent's reason for each move
isn't available; "ms" is the time Kaggle charged to the agent's 600 s budget.
--html N saves the first N matches as Kaggle's visual replay in replays/kaggle_env/.
"""

import argparse
import datetime as dt
import gzip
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
    """Unpack the archive into Kaggle's agent folder once per archive. Two checks can run side by side (vs first
    and vs random): a file lock makes the second wait, and it reuses the folder when the stamp matches the
    archive, so neither deletes the other's agent mid-game."""
    import fcntl
    if not SUBMISSION.exists():
        sys.exit("dist/submission.tar.gz not found. Run ./scripts/build_submission.sh first.")
    AGENT_DIR.parent.mkdir(parents=True, exist_ok=True)
    stamp_want = f"{SUBMISSION.stat().st_size}:{SUBMISSION.stat().st_mtime_ns}"
    with open(AGENT_DIR.parent / ".unpack.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        stamp = AGENT_DIR / ".unpacked_from"
        if not (stamp.exists() and stamp.read_text() == stamp_want):
            if AGENT_DIR.exists():
                shutil.rmtree(AGENT_DIR)
            AGENT_DIR.mkdir(parents=True)
            with tarfile.open(SUBMISSION) as tar:
                tar.extractall(AGENT_DIR, filter="data")
            stamp.write_text(stamp_want)
    return str(AGENT_DIR / "main.py")


def drop_blob(obs: dict) -> dict:
    return {k: v for k, v in dict(obs).items() if k != "search_begin_input"}


def games_from_env(env, keep_input: bool = False) -> list[dict]:
    """Rebuild each game of a finished match from Kaggle's step log. `keep_input` keeps each
    observation's `search_begin_input` when the log has it (v11 step 1: positions the forward
    model can restart from).

    steps[i] holds the observation the acting player saw; that player's action is in
    steps[i + 1]. The visualize data holds each game's final state (result >= 0).
    """
    steps = env.steps
    vis = steps[0][0].get("visualize") or []
    finals = [v for v in vis if v["current"]["result"] >= 0]
    decks = [list(steps[1][0].action or []), list(steps[1][1].action or [])]
    games: dict[int, list[dict]] = {}
    for i in range(1, len(steps) - 1):
        idx = next((j for j in range(2) if steps[i][j].status == "ACTIVE"), None)
        if idx is None:
            continue
        obs = steps[i][idx].observation
        if not obs.get("select") or not obs.get("current"):
            continue
        cur = obs["current"]
        if cur.get("yourIndex") != idx:
            continue  # a stale observation left over from the previous game
        left = obs.get("remainingOverageTime")
        after = steps[i + 1][idx].observation.get("remainingOverageTime")
        ms = round((left - after) * 1000, 2) if left is not None and after is not None else None
        games.setdefault(cur.get("round", 1), []).append(
            {"event": "decision", "player": idx, "turn": cur.get("turn"), "choice": steps[i + 1][idx].action,
             "reason": "", "ms": ms, "obs": dict(obs) if keep_input else drop_blob(obs)})
    out = []
    for g, rnd in enumerate(sorted(games)):
        lines = [{"event": "start", "decks": decks, "reverse": g % 2 != 0}, *games[rnd]]
        winner = None
        if g < len(finals):
            fin = finals[g]
            # The visualize log names types ("Result"); the replay format uses the engine's
            # numbers, and the readers only need the game-end one (type 23).
            logs = [{**lg, "type": 23} for lg in fin.get("logs", []) if lg.get("type") == "Result"]
            lines.append({"event": "final", "obs": {"current": fin["current"], "logs": logs}})
            winner = fin["current"]["result"]
        out.append({"lines": lines, "winner": winner})
    return out


def write_replays(env, m: int, seat: int, players, mode: str, replay_dir: Path) -> int:
    written = 0
    for g, game in enumerate(games_from_env(env)):
        lost = game["winner"] is not None and game["winner"] not in (seat, 2)
        if mode == "all" or (mode == "losses" and lost):
            path = replay_dir / f"m{m:04d}_g{g}_aseat{seat}.jsonl.gz"
            with gzip.open(path, "wt") as f:
                for line in game["lines"]:
                    f.write(json.dumps(line) + "\n")
                f.write(json.dumps({"event": "result", "winner": game["winner"], "a_seat": seat,
                                    "agents": players}) + "\n")
            written += 1
    return written


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("opponent", help='"random", "first", or path to another main.py')
    ap.add_argument("-n", "--matches", type=int, default=20)
    ap.add_argument("--replays", choices=["losses", "all", "none"], default="losses",
                    help="games to save in the local runner's replay format (default: losses)")
    ap.add_argument("--html", type=int, default=0, help="save the first N matches as HTML replays")
    ap.add_argument("--fail-on-error", action="store_true",
                    help="exit 1 if our agent made any error, so a chained submit doesn't run")
    args = ap.parse_args()

    from kaggle_environments import make

    ours = unpack_submission()
    w = l = d = errors_ours = errors_opp = 0
    game_secs: list[float] = []  # our agent's charged time per game
    move_ms_max = 0.0
    game_w = game_l = 0
    t0 = time.time()
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    run = f"{stamp}_kaggle-submission-vs-{Path(args.opponent).name}"
    replay_dir = ROOT / "replays" / run
    if args.replays != "none":
        replay_dir.mkdir(parents=True, exist_ok=True)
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
        try:
            for game in games_from_env(env):
                ms = [ln["ms"] for ln in game["lines"]
                      if ln.get("event") == "decision" and ln["player"] == seat and ln["ms"] is not None]
                if ms:
                    game_secs.append(sum(ms) / 1000)
                    move_ms_max = max(move_ms_max, max(ms))
        except Exception as e:  # noqa: BLE001 - timing is a diagnostic, not the check
            print(f"match {m}: timing not read: {type(e).__name__}: {e}")
        if args.replays != "none":
            names = ["submission", args.opponent] if seat == 0 else [args.opponent, "submission"]
            try:
                write_replays(env, m, seat, names, args.replays, replay_dir)
            except Exception as e:  # noqa: BLE001 - a replay bug must not stop the check
                print(f"match {m}: replay not written: {type(e).__name__}: {e}")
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
    summary = {"run": run, "env": "kaggle", "time": stamp,
               "a": "dist/submission.tar.gz", "b": args.opponent, "matches": n, "bo": 3,
               "match_win_rate": round(rate, 4), "match_w": w, "match_l": l, "match_d": d,
               "game_w": game_w, "game_l": game_l, "errors_a": errors_ours, "errors_b": errors_opp,
               "seconds": round(time.time() - t0, 1),
               "game_s_mean": round(sum(game_secs) / len(game_secs), 2) if game_secs else None,
               "game_s_max": round(max(game_secs), 2) if game_secs else None,
               "move_ms_max": round(move_ms_max, 1),
               "replays": str(replay_dir.relative_to(ROOT)) if args.replays != "none" else None}
    (ROOT / "logs").mkdir(exist_ok=True)
    with open(ROOT / "logs" / "runs.jsonl", "a") as f:
        f.write(json.dumps(summary) + "\n")
    print(f"[kaggle env] submission vs {args.opponent}: {w}-{l}-{d} in {n} BO3 matches"
          f"  win rate {rate:.1%} ± {1.96 * se:.1%} (95%)")
    print(f"games {game_w}-{game_l}  errors ours/opp {errors_ours}/{errors_opp}  [{summary['seconds']}s]")
    print(f"our time per game: mean {summary['game_s_mean']} s, max {summary['game_s_max']} s;"
          f" slowest move {summary['move_ms_max']} ms")
    if summary["replays"]:
        print(f"replays: {summary['replays']}")
    if args.fail_on_error and errors_ours:
        sys.exit(f"Stage 3 failed: our agent made {errors_ours} error(s)")


if __name__ == "__main__":
    main()
