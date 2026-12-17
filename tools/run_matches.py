"""Local match runner for the cabt engine.

Plays best-of-3 matches between two agents the way Kaggle's `cabt` environment does:
- each agent returns its deck on the first call of every game
- seat 0 chooses whether to go first in games 1 and 3, seat 1 in game 2
- an invalid answer or an exception loses the whole match

Agents:
  random, first                  the built-in Kaggle starter bots (with their deck)
  path/to/dir                    a folder with main.py (+ deck.csv), e.g. agent/

Usage:
  python tools/run_matches.py agent random -n 200
  python tools/run_matches.py agent first -n 200 --replays all
  python tools/run_matches.py agent first -n 2000 --workers 0    # one process per CPU

Writes gzipped replays (.jsonl.gz) to replays/<run>/ and one summary line per run to logs/runs.jsonl
(both git-ignored). Seats alternate between matches.

--workers N plays matches in N processes (0 = all available CPUs), one match per task. Each
worker loads its own engine and agents, because the engine keeps one game in global state.
With --seed S, match m reseeds Python's `random` with S*1_000_003 + m, so the starter bots'
choices don't depend on the worker count. (The engine shuffles with std::random_device, so
games still aren't fully reproducible without --engine-seed.)

--engine-seed S seeds the engine's own randomness (shuffles, coin flips) through
tools/engine_seed/rd_shim.c (local evals only; see tools/seeded_engine.py), and pairs the
matches: 2k and 2k+1 get the same seeds with seats swapped. Each worker first checks that
the same seed replays the same game, and stops the run if not. The summary adds the paired
win rate and its pair-based 95% margin. Use an even -n.

--search-inputs keeps each decision's `search_begin_input` (the engine's compact position) in
the replay, so tools/turn_regret.py can restart searches from recorded positions offline (v11
step 1). Replays grow a few times; use it only for runs that feed the regret probe.

Needs the engine built for this machine in data/local/cg: run ./scripts/build_engine.sh.
"""

import argparse
import datetime as dt
import gzip
import json
import math
import os
import random
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import seeded_engine  # tools/ is on sys.path when run as a script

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
            self._watch_search()

    def _watch_search(self) -> None:
        """v11 step 1 (measurement only, play unchanged): agents without LAST_SEARCH (v7, v8) still
        log every search through search_core.log_search; keep the last record so the replay gets
        the search's prediction (mean leaf score per candidate) for every searched decision."""
        core = self.module.get("search_core")
        if core is None or not callable(getattr(core, "log_search", None)) or "LAST_SEARCH" in self.module:
            return
        original = core.log_search
        self._last_log = None

        def log_search(rec, _orig=original):
            self._last_log = rec
            return _orig(rec)

        core.log_search = log_search

    def deck(self) -> list[int]:
        if self.module is None:
            return list(STARTER_DECK)
        return self.fn({"select": None, "logs": [], "current": None})

    def act(self, obs: dict) -> tuple[list[int], str]:
        self._last_log = None
        choice = self.fn(obs)
        reason = self.module.get("LAST_REASON", "") if self.module else self.spec
        return choice, reason

    def prediction(self) -> dict | None:
        """v11 step 1: the agent's own chain prediction for the turn it is planning, if it publishes one
        as LAST_PREDICTION (damage, ko, prizes, reply_prizes, win; tools/turn_metrics.py scores it)."""
        pred = self.module.get("LAST_PREDICTION") if self.module else None
        return pred if isinstance(pred, dict) else None

    def search_info(self) -> dict | None:
        """v9: the agent's record of the search it ran for its last move (LAST_SEARCH:
        candidates, mean leaf scores, v6's move), kept in the replay as Mode B's teacher."""
        info = self.module.get("LAST_SEARCH") if self.module else None
        if isinstance(info, dict):
            return info
        rec = getattr(self, "_last_log", None)
        if isinstance(rec, dict) and rec.get("means"):
            return {"cands": rec.get("candidates"), "means": rec["means"], "base": rec.get("v6"),
                    "chosen": rec.get("chosen"), "worlds": rec.get("worlds", 0), "source": "log_search"}
        return None


def load_like_kaggle(path: str) -> dict:
    """Load main.py the way kaggle_environments/agent.py does, so its quirks show up here.

    exec() in an empty namespace (no __file__ or __name__), the agent's folder on sys.path
    only while the file runs, and the agent is the last callable defined. Returns the
    namespace, with the chosen callable under "__agent__".
    """
    code = compile(Path(path).read_text(), path, "exec")
    env: dict = {}
    folder = Path(path).parent
    # Each agent gets its own copy of its helper modules (policy_features, search_core...): Kaggle
    # runs each agent alone, but here two agents share one process and sys.modules would hand the
    # second agent the first one's modules of the same name (v10 vs v9 differ in policy_features).
    own = {p.stem for p in folder.glob("*.py")} - {"main"}
    saved = {m: sys.modules.pop(m) for m in list(sys.modules) if m in own}
    sys.path.insert(0, str(folder))
    try:
        exec(code, env)  # noqa: S102 - same loading as Kaggle, own agent files only
    finally:
        sys.path.remove(str(folder))
        for m in own:
            sys.modules.pop(m, None)
        sys.modules.update(saved)
    callables = [v for v in env.values() if callable(v)]
    if not callables:
        raise RuntimeError(f"{path} defines no callable")
    env["__agent__"] = callables[-1]
    return env


def obs_view(obs: dict, keep_input: bool = False) -> dict:
    """What a replay line keeps of an observation (drops the engine's search blob unless
    `keep_input`, --search-inputs)."""
    return {k: v for k, v in obs.items() if keep_input or k != "search_begin_input"}


def play_game(game, agents, decks, reverse, log, seed=None, round_no=None, keep_input=False):
    """Play one game. Returns (winner index or 2 for draw, error_player or None, stats).

    `round_no` is added to every observation as `current.round`, as Kaggle does (1, 2, 3 in a
    match): agents keep their module state across a match's games and can tell them apart."""
    if seed is not None:
        game.seed(seed)
    obs, start = game.battle_start(decks[0], decks[1], reverse)
    if obs is None:
        return None, start.errorPlayer, {"deck_error": start.errorType}
    stats = {"decisions": [0, 0], "time": [0.0, 0.0], "max_time": [0.0, 0.0], "fallbacks": [0, 0]}
    log({"event": "start", "decks": [list(decks[0]), list(decks[1])], "reverse": reverse,
         **({"engine_seed": seed} if seed is not None else {}),
         **({"engine_round": obs["current"].get("round", "absent")} if round_no is not None else {})})
    try:
        while obs["current"]["result"] < 0:
            if round_no is not None:
                obs["current"]["round"] = round_no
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
            searched = agents[p].search_info()
            pred = agents[p].prediction()
            log({"event": "decision", "player": p, "turn": obs["current"]["turn"],
                 "choice": choice, "reason": reason, "ms": round(dt_ * 1000, 2), "obs": obs_view(obs, keep_input),
                 **({"search": searched} if searched else {}), **({"pred": pred} if pred else {})})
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


def play_match(game, agents, bo, log, seeds=None, keep_input=False):
    """Best-of-`bo` match. Returns (wins per player, draws, error_player, per-game stats).

    `seeds(g)` gives game g's engine seed when the engine is seeded (--engine-seed)."""
    wins, draws, games = [0, 0], 0, []
    decks = [agents[0].deck(), agents[1].deck()]
    for g in range(bo):
        remain = bo - g
        if wins[0] > wins[1] + remain or wins[1] > wins[0] + remain:
            break
        lines = []
        winner, err, stats = play_game(game, agents, decks, reverse=g % 2 != 0, log=lines.append,
                                       seed=seeds(g) if seeds else None, round_no=g + 1,
                                       keep_input=keep_input)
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


def available_cpus() -> int:
    """CPUs this process may use: affinity mask, capped by a cgroup v2 quota (containers)."""
    try:
        n = len(os.sched_getaffinity(0))
    except AttributeError:  # macOS
        n = os.cpu_count() or 1
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            n = min(n, max(1, int(quota) // int(period)))
    except (OSError, ValueError):
        pass
    return n


# Per-process state: the engine, both agents and run settings. Filled by init_worker, in
# each pool worker or in the main process when --workers is 1.
_W: dict = {}


def init_worker(a: str, b: str, bo: int, replays: str, replay_dir: Path, seed: int | None,
                engine_seed: int | None = None, search_inputs: bool = False):
    if seed is None:
        random.seed()  # fresh entropy: forked workers would otherwise share one random state
    if engine_seed is not None:
        shim = seeded_engine.load_shim()  # before the engine loads, so it takes random_device
        game = seeded_engine.SeededGame(load_engine(), shim)
        msg = seeded_engine.check_seeding(game, (STARTER_DECK, STARTER_DECK))
        if not _W.get("seed_checked"):
            print(msg, flush=True)
    else:
        game = load_engine()
    _W.update(game=game, agents=[Agent(a, 0), Agent(b, 1)], bo=bo, replays=replays,
              replay_dir=replay_dir, seed=seed, engine_seed=engine_seed, seed_checked=True,
              search_inputs=search_inputs)


def run_match(m: int) -> dict:
    """Play match m in this process. Seats alternate: A is player 0 in even matches."""
    if _W["seed"] is not None:
        random.seed(_W["seed"] * 1_000_003 + m)
    agents, replays, replay_dir = _W["agents"], _W["replays"], _W["replay_dir"]
    a_seat = m % 2
    seated = [agents[0], agents[1]] if a_seat == 0 else [agents[1], agents[0]]

    def log(g, winner, lines):
        a_lost = winner is not None and winner not in (a_seat, 2)
        if replays == "all" or (replays == "losses" and a_lost):
            path = replay_dir / f"m{m:04d}_g{g}_aseat{a_seat}.jsonl.gz"
            with gzip.open(path, "wt") as f:
                for line in lines:
                    f.write(json.dumps(line) + "\n")
                f.write(json.dumps({"event": "result", "winner": winner, "a_seat": a_seat,
                                    "agents": [s.spec for s in seated]}) + "\n")

    es = _W.get("engine_seed")
    seeds = (lambda g: seeded_engine.game_seed(es, m // 2, g)) if es is not None else None
    wins, draws, err, games = play_match(_W["game"], seated, _W["bo"], log, seeds,
                                         keep_input=_W.get("search_inputs", False))
    return {"m": m, "a_seat": a_seat, "wins": wins, "draws": draws, "err": err, "games": games}


def run_all(args, replay_dir: Path, workers: int):
    """Yield each match's result as it finishes (in order when workers == 1)."""
    init_args = (args.a, args.b, args.bo, args.replays, replay_dir, args.seed, args.engine_seed,
                 args.search_inputs)
    if workers == 1:
        init_worker(*init_args)
        for m in range(args.matches):
            yield run_match(m)
        return
    with ProcessPoolExecutor(max_workers=workers, initializer=init_worker, initargs=init_args) as pool:
        futures = [pool.submit(run_match, m) for m in range(args.matches)]
        for fut in as_completed(futures):
            yield fut.result()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("a", help="agent A (the one being tested)")
    ap.add_argument("b", help="agent B (opponent)")
    ap.add_argument("-n", "--matches", type=int, default=100)
    ap.add_argument("--bo", type=int, default=3, help="games per match (Kaggle uses 3)")
    ap.add_argument("--replays", choices=["losses", "all", "none"], default="losses",
                    help="which of A's games to save in full (default: losses)")
    ap.add_argument("--seed", type=int, default=None,
                    help="seed for the starter bots' random choices (match m uses seed*1_000_003 + m)")
    ap.add_argument("--engine-seed", type=int, default=None,
                    help="seed the engine (local evals only) and pair matches 2k/2k+1 with seats swapped")
    ap.add_argument("--search-inputs", action="store_true",
                    help="keep search_begin_input in replays (for tools/turn_regret.py)")
    ap.add_argument("--workers", type=int, default=1,
                    help="processes to play matches in (default 1; 0 = all available CPUs)")
    args = ap.parse_args()
    if args.workers < 0:
        ap.error("--workers must be 0 or more")
    workers = min(args.workers or available_cpus(), max(args.matches, 1))

    names = [spec.rstrip("/").split("/")[-1] for spec in (args.a, args.b)]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    run = f"{stamp}_{names[0]}-vs-{names[1]}"
    replay_dir = ROOT / "replays" / run
    if args.replays != "none":
        replay_dir.mkdir(parents=True, exist_ok=True)

    res = {"match_w": 0, "match_l": 0, "match_d": 0, "game_w": 0, "game_l": 0, "game_d": 0,
           "errors_a": 0, "errors_b": 0, "fallbacks_a": 0, "decisions_a": 0, "time_a": 0.0,
           "max_ms_a": 0.0, "turns": 0, "games": 0,
           "fallbacks_b": 0, "decisions_b": 0, "time_b": 0.0, "max_ms_b": 0.0}
    scores: dict[int, float] = {}  # A's match score per match, for paired stats
    t_start = time.time()
    n = args.matches
    step = max(1, math.ceil(n / 20))  # progress about every 5%
    for done, r in enumerate(run_all(args, replay_dir, workers), start=1):
        a_seat, wins, err = r["a_seat"], r["wins"], r["err"]
        a_w, b_w = wins[a_seat], wins[1 - a_seat]
        if err is not None:
            res["errors_a" if err == a_seat else "errors_b"] += 1
            res["match_l" if err == a_seat else "match_w"] += 1
            scores[r["m"]] = 0.0 if err == a_seat else 1.0
        elif a_w > b_w:
            res["match_w"] += 1
            scores[r["m"]] = 1.0
        elif b_w > a_w:
            res["match_l"] += 1
            scores[r["m"]] = 0.0
        else:
            res["match_d"] += 1
            scores[r["m"]] = 0.5
        res["game_w"] += a_w
        res["game_l"] += b_w
        res["game_d"] += r["draws"]
        for g in r["games"]:
            if "decisions" in g:
                res["decisions_a"] += g["decisions"][a_seat]
                res["time_a"] += g["time"][a_seat]
                res["max_ms_a"] = max(res["max_ms_a"], g["max_time"][a_seat] * 1000)
                res["fallbacks_a"] += g["fallbacks"][a_seat]
                b_seat = 1 - a_seat
                res["decisions_b"] += g["decisions"][b_seat]
                res["time_b"] += g["time"][b_seat]
                res["max_ms_b"] = max(res["max_ms_b"], g["max_time"][b_seat] * 1000)
                res["fallbacks_b"] += g["fallbacks"][b_seat]
                res["turns"] += g.get("turns", 0)
                res["games"] += 1
        if done % step == 0 or done == n:
            print(f"[{done}/{n} {done / n:.0%}] A {res['match_w']}-{res['match_l']}-{res['match_d']}"
                  f"  errors A/B {res['errors_a']}/{res['errors_b']}  {time.time() - t_start:.0f}s",
                  flush=True)

    played = res["match_w"] + res["match_l"] + res["match_d"]
    summary = {
        "run": run, "time": stamp, "a": args.a, "b": args.b, "matches": n, "bo": args.bo,
        "workers": workers,
        "match_win_rate": round((res["match_w"] + 0.5 * res["match_d"]) / max(played, 1), 4),
        "match_w": res["match_w"], "match_l": res["match_l"], "match_d": res["match_d"],
        "game_w": res["game_w"], "game_l": res["game_l"], "game_d": res["game_d"],
        "errors_a": res["errors_a"], "errors_b": res["errors_b"], "fallbacks_a": res["fallbacks_a"],
        "avg_ms_a": round(1000 * res["time_a"] / max(res["decisions_a"], 1), 3),
        "max_ms_a": round(res["max_ms_a"], 2),
        "fallbacks_b": res["fallbacks_b"],
        "avg_ms_b": round(1000 * res["time_b"] / max(res["decisions_b"], 1), 3),
        "max_ms_b": round(res["max_ms_b"], 2),
        "avg_turns": round(res["turns"] / max(res["games"], 1), 1),
        "seconds": round(time.time() - t_start, 1),
        "replays": str(replay_dir.relative_to(ROOT)) if args.replays != "none" else None,
    }
    if args.engine_seed is not None:
        summary["engine_seed"] = args.engine_seed
        summary["paired"] = seeded_engine.paired_stats(scores)
    (ROOT / "logs").mkdir(exist_ok=True)
    with open(ROOT / "logs" / "runs.jsonl", "a") as f:
        f.write(json.dumps(summary) + "\n")

    se = (summary["match_win_rate"] * (1 - summary["match_win_rate"]) / max(played, 1)) ** 0.5
    print(f"{args.a} vs {args.b}: {res['match_w']}-{res['match_l']}-{res['match_d']} in {n} BO{args.bo} matches"
          f"  win rate {summary['match_win_rate']:.1%} ± {1.96 * se:.1%} (95%)")
    print(f"games {res['game_w']}-{res['game_l']}-{res['game_d']}  errors A/B {res['errors_a']}/{res['errors_b']}"
          f"  fallbacks A {res['fallbacks_a']}  avg {summary['avg_ms_a']} ms/move (max {summary['max_ms_a']})"
          f"  avg turns {summary['avg_turns']}  [{summary['seconds']}s]")
    if summary.get("paired"):
        p = summary["paired"]
        print(f"paired (engine seed {args.engine_seed}): {p['rate']:.1%} ± {p['margin95']:.1%} (95%) over"
              f" {p['pairs']} seat-swapped pairs; A won both {p['a_both']}, B won both {p['b_both']},"
              f" split {p['split']}")
    if summary["replays"]:
        print(f"replays: {summary['replays']}")


if __name__ == "__main__":
    main()
