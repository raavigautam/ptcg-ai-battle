"""Re-run an agent on the positions of recorded games: did it act as its own model says?

Kaggle's leaderboard replays carry no move reasons, search records or predictions (Kaggle runs the
agent itself, with no log). This feeds every one of our decisions, in order and match by match, to a
fresh copy of the agent (loaded the way Kaggle loads it, so its deck belief and per-game memory build
up as they did on Kaggle), with the full search budget, and records per decision:

- the move played on Kaggle, the policy's top pick, and the move the agent picks now (its search is
  sampled, so a re-run can differ; agreement with the played move is the check that we replay it);
- the whole-turn search's record (candidates, mean win chance per candidate, worlds, errors, whether
  it changed the policy's move);
- at the first main-step decision of each of our turns, the chain's forward prediction for the turn
  (damage, knockout chance, prizes, their reply's prizes, win chance), joined with what happened
  (tools/turn_metrics.py's labels: prizes taken, reply prizes, damage, knockouts, who won the game).

Needs the engine (data/local/cg) and replays with each observation's search input:
`tools/kaggle_episodes.py <sub> --keep-input`. Runs on Railway.

    python tools/model_replay.py replays/<stamp>_kaggle-ladder-<sub> [--agent agent] [--lost-only]
        [--workers 0] [--out logs/model_replay/<name>.jsonl]

It prints the summary and writes the interactive viewer (tools/model_replay_view.py) to
reports/artifacts/model_replay/<name>.html; `python railway/upload_results.py checkpoint "$RUN_ID"`
then prints its private link. Summary again: `python tools/model_replay.py --report <file>.jsonl`.
Every count is a diagnostic (lessons learned, 2026-12-16): a pattern in losses is a lead.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import turn_metrics as tm

X_MAIN = 0
FILE_RE = re.compile(r"ep(?P<ep>\d+)_g(?P<g>\d+)_aseat(?P<seat>\d)")


def episodes(folders: list[str]) -> dict[str, list[Path]]:
    """Replay files grouped by episode, games in order."""
    out: dict[str, list[tuple[int, Path]]] = collections.defaultdict(list)
    for d in folders:
        for p in sorted(Path(d).rglob("*.jsonl.gz")):
            m = FILE_RE.search(p.name)
            key, g = (m["ep"], int(m["g"])) if m else (p.stem, 0)
            out[key].append((g, p))
    return {k: [p for _, p in sorted(v)] for k, v in out.items()}


def turn_labels(lines: list[dict], table: dict) -> dict[int, dict]:
    """tm.game_turns' per-turn outcome labels, by turn (no judge)."""
    class NoJudge:
        error = "off"

        def value(self, *a, **k):
            return None

    try:
        g = tm.game_turns(lines, NoJudge(), table)
    except Exception:  # noqa: BLE001 - labels are optional
        return {}
    return {r["turn"]: r for r in g.get("records", [])}


def replay_episode(files: list[Path], agent_dir: str, lost_only: bool) -> list[dict]:
    """Feed one match's decisions of our seat to a fresh agent; one record per decision."""
    from run_matches import load_engine, load_like_kaggle

    load_engine()
    main_py = str(Path(agent_dir) / "main.py")
    ns = load_like_kaggle(main_py)
    agent = ns["__agent__"]
    captured: list[dict] = []
    for name in ("v11_core", "search_core"):  # v11.2 logs through v11_core; v11 / v11.1 through search_core
        sc = ns.get(name)
        if sc is not None:
            sc.log_search = lambda rec: captured.append(rec)
    config = {"__raw_path__": main_py}
    games = [tm.read_replay(p) for p in files]
    table = tm.load_table(str(Path(agent_dir) / "card_table.json"))
    results = [next((ln for ln in g if ln.get("event") == "result"), {}) for g in games]
    seat = results[0].get("a_seat") if results else None
    if seat is None:
        return []
    match_won = sum(r.get("winner") == seat for r in results) > sum(
        r.get("winner") not in (seat, 2, None) for r in results)
    if lost_only and match_won:
        return []
    agent({"select": None}, config)  # the deck request starts the match
    out = []
    for gi, (path, lines) in enumerate(zip(files, games)):
        won = results[gi].get("winner") == seat
        labels = turn_labels(lines, table)
        seen_turns: set = set()
        for ln in lines:
            if ln.get("event") != "decision" or ln.get("player") != seat or ln.get("choice") is None:
                continue
            obs = ln["obs"]
            sel = obs.get("select") or {}
            cur = obs.get("current") or {}
            if not sel:
                continue
            captured.clear()
            rank = None
            try:
                rank = ns["policy_rank"](obs) if "policy_rank" in ns else None
            except Exception:  # noqa: BLE001
                rank = None
            t0 = time.perf_counter()
            try:
                now = agent(dict(obs), config)
            except Exception as e:  # noqa: BLE001 - count, keep going
                now = f"error {type(e).__name__}: {e}"[:120]
            secs = time.perf_counter() - t0
            played = list(ln["choice"])
            multi = sel.get("maxCount", 1) > 1
            rec = {"episode": FILE_RE.search(path.name)["ep"] if FILE_RE.search(path.name) else path.stem,
                   "game": gi, "won": won, "match_won": match_won, "turn": cur.get("turn"),
                   "context": sel.get("context"), "options": len(sel.get("option") or []), "multi": multi,
                   "has_input": bool(obs.get("search_begin_input")),
                   "opt_types": [o.get("type") for o in sel.get("option") or []],
                   "played": played, "now": now, "policy_top": rank[:max(1, len(played))] if rank else None,
                   "secs": round(secs, 3), "reason": ns.get("LAST_REASON"),
                   "prediction": ns.get("LAST_PREDICTION"), "search": ns.get("LAST_SEARCH")}
            ts = [c for c in captured if c.get("kind") == "turn_search"]
            if ts:
                rec["turn_search"] = {k: v for k, v in ts[-1].items() if k not in ("ctx", "kind")}
            if multi:
                rec["same_now"] = isinstance(now, list) and set(now) == set(played)
                rec["same_policy"] = rank is not None and set(rank[: len(played)]) == set(played)
            else:
                rec["same_now"] = isinstance(now, list) and now[:1] == played[:1]
                rec["same_policy"] = rank is not None and rank[:1] == played[:1]
            if sel.get("context") == X_MAIN and played:
                o = (sel.get("option") or [{}])[played[0]]
                rec["played_type"] = o.get("type")
                if isinstance(now, list) and now:
                    rec["now_type"] = (sel.get("option") or [{}])[now[0]].get("type")
            t = cur.get("turn")
            if sel.get("context") == X_MAIN and t not in seen_turns:
                seen_turns.add(t)
                rec["turn_first_main"] = True
                rec["actual"] = labels.get(t)
            out.append(rec)
    return out


# ---------------------------------------------------------------- report

def pct(a, n):
    return f"{100 * a / n:5.1f}%" if n else "   - "


def brier(pairs):
    return sum((p - y) ** 2 for p, y in pairs) / len(pairs) if pairs else None


def worlds_report(recs: list[dict]) -> dict:
    """Did the whole-turn search finish worlds? (v11.1's bar: 2+ paired worlds for the default and one
    alternative on 80% of searched main-step decisions.)"""
    out: dict = {}
    print("\nWhole-turn search: worlds finished")
    for kind in ("main", "single", "multi"):
        ts = [r["turn_search"] for r in recs if r.get("turn_search")
              and ("multi" if r["multi"] else ("main" if r["context"] == X_MAIN else "single")) == kind]
        if not ts:
            continue
        skipped = collections.Counter(t.get("skipped") for t in ts if t.get("skipped"))
        ran = [t for t in ts if t.get("skipped") in (None, "no world completed")]
        paired = sum(1 for t in ran if max((t.get("pairs") or {}).values(), default=0) >= 2
                     or (not t.get("pairs") and t.get("worlds", 0) >= 2))
        worlds = collections.Counter(min(int(t.get("worlds") or 0), 5) for t in ran)

        def m(k, ran=ran):
            v = [float(t[k]) for t in ran if isinstance(t.get(k), (int, float))]
            return sum(v) / len(v) if v else 0.0
        nc = sum(len(t.get("cands") or []) for t in ran) / len(ran) if ran else 0.0
        out[kind] = {"calls": len(ts), "ran": len(ran), "paired2": paired / len(ran) if ran else 0.0}
        print(f"  {kind:6s} calls {len(ts):5d}  ran {len(ran):5d}  2+ paired worlds {pct(paired, len(ran))}"
              f"  worlds 0/1/2/3/4/5+ {[worlds.get(i, 0) for i in range(6)]}"
              f"  partial {sum(int(t.get('partial') or 0) for t in ran)}"
              f"  changed {pct(sum(bool(t.get('changed')) for t in ran), len(ran))}")
        print(f"         ms {m('ms'):.0f}  policy_ms {m('policy_ms'):.0f}  step_ms {m('step_ms'):.0f}"
              f"  leaf_ms {m('leaf_ms'):.0f}  steps {m('steps'):.0f}  cands {nc:.1f}"
              f"  skipped {dict(skipped.most_common(5))}")
    return out


def report(path: str) -> None:
    with open(path) as fh:
        recs = [json.loads(x) for x in fh if x.strip()]
    print(f"{len(recs)} decisions, {len({r['episode'] for r in recs})} episodes")
    by = collections.defaultdict(collections.Counter)
    for r in recs:
        k = "multi" if r["multi"] else ("main" if r["context"] == X_MAIN else "single")
        for key in (k, f"{k} {'won' if r['won'] else 'lost'}"):
            c = by[key]
            c["n"] += 1
            c["now"] += bool(r.get("same_now"))
            c["policy"] += bool(r.get("same_policy"))
            c["input"] += bool(r.get("has_input"))
            ts = r.get("turn_search") or {}
            c["searched"] += bool(ts)
            c["changed"] += bool(ts.get("changed"))
            c["ts_err"] += bool(ts.get("errors"))
    print("\nAgreement with the move played on Kaggle (re-run now / policy top pick), search activity")
    for key in sorted(by):
        c = by[key]
        print(f"  {key:12s} n={c['n']:5d}  =re-run {pct(c['now'], c['n'])}  =policy {pct(c['policy'], c['n'])}"
              f"  input {pct(c['input'], c['n'])}  searched {pct(c['searched'], c['n'])}"
              f"  changed policy {pct(c['changed'], c['searched'])}  errors {c['ts_err']}")

    worlds_report(recs)

    # Chain prediction at the start of each of our turns vs what happened
    turns = [r for r in recs if r.get("turn_first_main") and r.get("prediction") and r.get("actual")]
    print(f"\nChain forward predictions at the first main-step decision of a turn: {len(turns)} turns")
    for split in ("all", "won", "lost"):
        sub = [r for r in turns if split == "all" or (split == "won") == r["won"]]
        if not sub:
            continue
        ko = [(r["prediction"].get("ko", 0.0), int(r["actual"].get("kos", 0) > 0)) for r in sub
              if "ko" in r["prediction"]]
        pz = [(r["prediction"].get("prizes", 0.0), r["actual"].get("prizes_taken", 0)) for r in sub
              if "prizes" in r["prediction"]]
        rp = [(r["prediction"].get("reply_prizes", 0.0), r["actual"].get("reply_prizes")) for r in sub
              if "reply_prizes" in r["prediction"] and r["actual"].get("reply_prizes") is not None]
        wn = [(r["prediction"].get("win", 0.5), int(r["won"])) for r in sub if "win" in r["prediction"]]
        dm = [(r["prediction"].get("damage", 0.0), r["actual"].get("damage", 0)) for r in sub
              if "damage" in r["prediction"]]

        def mean(xs):
            return sum(xs) / len(xs) if xs else float("nan")
        print(f"  {split:4s} n={len(sub):4d}"
              f"  KO pred {mean([p for p, _ in ko]):.2f} actual {mean([y for _, y in ko]):.2f} Brier {brier(ko) or 0:.3f}"
              f" | prizes pred {mean([p for p, _ in pz]):.2f} actual {mean([y for _, y in pz]):.2f}"
              f" | reply prizes pred {mean([p for p, _ in rp]):.2f} actual {mean([y for _, y in rp]):.2f}"
              f" | damage pred {mean([p for p, _ in dm]):.0f} actual {mean([y for _, y in dm]):.0f}"
              f" | win pred {mean([p for p, _ in wn]):.2f} actual {mean([y for _, y in wn]):.2f}"
              f" Brier {brier(wn) or 0:.3f}")

    # Turns where the chain said a KO was likely and none came, in lost games
    miss = [r for r in turns if not r["won"] and r["prediction"].get("ko", 0) >= 0.6
            and r["actual"].get("kos", 0) == 0]
    print(f"\nLost games: turns with predicted KO >= 0.6 and no KO: {len(miss)} of "
          f"{sum(1 for r in turns if not r['won'])}")
    for r in miss[:25]:
        a = r["actual"]
        print(f"  ep{r['episode']} g{r['game']} t{r['turn']}: KO {r['prediction'].get('ko'):.2f} "
              f"win {r['prediction'].get('win', 0):.2f}; attacked {a.get('attacked')} damage {a.get('damage')} "
              f"reply prizes {a.get('reply_prizes')}")

    # Main-step disagreements: what the agent played on Kaggle vs what it would play now
    swaps = collections.Counter((r.get("played_type"), r.get("now_type")) for r in recs
                                if r["context"] == X_MAIN and not r.get("same_now") and not r["won"])
    print("\nLost games, main step, played type -> re-run type (top 12):", swaps.most_common(12))
    ends = collections.Counter(r["reason"].split(" ")[0] if isinstance(r.get("reason"), str) else None
                               for r in recs)
    print("reasons (first word):", ends.most_common(8))
    secs = sorted(r["secs"] for r in recs)
    if secs:
        print(f"seconds per decision: mean {sum(secs) / len(secs):.2f}, p95 {secs[int(.95 * len(secs))]:.2f}, "
              f"max {secs[-1]:.2f}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("replays", nargs="*")
    ap.add_argument("--agent", default="agent")
    ap.add_argument("--lost-only", action="store_true", help="only matches we lost")
    ap.add_argument("--workers", type=int, default=0, help="0 = all CPUs")
    ap.add_argument("--limit", type=int, default=0, help="first N episodes only")
    ap.add_argument("--out", default="")
    ap.add_argument("--report", default="", help="summarise an existing output file and exit")
    args = ap.parse_args()
    if args.report:
        report(args.report)
        return 0
    eps = episodes(args.replays)
    keys = sorted(eps)[: args.limit] if args.limit else sorted(eps)
    out = Path(args.out or ROOT / "logs" / "model_replay" / f"{Path(args.replays[0]).name}.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    from run_matches import available_cpus

    workers = args.workers or available_cpus()
    print(f"{len(keys)} episodes, {workers} workers -> {out}", flush=True)
    done = 0
    with open(out, "w") as fh, ProcessPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(replay_episode, eps[k], args.agent, args.lost_only): k for k in keys}
        for f in as_completed(futs):
            done += 1
            try:
                recs = f.result()
            except Exception as e:  # noqa: BLE001
                print(f"episode {futs[f]} failed: {type(e).__name__}: {e}", flush=True)
                continue
            fh.writelines(json.dumps(r, default=str) + "\n" for r in recs)
            fh.flush()
            print(f"[{done}/{len(keys)}] episode {futs[f]}: {len(recs)} decisions", flush=True)
    report(str(out))
    import model_replay_view

    page = ROOT / "reports" / "artifacts" / "model_replay" / f"{out.stem}.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(model_replay_view.build(str(out)))
    print(f"Viewer: {page} (a checkpoint prints its private link)")
    return 0


if __name__ == "__main__":
    os.environ.setdefault("PYTHONHASHSEED", "0")
    sys.exit(main())
