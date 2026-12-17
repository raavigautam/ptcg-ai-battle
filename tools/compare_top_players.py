"""Where does our model disagree with top players, and where did the search change its picks?

Owner's question (2026-12-16, after sub-v9 went 2-6): the engine has no strong pilots for other
decks, so compare our model with the real thing, turn by turn.

Part A, top players: Kaggle's newest daily dataset(s), the top `--top-frac` of episodes, seats
that pilot our deck (holding every `--anchors` card), only episodes in the policy trainer's
held-out split (`--val-frac`, the same hash as tools/train_deck_policy.py), so the model never
saw them; `--split train` uses the episodes it trained on instead (does it even fit those?
The trainer kept half their decisions, `--keep-frac 0.5`). At each of their decisions: the model's pick vs theirs, by decision context, and at
the main step by action type (attack, retreat, end turn, supporter, ...): a confusion table
"they did X, we would do Y", split by whether they won the game, plus worked examples.

Part B, our own games (`--ours replays/<run>`, e.g. sub-v9's leaderboard games from
tools/kaggle_episodes.py): every decision where the played move differs from the policy's top
pick is a search override (or a fallback); counts them by "policy wanted X, played Y".

Needs data/ (card names) and the agent folder's weights + card table
(`cp agent/card_table.json agents/v9/`). The report has card names: it goes to
reports/artifacts/ (private link), never into git.

Usage: python tools/compare_top_players.py --agent agents/v9 --days 1 [--ours replays/<run>]
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from run_matches import load_like_kaggle

OUT = ROOT / "reports" / "artifacts"
MAIN = 0


def label(obs: dict, i: int, me: int) -> str:
    import narrate
    o = obs["select"]["option"][i]
    try:
        return narrate.describe_option(o, obs["current"], me)
    except Exception:  # noqa: BLE001 - a label is only for reading
        return narrate.OPTION.get(o.get("type"), str(o.get("type")))


def kind(obs: dict, i: int, me: int) -> str:
    """Action type at the main step, with the card for PLAY (a Supporter or Item matters)."""
    s = label(obs, i, me)
    return s if s.startswith("PLAY") else s.split(" ")[0]


_NS: dict = {}


def init_worker(agent: str) -> None:
    """Load the agent once per worker process (its policy, features and fallback)."""
    _NS.update(load_like_kaggle(str(Path(agent) / "main.py")))


def summarize(obs: dict, chosen: list, me: int, won: bool, where: str, ns: dict) -> dict | None:
    """One decision as a small record: context, hit, main-step kinds and (if they differ) an example."""
    pf, model = ns["policy_features"], ns["policy"]()
    sel = obs.get("select") or {}
    try:
        single, multi = pf.learnable(obs), pf.multi_pick(obs)
        if not (single or multi) or not chosen:
            return None
        order = model.ranking(obs)
    except Exception:  # noqa: BLE001 - a decision the model can't read is skipped
        return None
    out = {"ctx": sel.get("context"), "won": won,
           "hit": chosen[:1] == order[:1] if single else set(chosen) == set(order[: len(chosen)])}
    if out["ctx"] == MAIN and single:
        out["played"], out["ours"] = kind(obs, chosen[0], me), kind(obs, order[0], me)
        if out["played"] != out["ours"]:
            cur = obs["current"]
            pl, op = cur["players"][me], cur["players"][1 - me]
            out["ex"] = (f"turn {cur.get('turn')} {'won' if won else 'lost'} {where}: "
                         f"active {mon(pl)} vs {mon(op)}; prizes left {len(pl['prize'])}-{len(op['prize'])}; "
                         f"options: {', '.join(label(obs, i, me) for i in range(len(sel['option'])))}")
    return out


def episode_task(spec: dict) -> list[dict]:
    """Summaries of every decision of each seat in one episode that pilots our deck."""
    from extract_value_features import zip_member
    from kaggle_env_match import games_from_env
    from kaggle_episodes import AgentState
    from train_deck_policy import pilots
    try:
        replay = json.loads(zip_member(spec["zip"], spec["file"]))
        if any(s != "DONE" for s in replay.get("statuses") or []):
            return []
        steps = [[AgentState(a) for a in s] for s in replay.get("steps") or []]
        if len(steps) < 2:
            return []
        decks = [list(steps[1][j].action or []) for j in range(2)]
        seats = [j for j in range(2) if pilots(decks[j], spec["deck"], spec["anchors"], 0)]
        out = []
        for game in games_from_env(SimpleNamespace(steps=steps)):
            winner = game.get("winner")
            for ln in game["lines"]:
                if ln.get("event") == "decision" and ln.get("player") in seats and isinstance(ln.get("choice"), list):
                    r = summarize(ln["obs"], ln["choice"], ln["player"], winner == ln["player"],
                                  f"ep{spec['ep']}", _NS)
                    if r:
                        out.append(r)
        return out
    except Exception as e:  # noqa: BLE001 - one bad file is skipped
        return [{"error": f"{type(e).__name__}: {str(e)[:100]}"}]


def top_decisions(args, deck: list[int]) -> list[dict]:
    import numpy as np
    from extract_value_features import INDEX, csv_file, day_zip
    from train_deck_policy import val_mask
    index = sorted(csv_file(INDEX, "manifest.csv"), key=lambda r: r["date"], reverse=True)
    index = [d for d in index if not d["daily_dataset_slug"].endswith("-index")][: args.days]
    anchors = [int(x) for x in args.anchors.split(",") if x.strip()]
    rows, errors = [], collections.Counter()
    for day in index:
        ref = f"kaggle/{day['daily_dataset_slug']}"
        manifest = sorted(csv_file(ref, "manifest.csv"), key=lambda r: float(r.get("avg_score") or 0), reverse=True)
        top = manifest[: max(1, int(len(manifest) * args.top_frac))]
        eps = np.array([int(r["episode_id"]) for r in top])
        vm = val_mask(eps, args.val_frac)
        held = eps if args.split == "all" else eps[vm] if args.split == "val" else eps[~vm]
        if args.max_episodes:
            held = held[: args.max_episodes]
        try:  # the index lists a day before Kaggle serves it (lessons learned, 2026-12-17): skip it
            z = day_zip(ref)
        except RuntimeError as e:
            print(f"  {day['date']}: skipped ({str(e)[:120]})", flush=True)
            continue
        specs = [{"zip": str(z), "file": f"{e}.json", "ep": int(e), "deck": deck, "anchors": anchors} for e in held]
        with ProcessPoolExecutor(args.workers or os.cpu_count(), initializer=init_worker,
                                 initargs=(args.agent,)) as ex:
            for res in ex.map(episode_task, specs, chunksize=2):
                for r in res:
                    if "error" in r:
                        errors[r["error"].split(":")[0]] += 1
                    else:
                        rows.append(r)
        print(f"  {day['daily_dataset_slug']}: {len(top)} top episodes, {len(held)} in split {args.split}, "
              f"{len(rows)} decisions so far, errors {dict(errors)}", flush=True)
    return rows


def our_decisions(dirs: list[str], ns: dict) -> list[dict]:
    rows = []
    for p in (p for d in dirs for p in sorted(Path(d).rglob("*.jsonl.gz"))):
        with gzip.open(p, "rt") as fh:
            lines = [json.loads(x) for x in fh if x.strip()]
        a = lines[-1].get("a_seat")
        won = lines[-1].get("winner") == a
        for ln in lines:
            if ln.get("event") == "decision" and ln.get("player") == a and isinstance(ln.get("choice"), list):
                r = summarize(ln["obs"], ln["choice"], a, won, p.name, ns)
                if r:
                    rows.append(r)
    return rows


def compare(rows: list[dict], who: str, n_examples: int) -> list[str]:
    """Policy's pick vs the move played, per context and per main-step action type."""
    ctx_n, ctx_hit = collections.Counter(), collections.Counter()
    conf = {True: collections.Counter(), False: collections.Counter()}
    played_kind = {True: collections.Counter(), False: collections.Counter()}
    examples = collections.defaultdict(list)
    for r in rows:
        ctx_n[r["ctx"]] += 1
        ctx_hit[r["ctx"]] += r["hit"]
        if "played" in r:
            played_kind[r["won"]][r["played"]] += 1
            key = (r["played"], r["ours"])
            if key[0] != key[1]:
                conf[r["won"]][key] += 1
                if len(examples[key]) < n_examples:
                    examples[key].append(r["ex"])
    import narrate
    out = [f"## {who}: model's pick vs the move played", "",
           "| context | decisions | same as played |", "|---|---|---|"]
    for ctx, n in ctx_n.most_common():
        out.append(f"| {narrate.CONTEXT.get(ctx, ctx)} | {n} | {100 * ctx_hit[ctx] / n:.1f}% |")
    for won in (True, False):
        tot = sum(played_kind[won].values())
        out += ["", f"### Main step, games the {'player won' if won else 'player lost'}: {tot} decisions",
                "", "What was played (share):",
                ", ".join(f"{k} {100 * v / max(tot, 1):.0f}%" for k, v in played_kind[won].most_common(12)),
                "", "| played | model would | count | share of main decisions |", "|---|---|---|---|"]
        for (a, b), v in conf[won].most_common(20):
            out.append(f"| {a} | {b} | {v} | {100 * v / max(tot, 1):.1f}% |")
    out += ["", "### Examples (first few of the most common differences)"]
    common = collections.Counter({k: conf[True][k] + conf[False][k] for k in set(conf[True]) | set(conf[False])})
    for key, _ in common.most_common(8):
        out += ["", f"**played {key[0]}, model {key[1]}**"] + [f"- {e}" for e in examples[key]]
    return out


def mon(pl: dict) -> str:
    import narrate
    if not pl.get("active"):
        return "none"
    try:
        return narrate.mon(pl["active"][0])
    except Exception:  # noqa: BLE001
        return "?"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--agent", default="agents/v9")
    ap.add_argument("--days", type=int, default=1, help="newest N daily datasets (0: skip part A)")
    ap.add_argument("--top-frac", type=float, default=0.5)
    ap.add_argument("--val-frac", type=float, default=0.15, help="the trainer's held-out share")
    ap.add_argument("--split", choices=["val", "train", "all"], default="val",
                    help="val: episodes the trainer held out; train: episodes it trained on")
    ap.add_argument("--max-episodes", type=int, default=0, help="per day, 0 = all")
    ap.add_argument("--anchors", default="96,756")
    ap.add_argument("--ours", nargs="*", default=[], help="our replay folders (part B)")
    ap.add_argument("--examples", type=int, default=4)
    ap.add_argument("--workers", type=int, default=0)
    args = ap.parse_args()
    ns = load_like_kaggle(str(Path(args.agent) / "main.py"))
    if ns["policy"]() is None:
        print(f"no policy in {args.agent} (weights or card table missing)")
        return 1
    deck = [int(x) for x in ns["read_deck"]({"__raw_path__": str(Path(args.agent) / "main.py")})]
    report = [f"# Model vs top players ({args.agent})", ""]
    if args.days:
        rows = top_decisions(args, deck)
        report += compare(rows, f"Top players with our deck (split: {args.split})", args.examples) + [""]
    if args.ours:
        rows = our_decisions(args.ours, ns)
        report += compare(rows, "Our games (differences = search overrides or fallback)", args.examples)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"compare_top_players_{args.split}.md"
    path.write_text("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"\nwrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
