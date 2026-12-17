"""v11 step 1: turn regret and the chain's simulated predictions, offline (docs/strategy/v11.md, section 6).

Restarts the engine's forward model from positions recorded in replays (run_matches.py
--search-inputs keeps `search_begin_input`) and, for a sample of the tested agent's turns:

1. Turn regret ("Choose"). At each single-pick decision of the turn (main phase and the other
   contexts the agents search), every option (up to --k) is played out in --worlds sampled worlds:
   the rest of our turn by the agent's own policy (v9: its policy prior; v8: its rules; no search
   inside), the opponent's reply by search_core.generic_choice, to the start of our next turn, and
   scored by one judge value model (P(win)). Hidden cards are drawn from the true lists (the
   replay holds both decks), so the regret is about planning, not reading the deck. Decision
   regret = value of the best option minus value of the move actually played, with split halves
   (best picked on half the worlds, both valued on the other half) so noise doesn't pass for
   regret. Turn regret = the largest decision regret in the turn: a lower bound on whole-turn
   regret (one deviation, then the agent's own policy), since whole-turn search is step 4.
2. Chain predictions ("Turn -> attack", "Attack -> prizes", "Prizes -> race"). From the turn's first
   decision, the move actually played is played out the same way; averaged over the worlds: damage
   to their side and knockout chance this turn, prizes taken this turn, prizes they take in the
   reply, P(win) after the reply. tools/turn_metrics.py --regret joins these with what happened.

Daily top-player games (tools/daily_turns.py; no a_seat): both seats are probed, with --core's
search_core.generic_choice playing the rest of the turn, and the decision "regret" becomes the gap
to top players: our model's best option's value minus the value of the move the top player made.
A positive gap means we disagree with a strong player; most of it is our model's error, and the
turns with the biggest gaps show where.

Engine needed (Railway). Usage:
  python tools/turn_regret.py replays/<run> --judge agents/v8 [--turns-per-game 6] [--worlds 16]
      [--k 10] [--decisions-per-turn 6] [--workers 0] [--out logs/turn_regret/<name>.jsonl]

The tested agent's folder is read from each replay (its policy plays our side in rollouts); the
judge folder needs value_weights.npz and card_table.json.
"""

import argparse
import gzip
import json
import random
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_matches
import turn_metrics as tm

ROOT = Path(__file__).resolve().parents[1]
SEARCH_CONTEXTS = {0, 3, 4, 15, 21}  # main, switch, to-active, target, attach-target (as the agents search)
_W: dict = {}


def split_regret(vals: dict, chosen: int) -> tuple[float, int]:
    """vals: option -> list of per-world values (same worlds for every option). The best option
    is picked on the even worlds and it and the chosen one are valued on the odd worlds (and the
    other way round, averaged), so the max over noisy means doesn't inflate the regret.
    Returns (regret >= 0 in P(win), best option by all worlds)."""
    n = min(len(v) for v in vals.values())
    best_all = max(vals, key=lambda c: (sum(vals[c][:n]) / n, c == chosen))
    if n < 2 or chosen not in vals:
        return 0.0, best_all
    out = []
    for pick_half, eval_half in ((0, 1), (1, 0)):
        idx_p = range(pick_half, n, 2)
        idx_e = list(range(eval_half, n, 2))
        best = max(vals, key=lambda c: (sum(vals[c][i] for i in idx_p), c == chosen))
        out.append(sum(vals[best][i] - vals[chosen][i] for i in idx_e) / len(idx_e))
    return max(0.0, sum(out) / 2), best_all


def candidates(sel: dict, chosen: int, k: int) -> list[int]:
    n = len(sel["option"])
    return ([chosen] + [i for i in range(n) if i != chosen])[:k]


def agent_parts(folder: str | None):
    """(search_core, ours_factory) for an agent folder, loaded the way Kaggle loads it; with no
    folder (daily top-player games), --core's search_core and its generic policy for both sides."""
    if folder in _W.setdefault("agents", {}):
        return _W["agents"][folder]
    if folder is None:
        core = tm.load_from(_W["args"].core, "search_core")
        _W["agents"][None] = (core, lambda: core.generic_choice)
        return _W["agents"][None]
    ns = run_matches.load_like_kaggle(str(Path(folder).resolve() / "main.py"))
    core = ns.get("search_core")
    if "rules_policy" in ns and "memory_copy" in ns:  # v7/v8: v6's rules, fresh per-game memory
        factory = lambda: ns["rules_policy"](ns["memory_copy"]())
    elif "ours_policy" in ns:  # v9+: the policy prior (or its generic fallback), no search
        factory = lambda: ns["ours_policy"]
    else:
        factory = lambda: core.generic_choice
    _W["agents"][folder] = (core, factory)
    return core, factory


def side_policies(core, factory, decks: list, seat: int):
    """(ours, theirs) for one rollout: with --move-models, step 3a's move model for each side's own
    deck (tools/move_policy.py); else the agent's or generic policy for us and generic_choice for them."""
    mp = _W.get("move_policy")
    if mp is not None:
        return mp.policy_for(decks[seat]), mp.policy_for(decks[1 - seat])
    return factory(), core.generic_choice


def play_out(core, api, root, option: int, me: int, turn: int, policies, before: dict, judge) -> dict:
    """Step `option` from the root, play to the end of our turn and then to the start of our next."""
    st = api.search_step(root.searchId, [option])
    st1 = core.rollout(st, me, turn + 1, policies)
    o1 = core.to_dict(st1.observation)
    st2 = core.rollout(st1, me, turn + 2, policies)
    o2 = core.to_dict(st2.observation)
    pb, p1, p2 = before["current"]["players"], o1["current"]["players"], o2["current"]["players"]
    v = judge.value(o2, me)
    return {"damage": tm.damage_dealt(pb[1 - me], p1[1 - me]), "ko": bool(tm.vanished(pb[1 - me], p1[1 - me])),
            "prizes": tm.prizes(pb[me]) - tm.prizes(p1[me]),
            "reply_prizes": tm.prizes(p1[1 - me]) - tm.prizes(p2[1 - me]),
            "v": 0.5 if v is None else v}


def probe_decision(ln: dict, decks: list, seat: int, folder: str, args, rng, chain: bool) -> dict:
    api = _W["api"]
    core, factory = agent_parts(folder)
    obs = ln["obs"]
    sel, cur = obs["select"], obs["current"]
    me, turn = cur["yourIndex"], cur["turn"]
    chosen = ln["choice"][0]
    cands = candidates(sel, chosen, args.k)
    vals = {c: [] for c in cands}
    sims = []
    refused = set()
    obs_cls = api.to_observation_class(obs)
    t0 = time.perf_counter()
    for _ in range(args.worlds):
        guess = core.guesses(obs, decks[seat], decks[1 - seat], rng)
        root = api.search_begin(obs_cls, *guess, [])
        row = {}
        try:
            for c in cands:
                if c in refused:
                    continue
                try:
                    r = play_out(core, api, root, c, me, turn, side_policies(core, factory, decks, seat),
                                 obs, _W["judge"])
                except ValueError:
                    refused.add(c)
                    continue
                row[c] = r
        finally:
            api.search_end()
        for c in cands:
            if c in row and c not in refused:
                vals[c].append(row[c]["v"])
        if chosen in row:
            sims.append(row[chosen])
    vals = {c: v for c, v in vals.items() if c not in refused and v}
    out = {"context": sel.get("context"), "options": len(sel["option"]), "chosen": chosen,
           "chosen_type": sel["option"][chosen].get("type"), "ms": round(1000 * (time.perf_counter() - t0))}
    if chosen not in vals or len(vals) < 2:
        out["regret"] = 0.0
        return out
    n = min(len(v) for v in vals.values())
    out["means"] = {str(c): round(sum(v[:n]) / n, 4) for c, v in vals.items()}
    out["regret"], best = split_regret(vals, chosen)
    out["best"], out["best_type"] = best, sel["option"][best].get("type")
    if chain and sims:
        k = len(sims)
        out["chain"] = {"pred_damage": sum(s["damage"] for s in sims) / k, "pred_ko": sum(s["ko"] for s in sims) / k,
                        "pred_prizes": sum(s["prizes"] for s in sims) / k,
                        "pred_reply_prizes": sum(s["reply_prizes"] for s in sims) / k,
                        "pred_v": sum(s["v"] for s in sims) / k}
    return out


def probe_game(path: str) -> list[dict]:
    """Probe one replay: A's turns (run_matches replays), or both seats' (daily top-player games,
    where the decision regret reads as our model's gap to the move a top player made)."""
    args = _W["args"]
    f = Path(path)
    lines = tm.read_replay(f)
    res = next((ln for ln in lines if ln.get("event") == "result"), {})
    start = next((ln for ln in lines if ln.get("event") == "start"), {})
    a, decks = res.get("a_seat"), start.get("decks")
    agents = res.get("agents") or []
    if not decks:
        return []
    rng = random.Random(f"{args.seed}:{f.name}")
    out = []
    for seat in ([a] if a is not None else [0, 1]):
        ok = seat < len(agents) and Path(agents[seat]).is_dir() and args.policy != "generic"
        out += probe_seat(f, lines, decks, seat, agents[seat] if ok else None, rng)
    return out


def probe_seat(f: Path, lines: list[dict], decks: list, a: int, folder: str | None, rng) -> list[dict]:
    args = _W["args"]
    mine = [ln for ln in lines if ln.get("event") == "decision" and ln.get("player") == a and ln.get("obs")
            and ln["obs"].get("search_begin_input") and ln["obs"]["current"].get("turn", 0) >= 1
            and tm.owner(ln["obs"]["current"]["turn"], ln["obs"]["current"].get("firstPlayer", 0)) == a]
    turns = sorted({ln["obs"]["current"]["turn"] for ln in mine})
    if args.turns_per_game and len(turns) > args.turns_per_game:  # spread evenly over the game
        step = len(turns) / args.turns_per_game
        turns = [turns[int(i * step)] for i in range(args.turns_per_game)]
    out = []
    for t in turns:
        picks = [ln for ln in mine if ln["obs"]["current"]["turn"] == t and ln.get("choice")
                 and ln["obs"]["select"].get("context") in SEARCH_CONTEXTS and ln["obs"]["select"]["maxCount"] == 1
                 and ln["obs"]["select"]["minCount"] <= 1 and len(ln["obs"]["select"]["option"]) >= 2]
        picks = picks[: args.decisions_per_turn]
        if not picks:
            continue
        rec = {"file": f"{f.parent.name}/{f.name}", "turn": t, "player": a, "agent": folder or "generic",
               "decisions": [], "errors": 0}
        for j, ln in enumerate(picks):
            try:
                d = probe_decision(ln, decks, a, folder, args, rng, chain=j == 0)
            except Exception as e:  # noqa: BLE001 - one bad position never stops the run
                rec["errors"] += 1
                rec.setdefault("error_kinds", []).append(f"{type(e).__name__}: {str(e)[:80]}")
                try:
                    _W["api"].search_end()
                except Exception:  # noqa: BLE001, S110
                    pass
                continue
            if "chain" in d:
                rec.update(d.pop("chain"))
            rec["decisions"].append(d)
        rs = [d["regret"] for d in rec["decisions"]]
        rec["regret"] = max(rs) if rs else None
        rec["regret_sum"] = sum(rs) if rs else None
        out.append(rec)
    return out


def init_worker(args):
    run_matches.load_engine()
    from cg import api

    _W.update(api=api, args=args, judge=tm.Judge(args.judge))
    if args.move_models:  # step 3a's move models play both sides of every rollout
        sys.path.insert(0, str(ROOT / "tools"))
        from move_policy import MovePolicy

        _W["move_policy"] = MovePolicy(args.move_models)
    if _W["judge"].model is None:
        print(f"judge value model not loaded: {_W['judge'].error}", flush=True)


def safe_probe(path: str) -> tuple[str, list[dict], str | None]:
    try:
        return path, probe_game(path), None
    except Exception:  # noqa: BLE001
        return path, [], traceback.format_exc(limit=3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--judge", required=True, help="folder with value_weights.npz + card_table.json")
    ap.add_argument("--turns-per-game", type=int, default=6, help="A's turns probed per game (0 = all)")
    ap.add_argument("--decisions-per-turn", type=int, default=6)
    ap.add_argument("--worlds", type=int, default=16, help="sampled worlds per decision (even)")
    ap.add_argument("--k", type=int, default=10, help="options compared per decision")
    ap.add_argument("--max-games", type=int, default=0)
    ap.add_argument("--move-models", default="",
                    help="step 3a's move models (dir with index.json): both sides of every rollout play their own "
                         "deck's model (tools/move_policy.py) instead of the agent's / generic policy")
    ap.add_argument("--policy", choices=["auto", "generic"], default="auto",
                    help="rollout policy for the probed side: the replay's agent folder (auto) or generic_choice")
    ap.add_argument("--core", default=str(ROOT / "agent"),
                    help="folder whose search_core plays rollouts when there is no agent folder (daily games)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=1, help="0 = all CPUs")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    files = sorted(str(f) for folder in args.folders for f in Path(folder).glob("*.jsonl.gz"))
    if args.max_games and len(files) > args.max_games:  # spread over every folder (each field deck)
        step = len(files) / args.max_games
        files = [files[int(i * step)] for i in range(args.max_games)]
    out = Path(args.out or ROOT / "logs" / "turn_regret" / f"{Path(args.folders[0]).name}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    workers = min(args.workers or run_matches.available_cpus(), max(len(files), 1))
    t0 = time.time()
    n_turns = n_err = 0
    with open(out, "w") as fh:
        if workers == 1:
            init_worker(args)
            results = (safe_probe(p) for p in files)
            pool = None
        else:
            pool = ProcessPoolExecutor(max_workers=workers, initializer=init_worker, initargs=(args,))
            results = (fut.result() for fut in as_completed([pool.submit(safe_probe, p) for p in files]))
        try:
            for i, (path, recs, err) in enumerate(results, start=1):
                if err:
                    n_err += 1
                    if n_err <= 5:
                        print(f"game failed {path}: {err}", flush=True)
                for r in recs:
                    fh.write(json.dumps(r) + "\n")
                    n_turns += 1
                if i % max(1, len(files) // 20) == 0 or i == len(files):
                    print(f"[{i}/{len(files)}] {n_turns} turns probed, {n_err} games failed, {time.time() - t0:.0f}s",
                          flush=True)
        finally:
            if pool is not None:
                pool.shutdown()
    print(f"turn regret: {n_turns} turns from {len(files)} games -> {out}")
    if n_turns == 0 and files:
        with gzip.open(files[0], "rt") as fh:
            has = any("search_begin_input" in line for line in fh)
        if not has:
            print("no search_begin_input in the replays: play them with run_matches.py --search-inputs")


if __name__ == "__main__":
    main()
