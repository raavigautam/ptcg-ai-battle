"""Local match runner for the cabt engine.

Plays best-of-3 matches between two agents the way Kaggle's `cabt` environment does:
- each agent returns its deck on the first call of every game
- the player who lost the previous game chooses whether to go first in games 2 and 3
- an invalid answer or an exception loses the whole match

Agents:
  random, first                  the built-in Kaggle starter bots (with their deck)
  path/to/dir                    a folder with main.py (+ deck.csv), e.g. agent/

Usage:
  python tools/run_matches.py agent random -n 200
  python tools/run_matches.py agent first -n 200 --replays all

Writes gzipped replays (.jsonl.gz) to replays/<run>/ and one summary line per run to logs/runs.jsonl
(both git-ignored). Seats alternate between matches.

Needs the engine built for this machine in data/local/cg: run ./scripts/build_engine.sh.
"""

import argparse
import datetime as dt
import gzip
import json
import random
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = ROOT / "data" / "local"

STARTER_DECK = (
    [721] * 2 + [722] * 4 + [723] * 4 + [1092] + [1121] * 2 + [1145] * 2 + [1163] * 2
    + [1219] * 4 + [1227] * 4 + [1262] * 2 + [3] * 33
)


def load_engine():
    if not (ENGINE_DIR / "cg").exists():
        sys.exit(f"Engine not found in {ENGINE_DIR}/cg. Run ./scripts/build_engine.sh first.")
    sys.path.insert(0, str(ENGINE_DIR))
    from cg import game

    return game


class Agent:
    """Wraps a starter bot or an agent folder behind one interface."""

    def __init__(self, spec: str, slot: int):
        self.spec = spec
        self.name = spec.rstrip("/").split("/")[-1]
        self.module = None
        if spec == "random":
            self.fn = lambda o: random.sample(range(len(o["select"]["option"])), o["select"]["maxCount"])
        elif spec == "first":
            self.fn = lambda o: list(range(o["select"]["maxCount"]))
        else:
            path = str(Path(spec).resolve() / "main.py")
            self.module = load_like_kaggle(path)
            self.config = {"__raw_path__": path}
            fn = self.module["__agent__"]
            self.fn = lambda o: fn(o, self.config) if fn.__code__.co_argcount >= 2 else fn(o)

    def deck(self) -> list[int]:
        if self.module is None:
            return list(STARTER_DECK)
        return self.fn({"select": None, "logs": [], "current": None})

    def act(self, obs: dict) -> tuple[list[int], str]:
        choice = self.fn(obs)
        reason = self.module.get("LAST_REASON", "") if self.module else self.spec
        return choice, reason


def load_like_kaggle(path: str) -> dict:
    """Load main.py the way kaggle_environments/agent.py does, so its quirks show up here.

    exec() in an empty namespace (no __file__ or __name__), the agent's folder on sys.path
    only while the file runs, and the agent is the last callable defined. Returns the
    namespace, with the chosen callable under "__agent__".
    """
    code = compile(Path(path).read_text(), path, "exec")
    env: dict = {}
    sys.path.append(str(Path(path).parent))
    try:
        exec(code, env)  # noqa: S102 - same loading as Kaggle, own agent files only
    finally:
        sys.path.pop()
    callables = [v for v in env.values() if callable(v)]
    if not callables:
        raise RuntimeError(f"{path} defines no callable")
    env["__agent__"] = callables[-1]
    return env


def obs_view(obs: dict) -> dict:
    """What a replay line keeps of an observation (drops the engine's search blob)."""
    return {k: v for k, v in obs.items() if k != "search_begin_input"}


def play_game(game, agents, decks, reverse, log):
    """Play one game. Returns (winner index or 2 for draw, error_player or None, stats)."""
    obs, start = game.battle_start(decks[0], decks[1], reverse)
    if obs is None:
        return None, start.errorPlayer, {"deck_error": start.errorType}
    stats = {"decisions": [0, 0], "time": [0.0, 0.0], "max_time": [0.0, 0.0], "fallbacks": [0, 0]}
    try:
        while obs["current"]["result"] < 0:
            p = obs["current"]["yourIndex"]
            t0 = time.perf_counter()
            try:
                choice, reason = agents[p].act(obs)
            except Exception:  # noqa: BLE001 - any agent failure loses the match
                log({"event": "exception", "player": p, "error": traceback.format_exc()})
                return 1 - p, p, stats
            dt_ = time.perf_counter() - t0
            stats["decisions"][p] += 1
            stats["time"][p] += dt_
            stats["max_time"][p] = max(stats["max_time"][p], dt_)
            if reason.startswith("fallback"):
                stats["fallbacks"][p] += 1
            log({"event": "decision", "player": p, "turn": obs["current"]["turn"],
                 "choice": choice, "reason": reason, "ms": round(dt_ * 1000, 2), "obs": obs_view(obs)})
            try:
                obs = game.battle_select(choice)
            except Exception:  # noqa: BLE001 - any agent failure loses the match
                log({"event": "invalid", "player": p, "choice": choice})
                return 1 - p, p, stats
        log({"event": "final", "obs": obs_view(obs)})
        stats["turns"] = obs["current"]["turn"]
        stats["prizes_left"] = [len(pl["prize"]) for pl in obs["current"]["players"]]
        return obs["current"]["result"], None, stats
    finally:
        game.battle_finish()


def play_match(game, agents, bo, log):
    """Best-of-`bo` match. Returns (wins per player, draws, error_player, per-game stats)."""
    wins, draws, games = [0, 0], 0, []
    decks = [agents[0].deck(), agents[1].deck()]
    for g in range(bo):
        remain = bo - g
        if wins[0] > wins[1] + remain or wins[1] > wins[0] + remain:
            break
        lines = []
        winner, err, stats = play_game(game, agents, decks, reverse=g % 2 != 0, log=lines.append)
        games.append({"game": g, "winner": winner, "error_player": err, **stats})
        log(g, winner, lines)
        if err is not None:
            return wins, draws, err, games
        if winner == 2:
            draws += 1
        else:
            wins[winner] += 1
        if wins[0] * 2 > bo or wins[1] * 2 > bo:
            break
    return wins, draws, None, games


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", help="agent A (the one being tested)")
    ap.add_argument("b", help="agent B (opponent)")
    ap.add_argument("-n", "--matches", type=int, default=100)
    ap.add_argument("--bo", type=int, default=3, help="games per match (Kaggle uses 3)")
    ap.add_argument("--replays", choices=["losses", "all", "none"], default="losses",
                    help="which of A's games to save in full (default: losses)")
    ap.add_argument("--seed", type=int, default=None, help="seed for the starter bots' random choices")
    args = ap.parse_args()

    if args.seed is not None:
        random.seed(args.seed)
    game = load_engine()
    agents = [Agent(args.a, 0), Agent(args.b, 1)]
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run = f"{stamp}_{agents[0].name}-vs-{agents[1].name}"
    replay_dir = ROOT / "replays" / run
    if args.replays != "none":
        replay_dir.mkdir(parents=True, exist_ok=True)

    res = {"match_w": 0, "match_l": 0, "match_d": 0, "game_w": 0, "game_l": 0, "game_d": 0,
           "errors_a": 0, "errors_b": 0, "fallbacks_a": 0, "decisions_a": 0, "time_a": 0.0,
           "max_ms_a": 0.0, "turns": 0, "games": 0}
    t_start = time.time()
    for m in range(args.matches):
        a_seat = m % 2  # alternate who is player 0
        seated = [agents[0], agents[1]] if a_seat == 0 else [agents[1], agents[0]]

        def log(g, winner, lines, m=m, a_seat=a_seat, seated=seated):
            a_lost = winner is not None and winner not in (a_seat, 2)
            if args.replays == "all" or (args.replays == "losses" and a_lost):
                path = replay_dir / f"m{m:04d}_g{g}_aseat{a_seat}.jsonl.gz"
                with gzip.open(path, "wt") as f:
                    for line in lines:
                        f.write(json.dumps(line) + "\n")
                    f.write(json.dumps({"event": "result", "winner": winner, "a_seat": a_seat,
                                        "agents": [s.spec for s in seated]}) + "\n")

        wins, draws, err, games = play_match(game, seated, args.bo, log)
        a_w, b_w = wins[a_seat], wins[1 - a_seat]
        if err is not None:
            res["errors_a" if err == a_seat else "errors_b"] += 1
            res["match_l" if err == a_seat else "match_w"] += 1
        elif a_w > b_w:
            res["match_w"] += 1
        elif b_w > a_w:
            res["match_l"] += 1
        else:
            res["match_d"] += 1
        res["game_w"] += a_w
        res["game_l"] += b_w
        res["game_d"] += draws
        for g in games:
            if "decisions" in g:
                res["decisions_a"] += g["decisions"][a_seat]
                res["time_a"] += g["time"][a_seat]
                res["max_ms_a"] = max(res["max_ms_a"], g["max_time"][a_seat] * 1000)
                res["fallbacks_a"] += g["fallbacks"][a_seat]
                res["turns"] += g.get("turns", 0)
                res["games"] += 1

    n = args.matches
    played = res["match_w"] + res["match_l"] + res["match_d"]
    summary = {
        "run": run, "time": stamp, "a": args.a, "b": args.b, "matches": n, "bo": args.bo,
        "match_win_rate": round((res["match_w"] + 0.5 * res["match_d"]) / max(played, 1), 4),
        "match_w": res["match_w"], "match_l": res["match_l"], "match_d": res["match_d"],
        "game_w": res["game_w"], "game_l": res["game_l"], "game_d": res["game_d"],
        "errors_a": res["errors_a"], "errors_b": res["errors_b"], "fallbacks_a": res["fallbacks_a"],
        "avg_ms_a": round(1000 * res["time_a"] / max(res["decisions_a"], 1), 3),
        "max_ms_a": round(res["max_ms_a"], 2),
        "avg_turns": round(res["turns"] / max(res["games"], 1), 1),
        "seconds": round(time.time() - t_start, 1),
        "replays": str(replay_dir.relative_to(ROOT)) if args.replays != "none" else None,
    }
    (ROOT / "logs").mkdir(exist_ok=True)
    with open(ROOT / "logs" / "runs.jsonl", "a") as f:
        f.write(json.dumps(summary) + "\n")

    se = (summary["match_win_rate"] * (1 - summary["match_win_rate"]) / max(played, 1)) ** 0.5
    print(f"{args.a} vs {args.b}: {res['match_w']}-{res['match_l']}-{res['match_d']} in {n} BO{args.bo} matches"
          f"  win rate {summary['match_win_rate']:.1%} ± {1.96 * se:.1%} (95%)")
    print(f"games {res['game_w']}-{res['game_l']}-{res['game_d']}  errors A/B {res['errors_a']}/{res['errors_b']}"
          f"  fallbacks A {res['fallbacks_a']}  avg {summary['avg_ms_a']} ms/move (max {summary['max_ms_a']})"
          f"  avg turns {summary['avg_turns']}  [{summary['seconds']}s]")
    if summary["replays"]:
        print(f"replays: {summary['replays']}")


if __name__ == "__main__":
    main()
