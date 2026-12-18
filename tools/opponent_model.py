"""v11 step 3a: read the opponent, scored offline on held-out daily-data games (docs/strategy/v11.md 4.3, 5, 6).

Runs on Railway (Kaggle token; agent/card_table.json from tools/build_card_table.py):

  python tools/build_card_table.py && python tools/opponent_model.py --days 4

Days: the newest --days daily playground datasets Kaggle serves (after --skip-days, so test pilots
can be trained on other days with the same command); the newest of them is the test day, the rest
are training days. Nothing from the test day is used to build or train anything.

1. Scan every episode (decks, teams, results). From the training days: the catalogue of known
   lists (exact 60-card lists with >= --min-list-seats seats, the --max-lists most played) and the
   field archetypes (main attacker, tools/meta_report.py's grouping; the --field-k most played).
2. Learn rates on a sample of training episodes (--stats-episodes): q_c(n), the chance one copy of
   card c is shown by its owner's n-th turn (seen from the other seat's observations), and p_c, the
   chance a card held at the start of its owner's turn is played that turn (from each seat's own
   hand, which daily-data replays hold). Both smoothed toward the card's kind.
3. On --eval-episodes test-day episodes, from every seat's point of view (agent/deck_belief.py):
   - deck belief: the right list at turn 2, turn 4, end of game 1 and end of the match (exact list,
     archetype, cards right out of 60, log-loss), against the agent's current guess (most cards in
     common, search_core.opponent_deck) and the prior alone;
   - hidden cards: at the start of each opponent turn, the probability given to the cards they then
     play from hand and the log-loss on their whole hand, uniform from the list vs behaviour-weighted,
     with the belief's lists and with the true list (oracle, isolates the hand read from the deck read).
4. Move models: one listwise policy per field archetype (tools/train_deck_policy.py's network and
   features), trained on --train-seats seat-matches of the training days, scored on --test-seats of
   the test day: top-1 / top-3 on their actual decisions, overall and at the main step, split by
   whether the team was seen in training. --held-out archetypes (default: the two least played of the
   field) get no model; a generic model trained on the other decks pooled is scored on every deck.

Writes reports/artifacts/opponent_model.md / .json, reports/artifacts/deck_belief.json (catalogue
and rates: card ids and numbers only) and reports/artifacts/move_models/<archetype>.npz (private
links after upload); the decision records go to logs/opponent_data/. Card ids only, never names.
"""

import argparse
import bisect
import collections
import gc
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))

import deck_belief as db
import value_features as vf

OUT = ROOT / "reports" / "artifacts"
DATA_DIR = ROOT / "logs" / "opponent_data"
CHECKPOINTS = ("prior", "turn 2", "turn 4", "end game 1", "end match")
NEAR = 54  # top list within 6 cards of the real one
OUR_TEAMS = ("Bridgerunners", "Gautam Reddy")


# ---------- game timelines (public information only, except where a label needs a hand) ----------

def turn_owner(cur: dict) -> int:
    first = cur.get("firstPlayer", 0)
    return first if (cur.get("turn") or 0) % 2 == 1 else 1 - first


def own_turns(turn: int, first: int, p: int) -> int:
    """Turns player p has begun by global turn `turn` (turn 1 is the first player's)."""
    turn = max(0, turn or 0)
    return (turn + 1) // 2 if p == first else turn // 2


def shown_ids(cur: dict, p: int) -> list[int]:
    """Cards of player p anyone can see: in play (with energy, tools, earlier stages), discard,
    face-up prizes, their Stadium (search_core.visible_ids from the other seat: never p's hand)."""
    pl = cur["players"][p]
    ids = [c.get("id") for c in pl.get("discard") or [] if c]
    ids += [c.get("id") for c in pl.get("prize") or [] if c]
    for mon in [*(pl.get("active") or []), *(pl.get("bench") or [])]:
        if mon:
            ids.append(mon.get("id"))
            for k in ("energyCards", "tools", "preEvolution"):
                ids += [c.get("id") for c in mon.get(k) or [] if c]
    ids += [c.get("id") for c in cur.get("stadium") or [] if c and c.get("playerIndex") == p]
    return [i for i in ids if i is not None]


def hidden_count(pl: dict) -> int:
    return (pl.get("handCount") or 0) + (pl.get("deckCount") or 0) + sum(1 for c in pl.get("prize") or [] if c is None)


def views(lines: list[dict], viewer: int) -> list[dict]:
    """What `viewer` knows of the other player at each of its decisions, in order: turn, the shown
    cards (running maximum over the game), their hand count and hidden cards. The game's final
    state is appended (turn + 1000) when it has the players."""
    o = 1 - viewer
    out, run = [], {}
    for ln in lines:
        obs = ln.get("obs") or {}
        cur = obs.get("current") or {}
        is_final = ln.get("event") == "final"
        if not cur.get("players") or len(cur["players"]) < 2:
            continue
        if not is_final and (ln.get("event") != "decision" or ln.get("player") != viewer or cur.get("yourIndex") != viewer):
            continue
        try:
            for c, n in db.counts(shown_ids(cur, o)).items():
                run[c] = max(run.get(c, 0), n)
            pl = cur["players"][o]
            out.append({"turn": (cur.get("turn") or 0) + (1000 if is_final else 0), "shown": dict(run),
                        "hand": pl.get("handCount") or 0, "hidden": hidden_count(pl), "first": cur.get("firstPlayer", 0)})
        except (KeyError, TypeError, IndexError):
            continue
    return out


def turn_starts(lines: list[dict], p: int) -> dict:
    """p's own hand (card id -> copies) at its first decision of each of its turns (labels only)."""
    out = {}
    for ln in lines:
        if ln.get("event") != "decision" or ln.get("player") != p:
            continue
        cur = (ln.get("obs") or {}).get("current") or {}
        t = cur.get("turn") or 0
        if t < 1 or t in out or cur.get("yourIndex") != p or turn_owner(cur) != p or not cur.get("players"):
            continue
        out[t] = db.counts(c.get("id") for c in cur["players"][p].get("hand") or [] if c)
    return out


def around(vs: list[dict], t: int) -> tuple[dict | None, dict | None]:
    """The viewer's last view before turn t and first view after it."""
    turns = [v["turn"] for v in vs]
    i = bisect.bisect_left(turns, t)
    j = bisect.bisect_right(turns, t)
    return (vs[i - 1] if i else None), (vs[j] if j < len(vs) else None)


def increase(before: dict, after: dict) -> dict:
    return {c: n - before.get(c, 0) for c, n in after.items() if n > before.get(c, 0)}


def opponent_turns(lines: list[dict], viewer: int) -> list[dict]:
    """Each turn of the other player, from the viewer's side: the view before it, the cards newly
    shown during it, h/U (their hand at turn start over their hidden cards), and their true hand at
    its start (label), with the cards they played from it."""
    o = 1 - viewer
    vs = views(lines, viewer)
    hands = turn_starts(lines, o)
    out = []
    for t in sorted(hands):
        before, after = around(vs, t)
        if before is None or after is None:
            continue
        hand = hands[t]
        h = sum(hand.values())
        new = increase(before["shown"], after["shown"])
        played = {c: min(n, new.get(c, 0)) for c, n in hand.items() if new.get(c, 0)}
        out.append({"turn": t, "before": before, "new": new, "hand": hand, "h": h,
                    "frac": h / max(1, before["hidden"] + 1), "played": played,
                    "own": own_turns(before["turn"], before["first"], o)})
    return out


def kind_key(c) -> str:
    k = vf.field(c, vf.K_KIND, -1)
    if k == 0:
        return f"P{vf.field(c, vf.K_STAGE, 0)}"
    if k == 1:
        return f"T{vf.field(c, vf.K_TRAINER, 0)}"
    return "E" if k == 2 else "?"


# ---------- episodes ----------

def load_games(spec: dict):
    from extract_value_features import zip_member
    from kaggle_env_match import games_from_env
    from kaggle_episodes import AgentState
    replay = json.loads(zip_member(spec["zip"], spec["file"]))
    if any(s != "DONE" for s in replay.get("statuses") or []):
        return replay, None
    steps = [[AgentState(a) for a in s] for s in replay.get("steps") or []]
    if len(steps) < 2:
        return replay, None
    return replay, games_from_env(SimpleNamespace(steps=steps))


def team_names(replay: dict) -> list[str]:
    info = replay.get("info") or {}
    names = info.get("TeamNames") or [(a or {}).get("Name", "") for a in info.get("Agents") or []]
    return [str(n) for n in names]


def scan_task(spec: dict) -> dict:
    """Decks, teams and results of one episode (pass 1)."""
    from extract_value_features import zip_member
    try:
        replay = json.loads(zip_member(spec["zip"], spec["file"]))
    except Exception as e:  # noqa: BLE001 - one bad file is counted
        return {"error": type(e).__name__}
    if any(s != "DONE" for s in replay.get("statuses") or []):
        return {"skip": "not_done"}
    steps = replay.get("steps") or []
    if len(steps) < 2:
        return {"skip": "short"}
    names, rewards = team_names(replay), replay.get("rewards") or [None, None]
    seats = []
    for j in range(2):
        deck = list((steps[1][j] or {}).get("action") or [])
        if len(deck) == 60:
            r = rewards[j] if j < len(rewards) else None
            seats.append({"seat": j, "deck": sorted(deck), "team": names[j] if j < len(names) else "?",
                          "result": 1 if r == 1 else 0 if r == -1 else 0.5})
    return {"seats": seats, **{k: spec[k] for k in ("day", "zip", "file", "ep")}}


# ---------- rates (pass 2, training days) ----------

def stats_from_games(games: list[dict], decks: list[list[int]]) -> dict:
    """Counts for q_c(n) and p_c from one match: rev[c][n] = [shown, copies], play[c] = [played, held]."""
    rev: dict = collections.defaultdict(lambda: [[0, 0] for _ in range(db.Q_TURNS)])
    play: dict = collections.defaultdict(lambda: [0, 0])
    for game in games:
        lines = game["lines"]
        for p in (0, 1):
            deck = db.counts(decks[p])
            vs = views(lines, 1 - p)
            if not vs:
                continue
            first = vs[0]["first"]
            by_n: dict = {}
            for v in vs:  # the last view at each of p's own-turn counts
                by_n[min(own_turns(v["turn"] % 1000, first, p), db.Q_TURNS - 1)] = v["shown"]
            last, shown = max(by_n), {}
            for n in range(last + 1):
                shown = by_n.get(n, shown)
                for c, k in deck.items():
                    rev[c][n][0] += min(k, shown.get(c, 0))
                    rev[c][n][1] += k
            for turn in opponent_turns(lines, 1 - p):
                for c in turn["hand"]:
                    play[c][1] += 1
                    play[c][0] += c in turn["played"]
    return {"rev": dict(rev), "play": dict(play)}


def merge_stats(acc: dict, s: dict) -> None:
    for c, rows in s["rev"].items():
        a = acc["rev"].setdefault(c, [[0, 0] for _ in range(db.Q_TURNS)])
        for n, (x, k) in enumerate(rows):
            a[n][0] += x
            a[n][1] += k
    for c, (x, k) in s["play"].items():
        a = acc["play"].setdefault(c, [0, 0])
        a[0] += x
        a[1] += k


def fit_rates(acc: dict, smooth_q: float = 8.0, smooth_p: float = 5.0) -> db.Rates:
    """Per-card rates smoothed toward their kind's pooled rate; q made non-decreasing in n."""
    kq: dict = collections.defaultdict(lambda: [[0, 0] for _ in range(db.Q_TURNS)])
    kp: dict = collections.defaultdict(lambda: [0, 0])
    for c, rows in acc["rev"].items():
        for n, (x, k) in enumerate(rows):
            kq[kind_key(c)][n][0] += x
            kq[kind_key(c)][n][1] += k
    for c, (x, k) in acc["play"].items():
        kp[kind_key(c)][0] += x
        kp[kind_key(c)][1] += k
    tot = [[sum(kq[g][n][0] for g in kq), sum(kq[g][n][1] for g in kq)] for n in range(db.Q_TURNS)]
    default_q = monotone([x / k if k else db.DEFAULT_Q for x, k in tot])
    kind_q = {g: monotone([(x + smooth_q * default_q[n]) / (k + smooth_q) for n, (x, k) in enumerate(rows)])
              for g, rows in kq.items()}
    allp = [sum(v[0] for v in kp.values()), sum(v[1] for v in kp.values())]
    default_p = allp[0] / allp[1] if allp[1] else db.DEFAULT_P
    kind_p = {g: (x + smooth_p * default_p) / (k + smooth_p) for g, (x, k) in kp.items()}
    reveal = {c: monotone([round((x + smooth_q * kind_q[kind_key(c)][n]) / (k + smooth_q), 4)
                           for n, (x, k) in enumerate(rows)]) for c, rows in acc["rev"].items()}
    play = {c: round((x + smooth_p * kind_p[kind_key(c)]) / (k + smooth_p), 4) for c, (x, k) in acc["play"].items()}
    return db.Rates(reveal, play, default_q, round(default_p, 4))


def monotone(v: list[float]) -> list[float]:
    out, m = [], 0.0
    for x in v:
        m = max(m, x)
        out.append(min(m, 0.999))
    return out


# ---------- evaluation (pass 3, test day) ----------

_EVAL: dict = {}


def eval_init(catalogue: list[dict], rates: dict) -> None:
    _EVAL["cat"] = catalogue
    _EVAL["rates"] = db.Rates.from_json(rates)
    _EVAL["counts"] = [db.counts(d["ids"]) for d in catalogue]
    _EVAL["keys"] = {tuple(sorted(d["ids"])): i for i, d in enumerate(catalogue)}


def read_metrics(probs: list[float], true: dict, true_key: tuple, true_arch, shown: dict) -> dict:
    cat, cnts = _EVAL["cat"], _EVAL["counts"]
    top = max(range(len(probs)), key=lambda i: probs[i])
    idx = _EVAL["keys"].get(true_key)
    arch_p = sum(p for p, d in zip(probs, cat, strict=True) if d["attacker"] == true_arch)
    best_ov = max(range(len(cnts)), key=lambda i: (db.overlap(shown, cnts[i]), cat[i]["seats"]))
    prior_top = max(range(len(cat)), key=lambda i: cat[i]["seats"])

    def pick(i):
        ov = db.overlap(cnts[i], true)
        return {"exact": int(i == idx), "arch": int(cat[i]["attacker"] == true_arch), "overlap": ov, "near": int(ov >= NEAR)}

    out = {"belief": pick(top), "most_in_common": pick(best_ov), "prior": pick(prior_top), "in_catalogue": int(idx is not None),
           "logp_list": math.log(max(probs[idx], 1e-6)) if idx is not None else None,
           "logp_arch": math.log(max(arch_p, 1e-6)), "p_true_list": probs[idx] if idx is not None else None}
    return out


def score_hand(pred: dict, hand: dict, played: dict) -> dict:
    ids = set(pred) | set(hand)
    bce = sum(-(math.log(max(pred.get(c, 0.0), 1e-3)) if c in hand else math.log(max(1 - pred.get(c, 0.0), 1e-3)))
              for c in ids) / max(1, len(ids))
    pp = [pred.get(c, 0.0) for c in played]
    ph = [pred.get(c, 0.0) for c in hand]
    return {"bce": bce, "played_p": sum(pp) / len(pp) if pp else None,
            "played_log": sum(math.log(max(x, 1e-3)) for x in pp) / len(pp) if pp else None,
            "hand_p": sum(ph) / len(ph) if ph else None}


def eval_match(games: list[dict], decks: list[list[int]], viewer: int) -> dict:
    """Deck-belief checkpoints and hidden-hand scores for one seat's view of its opponent."""
    o = 1 - viewer
    true = db.counts(decks[o])
    key = tuple(sorted(decks[o]))
    from meta_report import main_attacker
    arch = main_attacker(decks[o])
    belief = db.DeckBelief(_EVAL["cat"], _EVAL["rates"])
    reads: dict = {"prior": read_metrics(belief.probs(), true, key, arch, {})}
    hands = []
    total_shown: dict = {}
    for g, game in enumerate(games):
        lines = game["lines"]
        vs = views(lines, viewer)
        if not vs:
            continue
        first = vs[0]["first"]
        for t in (2, 4):
            if g == 0:
                upto = [v for v in vs if v["turn"] <= t] or vs[:1]
                v = upto[-1]
                belief.current = (dict(v["shown"]), own_turns(v["turn"] % 1000, first, o))
                reads[f"turn {t}"] = read_metrics(belief.probs(), true, key, arch, merge_max(total_shown, v["shown"]))
        turns = opponent_turns(lines, viewer)
        for turn in turns:
            v = turn["before"]
            belief.current = (dict(v["shown"]), own_turns(v["turn"] % 1000, first, o))
            ranked = belief.ranked(db.TOP_LISTS)
            mix = [(_EVAL["counts"][i], p) for i, p in ranked]
            hist = [(x["frac"], set(x["new"])) for x in turns if x["turn"] < turn["turn"]]
            rec = {"own": turn["own"], "h": turn["h"]}
            rates = _EVAL["rates"]
            for name, lists in (("belief", mix), ("oracle", [(true, 1.0)])):
                rec[f"{name} uniform"] = score_hand(db.hand_probs(lists, v["shown"], turn["h"]), turn["hand"], turn["played"])
                rec[f"{name} behaviour"] = score_hand(db.hand_probs(lists, v["shown"], turn["h"], hist, rates),
                                                      turn["hand"], turn["played"])
            hands.append(rec)
        last = vs[-1]
        belief.current = (dict(last["shown"]), own_turns(last["turn"] % 1000, first, o))
        total_shown = merge_max(total_shown, last["shown"])
        belief.end_game()
        if g == 0:
            reads["end game 1"] = read_metrics(belief.probs(), true, key, arch, total_shown)
    reads["end match"] = read_metrics(belief.probs(), true, key, arch, total_shown)
    return {"reads": reads, "hands": hands, "arch": arch, "games": len(games)}


def merge_max(a: dict, b: dict) -> dict:
    out = dict(a)
    for c, n in b.items():
        out[c] = max(out.get(c, 0), n)
    return out


# ---------- move-model decisions ----------

def decision_rows(games: list[dict], seat: int, ep: int, team: str, arch, split: str, tags=(),
                  weight=1.0) -> list[dict]:
    """Compact policy records (tools/train_deck_policy.py) of one seat's decisions in a match: single
    picks, multi-card picks (target spread over the picked options) and, for multi-card picks with 2+
    allowed counts, a count record (how many cards they took; the pilot's count model learns it)."""
    import train_deck_policy as tdp
    pf = tdp.pf  # v11.2: the feature module tdp was loaded with (POLICY_FEATURES)
    rows = []
    for g, game in enumerate(games):
        for ln in game["lines"]:
            if ln.get("event") != "decision" or ln.get("player") != seat:
                continue
            obs, choice = ln.get("obs") or {}, ln.get("choice")
            if not isinstance(choice, list):
                continue
            n = len((obs.get("select") or {}).get("option") or [])
            if not all(isinstance(i, int) and 0 <= i < n for i in choice) or len(set(choice)) != len(choice):
                continue
            recs = []
            if pf.learnable(obs) and len(choice) == 1:
                recs.append(tdp.record(obs, int(choice[0]), None, None, tdp.SRC_KAGGLE, ep))
            elif pf.multi_pick(obs):
                if choice:
                    picks = sorted(int(i) for i in choice)
                    r = tdp.record(obs, picks[0], [1.0 / len(picks) if i in picks else 0.0 for i in range(n)], None,
                                   tdp.SRC_KAGGLE, ep)
                    r["picks"], r["base_picks"] = picks, []
                    recs.append(r)
                ks = pf.count_range(obs)
                if len(ks) >= 2 and len(choice) in ks:
                    r = tdp.record(obs, ks.index(len(choice)), None, None, tdp.SRC_KAGGLE, ep)
                    r["kind"], r["k"] = "count", len(choice)
                    recs.append(r)
            for r in recs:
                t0 = time.perf_counter()
                c = tdp.compact(r)
                if c is not None:
                    c.update({"team": team, "arch": arch, "split": split, "game": g, "tags": list(tags), "w": weight,
                              "fms": round((time.perf_counter() - t0) * 1000, 3)})
                    rows.append(c)
    return rows


def work_task(spec: dict) -> dict:
    """Pass 2/3 on one episode: rates counts, evaluation from both seats, and move-model records."""
    t0 = time.perf_counter()
    try:
        replay, games = load_games(spec)
        if not games:
            return {"status": "not_done"}
        steps = replay["steps"]
        decks = [list((steps[1][j] or {}).get("action") or []) for j in range(2)]
        if any(len(d) != 60 for d in decks):
            return {"status": "no_decks"}
        out: dict = {"status": "ok"}
        if spec.get("stats"):
            out["stats"] = stats_from_games(games, decks)
        if spec.get("eval"):
            out["eval"] = [eval_match(games, decks, v) for v in (0, 1)]
        by_tag: dict = collections.defaultdict(list)
        for seat, team, arch, *more in spec.get("rows", []):
            tags, weight = (more + [(), 1.0])[:2] if more else ((), 1.0)
            for r in decision_rows(games, seat, spec["ep"] * 2 + seat, team, arch, spec["split"], tags, weight):
                for tag in r.pop("tags", []):
                    by_tag[tag].append(r)
        del replay, games
        out["shards"] = write_shards(by_tag, spec["ep"])  # to disk: the parent only gets paths
        del by_tag
        gc.collect()
        out["s"] = time.perf_counter() - t0
        return out
    except Exception as e:  # noqa: BLE001 - one bad file is counted, the run goes on
        return {"status": f"error: {type(e).__name__}: {str(e)[:160]}"}


# ---------- aggregation ----------

def aggregate_reads(evals: list[dict]) -> dict:
    """Per checkpoint and guesser: shares right (exact, archetype, near), mean overlap, log-loss."""
    out: dict = {}
    for group in ("all", *sorted({str(e["arch"]) for e in evals})):
        es = evals if group == "all" else [e for e in evals if str(e["arch"]) == group]
        g: dict = {"n": len(es)}
        for cp in CHECKPOINTS:
            rs = [e["reads"][cp] for e in es if cp in e["reads"]]
            if not rs:
                continue
            row = {"n": len(rs), "in_catalogue": mean(r["in_catalogue"] for r in rs),
                   "logloss_list": -mean(r["logp_list"] for r in rs if r["logp_list"] is not None),
                   "logloss_arch": -mean(r["logp_arch"] for r in rs)}
            for who in ("belief", "most_in_common", "prior"):
                for k in ("exact", "arch", "near", "overlap"):
                    row[f"{who}_{k}"] = mean(r[who][k] for r in rs)
            g[cp] = row
        out[group] = g
    return out


def aggregate_hands(evals: list[dict]) -> dict:
    out: dict = {}
    recs = [h for e in evals for h in e["hands"]]
    for group, rs in (("all turns", recs), ("their turn 3+", [h for h in recs if h["own"] >= 2])):
        g = {"n": len(rs)}
        for k in ("belief uniform", "belief behaviour", "oracle uniform", "oracle behaviour"):
            g[k] = {m: mean(r[k][m] for r in rs if r[k][m] is not None) for m in ("played_p", "played_log", "hand_p", "bce")}
        out[group] = g
    return out


def mean(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


# ---------- move models ----------

def net_from(path: str):
    """(net, norms) of a saved model, to fine-tune from (tools/train_deck_policy.train init)."""
    import numpy as np
    with np.load(path) as f:
        a = {k: f[k] for k in f.files}
    W, b, i = [], [], 0
    while f"W{i}" in a:
        W.append(a[f"W{i}"].astype(np.float64))
        b.append(a[f"b{i}"].astype(np.float64))
        i += 1
    return SimpleNamespace(W=W, b=b), tuple(a[k].astype(np.float64) for k in ("s_mean", "s_std", "o_mean", "o_std"))


# ---------- decision shards (memory: arrays on disk, never a dict per decision in the parent) ----------

def shard_dir() -> Path:
    return DATA_DIR / "shards"


def pack(rows: list[dict]) -> dict:
    """Compact records (decision_rows) -> arrays: single and multi-card picks (S, O float16 and their
    per-decision fields) and pick-count records (c_*)."""
    import numpy as np
    picks = [r for r in rows if r.get("kind") != "count"]
    counts = [r for r in rows if r.get("kind") == "count"]
    teams = sorted({r.get("team", "") for r in rows})
    tix = {t: i for i, t in enumerate(teams)}
    a: dict = {"teams": np.array(teams if teams else [""])}

    def block(rs, p):
        if not rs:
            return
        n_opt = np.array([len(r["o"]) for r in rs], dtype=np.int32)
        a[p + "S"] = np.stack([np.asarray(r["s"], dtype=np.float16) for r in rs])
        a[p + "O"] = np.concatenate([np.asarray(r["o"], dtype=np.float16).reshape(len(r["o"]), -1) for r in rs])
        a[p + "n"] = n_opt
        a[p + "T"] = np.concatenate([np.asarray(r["target"] if r.get("target") else
                                                [float(i == r["label"]) for i in range(len(r["o"]))], dtype=np.float16)
                                     for r in rs])
        a[p + "label"] = np.array([r["label"] for r in rs], dtype=np.int32)
        a[p + "ctx"] = np.array([r.get("ctx") if r.get("ctx") is not None else -1 for r in rs], dtype=np.int16)
        a[p + "turn"] = np.array([r.get("turn") or 0 for r in rs], dtype=np.int16)
        a[p + "ep"] = np.array([r["ep"] for r in rs], dtype=np.int64)
        a[p + "game"] = np.array([r.get("game", 0) for r in rs], dtype=np.int8)
        a[p + "w"] = np.array([r.get("w", 1.0) for r in rs], dtype=np.float32)
        a[p + "fms"] = np.array([r.get("fms", 0.0) for r in rs], dtype=np.float32)
        a[p + "team"] = np.array([tix[r.get("team", "")] for r in rs], dtype=np.int32)
        a[p + "multi"] = np.array([bool(r.get("picks")) for r in rs], dtype=np.bool_)

    block([r for r in picks if len(r["o"]) and 0 <= r["label"] < len(r["o"])], "")
    block([r for r in counts if len(r["o"]) and 0 <= r["label"] < len(r["o"])], "c_")
    return a


def write_shards(rows_by_tag: dict, ep: int) -> dict:
    """One small .npz per (episode, tag) under logs/opponent_data/shards/<tag>/; returns {tag: (path, decisions)}."""
    import numpy as np
    out = {}
    for tag, rows in rows_by_tag.items():
        if not rows:
            continue
        folder = shard_dir() / tag
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{ep}.npz"
        a = pack(rows)
        np.savez(path, **a)
        out[tag] = (str(path), len(a.get("label", [])))
    return out


def load_shards(files: list[str], prefix: str = "", limit: int | None = None):
    """Concatenate shards' arrays (prefix '' picks, 'c_' counts) into one SimpleNamespace, team names
    resolved; seg maps option rows to decisions. limit: stop after that many decisions."""
    import numpy as np
    parts, n = [], 0
    for f in files:
        with np.load(f) as z:
            if prefix + "S" not in z.files:
                continue
            d = {k[len(prefix):]: z[k] for k in z.files if k.startswith(prefix) and (prefix or not k.startswith("c_"))}
            names = [str(t) for t in z["teams"]]
        d["team"] = np.array([names[i] for i in d["team"]], dtype=object)
        parts.append(d)
        n += len(d["label"])
        if limit and n >= limit:
            break
    if not parts:
        return None
    keys = ("S", "O", "n", "T", "label", "ctx", "turn", "ep", "game", "w", "fms", "team", "multi")
    data = SimpleNamespace(**{k: np.concatenate([p[k] for p in parts]) for k in keys})
    del parts
    data.seg = np.repeat(np.arange(len(data.n)), data.n)
    data.starts = np.r_[0, np.cumsum(data.n)[:-1]]
    return data


def meta_of(d) -> dict:
    """tools/train_deck_policy.evaluate's meta for loaded arrays (no fallback move: base -1)."""
    import numpy as np
    picks = [sorted(np.flatnonzero(d.T[s:s + k] > 0).tolist()) if m else None
             for s, k, m in zip(d.starts, d.n, d.multi, strict=True)]
    n = len(d.label)
    return {"label": d.label, "base": np.full(n, -1), "ctx": d.ctx, "ep": d.ep, "src": np.array(["kaggle"] * n),
            "picks": picks, "base_picks": [[] for _ in range(n)], "w": d.w}


# ---------- move models: training on arrays ----------

def chunk_stats(X, rows=None, chunk: int = 200_000):
    """Mean and std (float64) of X's rows (all, or the boolean mask `rows`), in chunks."""
    import numpy as np
    s = np.zeros(X.shape[1])
    s2 = np.zeros(X.shape[1])
    cnt = 0
    for i in range(0, len(X), chunk):
        x = X[i:i + chunk].astype(np.float64)
        if rows is not None:
            x = x[rows[i:i + chunk]]
        s += x.sum(axis=0)
        s2 += (x * x).sum(axis=0)
        cnt += len(x)
    mean = s / max(cnt, 1)
    std = np.sqrt(np.maximum(s2 / max(cnt, 1) - mean * mean, 0.0))
    return mean, np.where(std < 1e-6, 1.0, std)


def standardized(X, mean, std, chunk: int = 200_000):
    """(X - mean) / std as float16, in chunks (the training copy; batches are cast to float32)."""
    import numpy as np
    out = np.empty(X.shape, dtype=np.float16)
    for i in range(0, len(X), chunk):
        out[i:i + chunk] = ((X[i:i + chunk].astype(np.float32) - mean) / std).astype(np.float16)
    return out


def fit_arrays(d, train_dec, val_dec, hidden: str, epochs: int, batch: int, lr: float, l2: float, patience: int,
               seed: int, init=None, log=None):
    """tools/train_deck_policy.train's listwise MLP and Adam, on loaded arrays with float16 standardized
    inputs (several times less memory than lists of records). Returns (net, norms, val_top1)."""
    import numpy as np
    import train_deck_policy as tdp
    rng = np.random.default_rng(seed)
    if init is not None:
        norms = init[1]
    else:
        tr = np.zeros(len(d.label), dtype=bool)
        tr[train_dec] = True
        norms = (*chunk_stats(d.S, tr), *chunk_stats(d.O, tr[d.seg]))
    s_mean, s_std, o_mean, o_std = norms
    Xs, Xo = standardized(d.S, s_mean, s_std), standardized(d.O, o_mean, o_std)
    net = tdp.Net([d.S.shape[1] + d.O.shape[1], *[int(h) for h in hidden.split(",") if h], 1], rng)
    if init is not None:
        net.W, net.b = [W.copy() for W in init[0].W], [b.copy() for b in init[0].b]
    T, w = d.T.astype(np.float32), d.w.astype(np.float64)

    def xb(decs):
        rows, local = tdp.batch_rows(d.starts, d.n, decs)
        X = np.hstack([Xs[d.seg[rows]], Xo[rows]]).astype(np.float32)
        return X, local, T[rows], w[decs]

    val = val_dec[:20000]
    m = [np.zeros_like(W) for W in net.W] + [np.zeros_like(b) for b in net.b]
    v = [np.zeros_like(x) for x in m]
    step, best, best_state, bad = 0, np.inf, None, 0
    for epoch in range(epochs):
        order = rng.permutation(train_dec)
        for k in range(0, len(order), batch):
            decs = order[k:k + batch]
            X, local, Tb, wb = xb(decs)
            hs, p, _ = tdp.loss_and_probs(net, X, local, Tb, wb, len(decs))
            dz = wb[local] * (p * np.bincount(local, weights=Tb, minlength=len(decs))[local] - Tb) / wb.sum()
            gW, gb = net.grads(hs, dz)
            grads = [g + l2 * W for g, W in zip(gW, net.W, strict=True)] + gb
            step += 1
            for i, (P, g) in enumerate(zip(net.W + net.b, grads, strict=True)):
                m[i] = 0.9 * m[i] + 0.1 * g
                v[i] = 0.999 * v[i] + 0.001 * g * g
                P -= lr * (m[i] / (1 - 0.9 ** step)) / (np.sqrt(v[i] / (1 - 0.999 ** step)) + 1e-8)
        vl = 0.0
        if len(val):
            X, local, Tb, wb = xb(val)
            vl = tdp.loss_and_probs(net, X, local, Tb, wb, len(val))[2]
        if log:
            log(f"epoch {epoch + 1}: val loss {vl:.4f}")
        if vl < best - 1e-4:
            best, bad = vl, 0
            best_state = ([W.copy() for W in net.W], [b.copy() for b in net.b])
        else:
            bad += 1
            if bad >= patience:
                break
    if best_state:
        net.W, net.b = best_state
    val_top1 = None
    if len(val):
        X, _, _, _ = xb(val)
        z = net.forward(X)[-1][:, 0]
        off = np.r_[0, np.cumsum(d.n[val])]
        hits = 0
        for j, dd in enumerate(val):
            zz = z[off[j]:off[j + 1]]
            t = d.T[d.starts[dd]:d.starts[dd] + d.n[dd]]
            if d.multi[dd]:
                want = np.flatnonzero(t > 0)
                hits += sorted(np.argsort(-zz, kind="stable")[:len(want)].tolist()) == want.tolist()
            else:
                hits += int(np.argmax(zz)) == int(d.label[dd])
        val_top1 = round(hits / len(val), 4)
    return net, norms, val_top1


def train_move_model(job: dict) -> dict:
    """Train one listwise policy (and its pick-count model) on decision shards and score it on test shards.
    The weights file has agent/policy_weights.npz's layout (policy_model.PolicyModel).
    job: name, files (shards) or groups ([files...] per deck, each capped at per_group decisions), deck, args,
    out, tests; optional init (a model file to fine-tune from), threads (BLAS threads), fraction (share of
    the episodes), attacker."""
    try:  # BLAS threads: 1 for jobs run side by side, all CPUs for a generalist trained alone
        from threadpoolctl import threadpool_limits
        limit = threadpool_limits(job.get("threads", 1))
    except ImportError:
        limit = None
    import numpy as np
    import train_deck_policy as tdp
    t0 = time.time()
    a = {"count_hidden": "32,16", "batch": 256, "lr": 1e-3, "l2": 1e-4, "patience": 3, "seed": 0, **job["args"]}
    files = list(job.get("files") or [])
    for group in job.get("groups") or []:  # the pooled generic: each deck capped (~250 decisions per shard)
        files += group[:max(1, job.get("per_group", 10**9) // 250)]
    if job.get("fraction", 1.0) < 1.0:
        files = sorted(files)
        random.Random(0).shuffle(files)
        files = files[:max(1, int(len(files) * job["fraction"]))]
    d = load_shards(files)
    if d is None or len(d.label) < 200:
        return {"name": job["name"], "skipped": f"{0 if d is None else len(d.label)} train decisions"}
    vm = (d.ep.astype(np.uint64) * np.uint64(2654435761) % np.uint64(2**32)).astype(np.float64) / 2**32 < 0.1
    train_dec, val_dec = np.flatnonzero(~vm), np.flatnonzero(vm)
    init = net_from(job["init"]) if job.get("init") else None
    net, norms, val_top1 = fit_arrays(d, train_dec, val_dec, a["hidden"], a["epochs"], a["batch"], a["lr"], a["l2"],
                                      a["patience"], a["seed"], init)
    n_train = len(train_dec)
    del d
    arrays = tdp.export(net, norms, job["deck"])
    c = load_shards(files, "c_")
    n_counts = 0 if c is None else len(c.label)
    if c is not None and n_counts >= 50:
        cvm = (c.ep.astype(np.uint64) * np.uint64(2654435761) % np.uint64(2**32)).astype(np.float64) / 2**32 < 0.1
        cnet, cnorms, _ = fit_arrays(c, np.flatnonzero(~cvm), np.flatnonzero(cvm), a["count_hidden"], a["epochs"],
                                     a["batch"], a["lr"], a["l2"], a["patience"], a["seed"] + 1)
        arrays.update(tdp.export_count(cnet, cnorms))
    del c
    arrays["attacker"] = np.array(job.get("attacker", -1))
    path = Path(job["out"])
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, **arrays)
    params = sum(int(np.prod(arrays[k].shape)) for k in arrays if k[:1] in "Wb" and k[1:].isdigit())
    out = {"name": job["name"], "weights": str(path), "train_decisions": n_train, "train_counts": n_counts,
           "count_model": "c_W0" in arrays, "hidden": a["hidden"], "params": params, "val_top1": val_top1,
           "init": Path(job["init"]).name if job.get("init") else None, "fraction": job.get("fraction", 1.0),
           "train_s": round(time.time() - t0), **score_model(path, job["tests"])}
    if limit is not None:
        limit.restore_original_limits()
    return out


def turn_agreement(model, d, decs) -> dict:
    """Whole turns (teacher forced): share of a player's turns in which the model's top choice matched
    every one of their decisions (a multi-card pick: the top k with their k equals their set)."""
    import numpy as np
    turns: dict = {}
    for dd in decs:
        s, k = d.starts[dd], d.n[dd]
        z = model.logits(d.S[dd], d.O[s:s + k])
        if d.multi[dd]:
            want = np.flatnonzero(d.T[s:s + k] > 0)
            hit = sorted(np.argsort(-z, kind="stable")[:len(want)].tolist()) == want.tolist()
        else:
            hit = int(np.argmax(z)) == int(d.label[dd])
        key = (int(d.ep[dd]), int(d.game[dd]), int(d.turn[dd]))
        turns[key] = turns.get(key, True) and bool(hit)
    main = {k: v for k, v in turns.items() if k[2] > 0}
    return {"turns": len(main), "whole_turn": round(sum(main.values()) / len(main), 4) if main else None}


def score_model(path: Path, tests: dict) -> dict:
    """Held-out top-1 / top-3 per test archetype: all decisions, the main step, multi-card sets, pick counts,
    whole turns and ms per decision, for all test seats and split into teams seen / new in training."""
    import numpy as np
    import train_deck_policy as tdp
    model = tdp.policy_model.PolicyModel.load(path)
    res = {}
    for arch, info in tests.items():
        d = load_shards(info["files"])
        if d is None:
            continue
        meta = meta_of(d)
        seen = set(info.get("seen_teams") or [])
        known = np.array([t in seen for t in d.team])
        alld = np.arange(len(d.label))
        parts = {"all": alld}
        if known.any() and not known.all():
            parts["seen teams"], parts["new teams"] = alld[known], alld[~known]
        c = load_shards(info["files"], "c_")
        out = {}
        for name, decs in parts.items():
            t1 = time.perf_counter()
            r = tdp.evaluate(model, d.S, d.O, d.seg, meta, decs)
            fwd_ms = (time.perf_counter() - t1) * 1000 / max(1, len(decs))
            o = {g: r[g] for g in ("all", "ctx 0", "multi all") if g in r}
            single, multi = r.get("all") or {}, r.get("multi all") or {}
            n1, n2 = single.get("n", 0), multi.get("n", 0)
            o["every"] = {"n": n1 + n2, "top1": round((single.get("top1", 0) * n1 + multi.get("set_true_k", 0) * n2)
                                                      / max(1, n1 + n2), 4)}
            o["ms"] = {"forward": round(fwd_ms, 3), "features": round(float(d.fms[decs].mean()), 3) if len(decs) else None}
            o["turns"] = turn_agreement(model, d, decs)
            if name == "all" and c is not None and model.count_net is not None:
                o.update(tdp.evaluate_count(model, c.S, c.O, c.seg, meta_of(c), np.arange(len(c.label))))
            out[name] = o
        res[str(arch)] = out
    return {"tests": res}


# ---------- report ----------

def report(summary: dict, reads: dict, hands: dict, moves: list[dict], field: list[dict]) -> str:
    L = ["# v11 step 3a: reading the opponent (held-out daily-data games)", "", "```",
         json.dumps(summary, indent=1), "```", ""]
    L += ["## Deck belief (section 6: right list by turn 2, turn 4, end of game 1)", "",
          ("Per seat-match of the test day, the opponent's list as the belief's top list, the agent's current guess "
           "(the catalogue list with most cards in common with what was shown) and the prior's top list. exact: the "
           "very list; arch: same main attacker; near: within 6 cards; overlap: cards right out of 60; log-loss of the "
           "true list (when it is in the catalogue) and of its archetype."), ""]
    L += [("| checkpoint | n | in catalogue | belief exact / arch / near / overlap | most-in-common exact / arch / near / "
           "overlap | prior exact / arch / overlap | log-loss list / arch |"), "|---|---|---|---|---|---|---|"]
    for cp in CHECKPOINTS:
        r = reads["all"].get(cp)
        if r:
            L.append(f"| {cp} | {r['n']} | {r['in_catalogue']} | {r['belief_exact']} / {r['belief_arch']} / {r['belief_near']} / "
                     f"{r['belief_overlap']} | {r['most_in_common_exact']} / {r['most_in_common_arch']} / "
                     f"{r['most_in_common_near']} / {r['most_in_common_overlap']} | {r['prior_exact']} / {r['prior_arch']} / "
                     f"{r['prior_overlap']} | {r['logloss_list']} / {r['logloss_arch']} |")
    L += ["", "Per true archetype (belief exact / arch / overlap at turn 2, turn 4, end of game 1):", "",
          "| archetype | n | turn 2 | turn 4 | end game 1 |", "|---|---|---|---|---|"]
    for g, r in sorted(reads.items(), key=lambda x: -x[1]["n"]):
        if g == "all" or r["n"] < 10:
            continue
        cells = [f"{r[cp]['belief_exact']} / {r[cp]['belief_arch']} / {r[cp]['belief_overlap']}" if cp in r else "-"
                 for cp in ("turn 2", "turn 4", "end game 1")]
        L.append(f"| {g} | {r['n']} | " + " | ".join(cells) + " |")
    L += ["", "## Hidden cards (section 6: probability given to the cards they play next)", "",
          ("At the start of each opponent turn: played p = mean probability given to each card they then played from "
           "their hand (higher is better), played log its mean log, hand p the mean over their whole hand, bce the "
           "log-loss over every candidate card (lower is better). uniform = from the list alone; behaviour = weighted by "
           "the turns they didn't play a card; belief = the belief's top lists; oracle = their true list."), "",
          "| turns | n | guess | played p | played log | hand p | bce |", "|---|---|---|---|---|---|---|"]
    for group, g in hands.items():
        for k in ("belief uniform", "belief behaviour", "oracle uniform", "oracle behaviour"):
            m = g[k]
            L.append(f"| {group} | {g['n']} | {k} | {m['played_p']} | {m['played_log']} | {m['hand_p']} | {m['bce']} |")
    L += ["", "## Move models (section 6: their actual next move, top 1 / top 3, per deck)", "",
          ("Each field archetype's own model and the generic model, on the test day's decisions of that archetype. "
           "first: the engine's first option. main: main-step decisions only. Seen / new teams: the test seat's team "
           "played this archetype in the training days or not."), "",
          ("| archetype | share | held out | test decisions | own model top-1 / top-3 | main top-1 / top-3 | "
           "multi sets | count | whole turns | generic top-1 / top-3 / whole turns | first | "
           "own: seen teams / new teams top-1 |"), "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    gen = next((m for m in moves if m["name"] == "generic"), {})
    for f in field:
        a = str(f["attacker"])
        own = next((m for m in moves if m["name"] == f"arch-{a}"), {})
        t = (own.get("tests") or {}).get(a, {})
        gt = (gen.get("tests") or {}).get(a, {})
        al, mn, ga = t.get("all", {}).get("all", {}), t.get("all", {}).get("ctx 0", {}), gt.get("all", {}).get("all", {})
        seen = t.get("seen teams", {}).get("all", {}).get("top1", "-")
        new = t.get("new teams", {}).get("all", {}).get("top1", "-")
        n = al.get("n") or ga.get("n") or "-"
        ta = t.get("all", {})
        multi = ta.get("multi all", {}).get("set_true_k", "-")
        cnt = ta.get("count all", {}).get("model", "-")
        wt = (ta.get("turns") or {}).get("whole_turn", "-")
        gwt = (gt.get("all", {}).get("turns") or {}).get("whole_turn", "-")
        L.append(f"| {f['attacker']} | {f['share']:.1%} | {'yes' if f.get('held_out') else ''} | {n} | "
                 f"{al.get('top1', '-')} / {al.get('top3', '-')} | {mn.get('top1', '-')} / {mn.get('top3', '-')} | "
                 f"{multi} | {cnt} | {wt} | {ga.get('top1', '-')} / {ga.get('top3', '-')} / {gwt} | "
                 f"{(al or ga).get('first', '-')} | {seen} / {new} |")
    L += ["", ("multi sets: exact set of a multi-card pick with the player's count; count: the count model takes as many "
               "cards as the player; whole turns: share of their turns where the model's top choice matched every "
               "decision (teacher forced: each decision from the real position). Held-out decks: "
               + ", ".join(str(f["attacker"]) for f in field if f.get("held_out")) + ".")]
    L += generalist_section(moves, field)
    return "\n".join(L) + "\n"


def cell(m: dict | None, arch: str, keys=("every", "top1")) -> str:
    t = ((m or {}).get("tests") or {}).get(arch, {}).get("all", {})
    v = t
    for k in keys:
        v = (v or {}).get(k) if isinstance(v, dict) else None
    return "-" if v is None else str(v)


def generalist_section(moves: list[dict], field: list[dict]) -> list[str]:
    """The step 3a recipe comparison (coordinator, 2026-12-17): generalists by size and data share on every
    test decision, then per deck separate vs generalist vs fine-tuned."""
    gens = [m for m in moves if m.get("name", "").startswith("gen-")]
    if not gens:
        return []
    by = {m["name"]: m for m in moves}
    L = ["", "## Generalist and fine-tuning (all decisions of the test day)", "",
         ("every: top-1 over every decision with 2+ options (single picks, and multi-card picks as exact sets with the "
          "player's count), comparable with the forum post's 70.8% on all decisions; single top-1 / top-3 on single picks; "
          "ms: features + forward pass per decision in numpy (one CPU)."), "",
         ("| model | hidden | params | data share | train decisions | val top-1 | every top-1 | single top-1 / top-3 | "
          "main top-1 | whole turns | ms features + forward | train s |"), "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in gens:
        t = ((m.get("tests") or {}).get("all") or {}).get("all") or {}
        ms = t.get("ms") or {}
        L.append(f"| {m['name']} | {m.get('hidden')} | {m.get('params')} | {m.get('fraction', 1.0)} | {m.get('train_decisions')} | "
                 f"{m.get('val_top1')} | {(t.get('every') or {}).get('top1', '-')} | {(t.get('all') or {}).get('top1', '-')} / "
                 f"{(t.get('all') or {}).get('top3', '-')} | {(t.get('ctx 0') or {}).get('top1', '-')} | "
                 f"{(t.get('turns') or {}).get('whole_turn', '-')} | {ms.get('features')} + {ms.get('forward')} | {m.get('train_s')} |")
    gen = by.get("generic")
    L += ["", f"Per deck (every-decision top-1; whole turns in brackets). generic = {gen.get('copy_of') if gen else '-'}.", "",
          "| deck | held out | separate | generalist | fine-tuned |", "|---|---|---|---|---|"]
    for f in field:
        a = str(f["attacker"])
        row = []
        for m in (by.get(f"arch-{a}"), gen, by.get(f"ft-{a}")):
            row.append(f"{cell(m, a)} ({cell(m, a, ('turns', 'whole_turn'))})" if m else "-")
        L.append(f"| {a} | {'yes' if f.get('held_out') else ''} | " + " | ".join(row) + " |")
    return L


# ---------- main ----------

def mem() -> str:
    """Memory for progress lines: the container's real (anonymous) memory and its page cache (cgroup v2
    memory.stat; Railway's gauge counts both, and only the first can get a run killed), the parent's RSS
    and where the day zips live (a tmpfs /tmp would hold them in RAM)."""
    out = []
    try:
        stat = dict(ln.split() for ln in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines())
        out.append(f"anon {int(stat['anon']) / 1e9:.1f} GB, file cache {int(stat['file']) / 1e9:.1f} GB")
    except (OSError, KeyError, ValueError):
        pass
    try:
        rss = next(ln for ln in Path("/proc/self/status").read_text().splitlines() if ln.startswith("VmRSS"))
        out.append(f"parent {int(rss.split()[1]) / 1e6:.2f} GB")
    except (OSError, StopIteration, ValueError):
        pass
    return "mem: " + ("; ".join(out) or "n/a")


def tmp_fs() -> str:
    """The filesystem type holding tempfile.gettempdir() (where day_zip keeps the zips)."""
    import tempfile
    tmp = Path(tempfile.gettempdir()).resolve()
    best, kind = "", "?"
    try:
        for ln in Path("/proc/mounts").read_text().splitlines():
            parts = ln.split()
            if len(parts) > 2 and str(tmp).startswith(parts[1]) and len(parts[1]) >= len(best):
                best, kind = parts[1], parts[2]
    except OSError:
        pass
    return f"{tmp} on {best or '?'} ({kind})"


def episode_half(ep: int) -> str:
    """'pilot' or 'agent': a stable hash of the episode id splits the training days' episodes in two, so the
    test pilots and the in-agent models learn from the same recent days but never the same game
    (coordinator, 2026-12-17: split by episode, not by age or team). Its own multiplier, independent of
    train_deck_policy.val_mask's."""
    return "pilot" if (int(ep) * 2246822519) % 2**32 < 2**31 else "agent"


def held_out(field: list[dict], spec: str) -> set:
    """Archetypes with no model of their own. auto: ranks 7 and 8 of the top 8 field decks by seats
    (step 0's field, so its overfitting check plays them; coordinator, 2026-12-17); none; or ids."""
    if spec == "auto":
        top8 = sorted(field, key=lambda f: -f["seats"])[:8]
        return {f["attacker"] for f in (top8[6:8] if len(top8) >= 8 else top8[-2:])}
    if spec == "none":
        return set()
    return {int(x) for x in spec.split(",") if x.strip()}


def checkpoint() -> None:
    subprocess.run(["bash", str(ROOT / "scripts" / "checkpoint.sh")], check=False)


def die_with_parent(init=None, *initargs) -> None:
    """Pool worker initializer: the kernel kills this worker if the parent dies (an out-of-memory kill left
    workers holding the container open for hours, 2026-12-17), then the caller's own initializer."""
    try:
        import ctypes
        import signal
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
    except (OSError, AttributeError):
        pass  # not Linux: nothing to do
    if init is not None:
        init(*initargs)


def run_pool(fn, specs, workers, init=None, initargs=()):
    with ProcessPoolExecutor(workers, initializer=die_with_parent, initargs=(init, *initargs)) as ex:
        yield from ex.map(fn, specs, chunksize=2)


def probe_days(index: list[dict], csv_file, day_zip) -> None:
    """How far back the daily datasets still download: every day's manifest, then the oldest day's zip."""
    ok, bad = [], []
    for day in index:
        try:
            csv_file(f"kaggle/{day['daily_dataset_slug']}", "manifest.csv")
            ok.append(day["date"])
        except Exception as e:  # noqa: BLE001 - reported, not fatal
            bad.append(day["date"])
            print(f"  PROBE {day['date']}: manifest failed ({type(e).__name__}: {str(e)[:100]})", flush=True)
    print(f"PROBE manifests: {len(ok)} of {len(index)} days download; oldest {min(ok) if ok else None}; "
          f"failed {bad}", flush=True)
    for day in sorted(index, key=lambda d: d["date"])[:1]:
        try:
            z = day_zip(f"kaggle/{day['daily_dataset_slug']}")
            print(f"PROBE oldest zip {day['date']}: ok ({z.stat().st_size / 1e9:.2f} GB)", flush=True)
            shutil.rmtree(z.parent, ignore_errors=True)
        except Exception as e:  # noqa: BLE001
            print(f"PROBE oldest zip {day['date']}: failed ({type(e).__name__}: {str(e)[:100]})", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=4, help="daily datasets: the newest is the test day, the rest train")
    ap.add_argument("--skip-days", type=int, default=0, help="skip the newest N served days (other days for pilots)")
    ap.add_argument("--probe-days", action="store_true", help="also check every listed day's manifest and the oldest zip")
    ap.add_argument("--half-life", type=float, default=0.0,
                    help="recency weight of a training decision: 0.5 ** (age in days / half-life); 0 = equal weights")
    ap.add_argument("--belief-days", type=int, default=3, help="newest training days the catalogue and rates come from")
    ap.add_argument("--min-list-seats", type=int, default=2)
    ap.add_argument("--max-lists", type=int, default=300)
    ap.add_argument("--field-k", type=int, default=8)
    ap.add_argument("--min-share", type=float, default=0.01)
    ap.add_argument("--held-out", default="auto",
                    help="archetype ids with no model (comma list); auto = ranks 7 and 8 of the top 8 by seats; none")
    ap.add_argument("--stats-episodes", type=int, default=1200)
    ap.add_argument("--eval-episodes", type=int, default=600)
    ap.add_argument("--train-seats", type=int, default=150, help="training seat-matches per field deck")
    ap.add_argument("--test-seats", type=int, default=60, help="test seat-matches per field deck")
    ap.add_argument("--generic-per-deck", type=int, default=6000,
                    help="without --gen-seats: train decisions per deck in the generic model")
    ap.add_argument("--gen-seats", type=int, default=0,
                    help="generalist: seat-matches of every deck but the held-out ones (0 = the old pooled generic)")
    ap.add_argument("--gen-test-seats", type=int, default=400, help="test seat-matches of any deck, for all-decision accuracy")
    ap.add_argument("--gen-hidden", default="128,64", help="generalist sizes to try, ';'-separated")
    ap.add_argument("--gen-epochs", type=int, default=15)
    ap.add_argument("--curve", default="", help="also train the first generalist size on these shares of its data")
    ap.add_argument("--finetune", action="store_true", help="fine-tune the best generalist per field deck")
    ap.add_argument("--ft-epochs", type=int, default=8)
    ap.add_argument("--ft-lr", type=float, default=3e-4)
    ap.add_argument("--hidden", default="64,32")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--patience", type=int, default=3)
    ap.add_argument("--episode-half", choices=("all", "pilot", "agent"), default="all",
                    help="train the move models on one half of the training episodes (episode_half): pilot for step 0's "
                         "pilots, agent for the models inside our agent; the test day is scored whole")
    ap.add_argument("--no-moves", action="store_true", help="skip the move models")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--pass-workers", type=int, default=0,
                    help="processes reading replays in passes 2-3 (each holds one parsed replay); 0 = --workers")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    if not vf.has_table():
        raise SystemExit("agent/card_table.json missing: run tools/build_card_table.py first")
    from extract_value_features import INDEX, csv_file, day_zip
    from meta_report import main_attacker
    workers = args.workers or os.cpu_count()
    t0 = time.time()
    rng = random.Random(args.seed)

    index = sorted(csv_file(INDEX, "manifest.csv"), key=lambda r: r["date"], reverse=True)
    index = [d for d in index if not d["daily_dataset_slug"].endswith("-index")]
    print(f"Index: {len(index)} daily datasets, {index[-1]['date'] if index else None} to "
          f"{index[0]['date'] if index else None}", flush=True)
    if args.probe_days:
        probe_days(index, csv_file, day_zip)
    days, skipped, failed = [], args.skip_days, []
    for day in index:
        if len(days) == args.days:
            break
        ref = f"kaggle/{day['daily_dataset_slug']}"
        try:
            manifest = csv_file(ref, "manifest.csv")
            if skipped:
                skipped -= 1
                print(f"  {day['date']}: skipped (--skip-days)", flush=True)
                continue
            z = day_zip(ref)
        except Exception as e:  # noqa: BLE001 - a day Kaggle doesn't serve is skipped and reported
            failed.append(day["date"])
            print(f"  {day['date']}: skipped ({type(e).__name__}: {str(e)[:120]})", flush=True)
            continue
        days.append({"date": day["date"], "zip": str(z), "episodes": [r["episode_id"] for r in manifest]})
    print(f"DAYS used {[d['date'] for d in days]}; failed {failed}", flush=True)
    if len(days) < 2:
        raise SystemExit("need at least 2 served days (1 train, 1 test)")
    test_day, train_days = days[0]["date"], [d["date"] for d in days[1:]]
    age = {d: i for i, d in enumerate(train_days)}  # 0 = newest training day
    belief_set = set(train_days[:args.belief_days])
    print(f"Test day {test_day}; training days {train_days}", flush=True)

    def weight(day: str) -> float:
        return 0.5 ** (age[day] / args.half_life) if args.half_life > 0 and day in age else 1.0

    # pass 1: scan
    specs = [{"day": d["date"], "zip": d["zip"], "file": f"{e}.json", "ep": int(e)} for d in days for e in d["episodes"]]
    episodes, seats, scan_skip = [], [], collections.Counter()
    for res in run_pool(scan_task, specs, workers):
        if "seats" not in res:
            scan_skip[res.get("skip") or res.get("error")] += 1
            continue
        episodes.append(res)
        for s in res["seats"]:
            seats.append({**s, "day": res["day"], "ep": res["ep"], "attacker": main_attacker(s["deck"])})
    train_seats = [s for s in seats if s["day"] != test_day]
    test_seats = [s for s in seats if s["day"] == test_day]
    belief_seats = [s for s in train_seats if s["day"] in belief_set]
    print(f"Zips: {tmp_fs()}; {mem()}", flush=True)
    print(f"Scanned {len(episodes)} episodes ({len(train_seats)} train seats, {len(test_seats)} test seats), "
          f"skipped {dict(scan_skip)}, {time.time() - t0:.0f} s", flush=True)

    # the catalogue, the field and the held-out decks come from the newest --belief-days training days
    lists = collections.Counter(tuple(s["deck"]) for s in belief_seats)
    teams_of = collections.defaultdict(set)
    for s in belief_seats:
        teams_of[tuple(s["deck"])].add(s["team"])
    catalogue = [{"ids": list(k), "seats": n, "attacker": main_attacker(list(k)), "teams": len(teams_of[k])}
                 for k, n in lists.most_common(args.max_lists) if n >= args.min_list_seats]
    arch_seats = collections.Counter(s["attacker"] for s in belief_seats if s["attacker"] is not None)
    tot = sum(arch_seats.values()) or 1
    field = [{"attacker": a, "seats": n, "share": n / tot} for a, n in arch_seats.most_common(args.field_k)
             if n / tot >= args.min_share]
    held = held_out(field, args.held_out)
    for f in field:
        f["held_out"] = f["attacker"] in held
        f["modal"] = list(collections.Counter(tuple(s["deck"]) for s in belief_seats
                                              if s["attacker"] == f["attacker"]).most_common(1)[0][0])
    cat_keys = {tuple(d["ids"]) for d in catalogue}
    coverage = mean(int(tuple(s["deck"]) in cat_keys) for s in test_seats)
    print(f"Catalogue: {len(catalogue)} lists covering {sum(d['seats'] for d in catalogue)} of {len(belief_seats)} seats; "
          f"test seats whose exact list is in it: {coverage}", flush=True)
    print(f"HELD_OUT {','.join(str(a) for a in sorted(held))}", flush=True)
    print("Field: " + ", ".join(f"{f['attacker']} {f['share']:.1%}{' (held out)' if f['held_out'] else ''}"
                                for f in field), flush=True)

    def pick(pool_, k):
        pool_ = list(pool_)
        rng.shuffle(pool_)
        return pool_[:k]

    # seat selection (seeded): (day, ep) -> {seat: [team, arch, tags]}
    want: dict = collections.defaultdict(dict)

    def add(s, tag):
        e = want[(s["day"], s["ep"])].setdefault(s["seat"], [s["team"], s["attacker"], set()])
        e[2].add(tag)

    field_ids = {f["attacker"] for f in field}
    if args.episode_half != "all":  # the move models' training seats only; deck belief and the field use all
        train_seats = [s for s in train_seats if episode_half(s["ep"]) == args.episode_half]
        print(f"Episode half '{args.episode_half}': {len(train_seats)} training seats", flush=True)
    if not args.no_moves:
        for a in field_ids:
            if a not in held:  # a held-out deck gets no model of its own
                for s in pick([s for s in train_seats if s["attacker"] == a and s["team"] not in OUR_TEAMS],
                              args.train_seats):
                    add(s, f"deck-{a}")
            for s in pick([s for s in test_seats if s["attacker"] == a and s["team"] not in OUR_TEAMS], args.test_seats):
                add(s, f"test-{a}")
        if args.gen_seats:  # every deck but the held-out ones (held out of everything, section 5)
            ok = [s for s in train_seats if s["attacker"] not in held and s["team"] not in OUR_TEAMS]
            for s in pick(ok, args.gen_seats):
                add(s, "gen")
            for s in pick([s for s in test_seats if s["team"] not in OUR_TEAMS], args.gen_test_seats):
                add(s, "test-all")
    by_key = {(e["day"], e["ep"]): e for e in episodes}
    belief_eps = [e for e in episodes if e["day"] in belief_set]
    test_eps = [e for e in episodes if e["day"] == test_day]
    stats_keys = {(e["day"], e["ep"]) for e in pick(belief_eps, args.stats_episodes)}
    eval_keys = {(e["day"], e["ep"]) for e in pick(test_eps, args.eval_episodes)}
    seen_teams = collections.defaultdict(set)  # teams each deck's model trains on (seen vs new teams)
    for key, seat_map in want.items():
        if key[0] != test_day:
            for team, arch, tags in seat_map.values():
                if f"deck-{arch}" in tags:
                    seen_teams[str(arch)].add(team)
    seen_teams = {a: sorted(t) for a, t in seen_teams.items()}
    shutil.rmtree(shard_dir(), ignore_errors=True)

    def row_specs(key, split):
        return [(seat, team, arch, sorted(tags), weight(key[0])) for seat, (team, arch, tags) in want.get(key, {}).items()]

    # pass 2: training days (rates from the newest days, train records from all)
    acc = {"rev": {}, "play": {}}
    train_files: dict = collections.defaultdict(list)
    counts: collections.Counter = collections.Counter()
    keys2 = sorted(stats_keys | {k for k in want if k[0] != test_day})
    specs = [{**{k: by_key[key][k] for k in ("zip", "file", "ep")}, "stats": key in stats_keys,
              "rows": row_specs(key, "train"), "split": "train"} for key in keys2]
    status = collections.Counter()
    for i, res in enumerate(run_pool(work_task, specs, args.pass_workers or workers), 1):
        status[res["status"][:60]] += 1
        if "stats" in res:
            merge_stats(acc, res["stats"])
        for tag, (path, n) in (res.get("shards") or {}).items():
            train_files[tag].append(path)
            counts[tag] += n
        if i % 500 == 0:
            print(f"  pass 2: {i}/{len(specs)} episodes, {time.time() - t0:.0f} s; {mem()}", flush=True)
    rates = fit_rates(acc)
    print(f"Pass 2: {len(specs)} episodes {dict(status)}; rates for {len(rates.reveal)} cards; "
          f"decisions {dict(counts)}, {time.time() - t0:.0f} s", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "deck_belief.json").write_text(json.dumps(
        {"test_day": test_day, "train_days": sorted(belief_set, reverse=True), "catalogue": catalogue,
         "rates": rates.to_json(), "field": field}, separators=(",", ":")))
    checkpoint()

    # pass 3: test day (evaluation, test records)
    evals, test_files = [], collections.defaultdict(list)
    keys3 = sorted(eval_keys | {k for k in want if k[0] == test_day})
    specs = [{**{k: by_key[key][k] for k in ("zip", "file", "ep")}, "eval": key in eval_keys,
              "rows": row_specs(key, "test"), "split": "test"} for key in keys3]
    status = collections.Counter()
    for i, res in enumerate(run_pool(work_task, specs, args.pass_workers or workers, eval_init,
                                     (catalogue, rates.to_json())), 1):
        status[res["status"][:60]] += 1
        evals += res.get("eval", [])
        for tag, (path, _) in (res.get("shards") or {}).items():
            test_files[tag[5:]].append(path)  # test-<a> -> <a>, test-all -> all
        if i % 200 == 0:
            print(f"  pass 3: {i}/{len(specs)} episodes, {time.time() - t0:.0f} s; {mem()}", flush=True)
    print(f"Pass 3: {len(specs)} episodes {dict(status)}; {len(evals)} seat views, {time.time() - t0:.0f} s", flush=True)
    reads, hands = aggregate_reads(evals), aggregate_hands(evals)
    summary = {"test_day": test_day, "train_days": train_days, "failed_days": failed, "belief_days": sorted(belief_set),
               "half_life": args.half_life, "episode_half": args.episode_half, "episodes": len(episodes), "train_seats": len(train_seats),
               "test_seats": len(test_seats), "catalogue_lists": len(catalogue), "test_exact_coverage": coverage,
               "stats_episodes": len(stats_keys), "eval_episodes": len(eval_keys), "seat_views": len(evals),
               "held_out": sorted(held), "seconds": round(time.time() - t0)}
    write_report(summary, reads, hands, [], field)
    checkpoint()

    moves = [] if args.no_moves else train_all(args, field, train_files, test_files, seen_teams, workers)
    if moves:
        write_index(field, moves)
    summary["seconds"] = round(time.time() - t0)
    write_report(summary, reads, hands, moves, field)
    return 0


def train_all(args, field, train_files, test_files, seen_teams, workers) -> list[dict]:
    """Separate small models per field deck; with --gen-seats, generalists (each size, the learning
    curve) trained one at a time on all CPUs, then the best one fine-tuned per deck (--finetune)."""
    targs = {"hidden": args.hidden, "epochs": args.epochs, "batch": 256, "lr": 1e-3, "l2": 1e-4,
             "patience": args.patience, "seed": args.seed}
    tests = {a: {"files": fs, "seen_teams": seen_teams.get(a, [])} for a, fs in test_files.items()}
    mm = OUT / "move_models"
    jobs = []
    for f in field:
        a = str(f["attacker"])
        if f["held_out"] or f"deck-{a}" not in train_files:
            continue
        jobs.append({"name": f"arch-{a}", "attacker": int(a), "files": train_files[f"deck-{a}"], "deck": f["modal"],
                     "args": targs, "out": str(mm / f"arch-{a}.npz"), "tests": {a: tests[a]} if a in tests else {}})
    moves: list[dict] = []
    if not args.gen_seats:  # the first run's pooled generic model: each deck capped
        groups = [sorted(train_files[f"deck-{f['attacker']}"]) for f in field
                  if not f["held_out"] and f"deck-{f['attacker']}" in train_files]
        if groups:
            jobs.append({"name": "generic", "groups": groups, "per_group": args.generic_per_deck, "deck": field[0]["modal"],
                         "args": targs, "out": str(mm / "generic.npz"), "tests": tests})
    run_jobs(jobs, workers, moves)
    if args.gen_seats and "gen" in train_files:
        gjobs = []
        sizes = [h for h in args.gen_hidden.split(";") if h.strip()]
        for k, h in enumerate(sizes):
            gjobs.append({"name": f"gen-{k}", "files": train_files["gen"], "deck": field[0]["modal"],
                          "args": {**targs, "hidden": h, "epochs": args.gen_epochs, "batch": 1024},
                          "out": str(mm / f"gen-{k}.npz"), "tests": tests, "threads": workers})
        for frac in [float(x) for x in args.curve.split(",") if x.strip()]:
            gjobs.append({**gjobs[0], "name": f"gen-0-{frac:g}", "fraction": frac, "out": str(mm / f"gen-0-{frac:g}.npz")})
        for job in gjobs:  # one at a time: each holds the whole generalist set in memory
            run_jobs([job], 1, moves)
            checkpoint()
        full = [m for m in moves if m["name"].startswith("gen-") and m.get("fraction", 1.0) == 1.0 and m.get("weights")]
        if full:
            best = max(full, key=lambda m: m.get("val_top1") or 0)
            shutil.copy(best["weights"], mm / "generic.npz")
            moves.append({**best, "name": "generic", "weights": str(mm / "generic.npz"), "copy_of": best["name"]})
            if args.finetune:
                fjobs = [{**j, "name": f"ft-{j['attacker']}", "init": best["weights"],
                          "args": {**targs, "hidden": best["hidden"], "epochs": args.ft_epochs, "lr": args.ft_lr},
                          "out": str(mm / f"ft-{j['attacker']}.npz")} for j in jobs if j["name"].startswith("arch-")]
                run_jobs(fjobs, workers, moves)
    return moves


def run_jobs(jobs: list[dict], workers: int, moves: list[dict]) -> None:
    if not jobs:
        return
    print(f"Training {len(jobs)} move models ({min(workers, len(jobs))} at a time): {[j['name'] for j in jobs]}", flush=True)
    with ProcessPoolExecutor(min(workers, len(jobs)), initializer=die_with_parent) as ex:
        for res in ex.map(train_move_model, jobs):
            moves.append(res)
            brief = {k: res.get(k) for k in ("hidden", "params", "train_decisions", "val_top1", "train_s", "skipped")}
            print(f"  {res['name']}: {json.dumps(brief)} tests {json.dumps(res.get('tests'))[:300]}", flush=True)


def write_index(field: list[dict], moves: list[dict]) -> None:
    """move_models/index.json: which weights file plays each field deck (its own, or the generic model
    for a held-out deck or one whose model was skipped), with the deck's modal list and field share."""
    files = {m["name"]: Path(m["weights"]).name for m in moves if m.get("weights")}
    decks = {}
    for f in field:
        own = files.get(f"ft-{f['attacker']}") or files.get(f"arch-{f['attacker']}")  # fine-tuned first
        decks[str(f["attacker"])] = {"weights": own or files.get("generic"), "own_model": bool(own),
                                     "held_out": f["held_out"], "share": round(f["share"], 4), "modal": f["modal"]}
    path = OUT / "move_models" / "index.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"generic": files.get("generic"), "decks": decks}, indent=1))


def write_report(summary, reads, hands, moves, field) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "opponent_model.json").write_text(json.dumps(
        {"summary": summary, "deck_belief": reads, "hidden_cards": hands, "move_models": moves,
         "field": [{k: v for k, v in f.items() if k != "modal"} for f in field]}, indent=1))
    text = report(summary, reads, hands, moves, field)
    (OUT / "opponent_model.md").write_text(text)
    print(text, flush=True)


if __name__ == "__main__":
    sys.exit(main())
