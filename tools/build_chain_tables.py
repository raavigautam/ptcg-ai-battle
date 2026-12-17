"""v11 step 3b: learn the chain's tables from daily leaderboard games, and score the chain.

docs/strategy/v11.md 4.1, 4.2, 4.6. Reads replay folders written by tools/daily_turns.py (top
players' games, both seats) and learns, on the --train folders only:
  gust_ids / switch_ids   Trainer cards whose play is followed, in the same turn, by the opponent's
                          (gust) or the player's own (switch) Active changing without a knockout
  wall                    per defender card id: the share of the expected damage (printed, after
                          weakness and resistance) it really took, from non-ex and from ex attackers,
                          shrunk toward 1 (walls that work through Abilities show up here)
  heads                   ko / damage (our coming attack) and reply_ko / reply_damage (theirs) on
                          chain.attack_features: logistic and ridge regressions
  rate                    mean prizes per turn (the race's steady rate)
  blend                   win = sigmoid(blend . [1, logit V, race, instant win, instant loss, deck
                          risk]) by logistic regression on who won; V = the value model in --agent
Labels are tools/turn_metrics.py's (game_turns), so the numbers compare with step 1's.

Then it scores the fitted chain on --test (a held-out day: 2026-12-16 for step 1's bar): at each
turn's first decision of its player, chain.predict(obs, player) against what happened: damage MAE,
knockout Brier (and a constant guess), prizes and reply prizes MAE, win Brier / AUC / calibration
per phase next to the value model alone, and the wall table's catch rate (attacks for 0 that the
matrix saw coming).

Railway (card data for the card table). Usage:
  python tools/build_chain_tables.py --train replays/chain-train --test replays/chain-test \\
      [--agent agent] [--out reports/artifacts/chain_tables.json] [--report reports/artifacts/chain_eval.json]
Writes numbers and card ids only (no names).
"""

import argparse
import collections
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import turn_metrics as tm

T_PLAY, T_ATTACK = 7, 13
X_MAIN = 0
MIN_PLAYS, GUST_SHARE = 20, 0.5
WALL_PRIOR = 3.0  # pseudo-observations at ratio 1 in the wall shrinkage
WALL_KEEP = 0.15  # keep a card's wall row only if a factor is this far from 1


def load_chain(agent: str):
    sys.path.insert(0, str(Path(agent).resolve()))
    import chain
    import value_features
    return chain, value_features


# ---------------------------------------------------------------- games

def games(folders: list[str]):
    """Yield (lines, records, views, reply_kos) per game; records are turn_metrics.game_turns'."""
    judge = tm.Judge(None)
    for folder in folders:
        for path in sorted(Path(folder).rglob("*.jsonl.gz")):
            try:
                lines = tm.read_replay(path)
            except (OSError, ValueError, EOFError):
                continue
            g = tm.game_turns(lines, judge, {})
            if not g.get("records") or g.get("first") is None:
                continue
            decisions = [ln for ln in lines if ln.get("event") == "decision" and ln.get("obs")]
            final = next((ln["obs"] for ln in lines if ln.get("event") == "final"), None)
            first_of: dict = {}
            board: dict = {}
            for ln in decisions:
                t = ln["obs"]["current"].get("turn", 0)
                board.setdefault(t, ln["obs"])
                first_of.setdefault((t, ln["player"]), ln["obs"])
            last = max(board) if board else 0
            reply_kos = {}
            for r in g["records"]:
                t, p = r["turn"], r["player"]
                s1 = board.get(t + 1, final if t + 1 > last else None)
                s2 = board.get(t + 2, final if t + 2 > last else None)
                if s1 is not None and s2 is not None:
                    reply_kos[(t, p)] = len(tm.vanished(s1["current"]["players"][p], s2["current"]["players"][p]))
            yield lines, g, first_of, reply_kos


# ---------------------------------------------------------------- gust / switch cards

def card_effects(folders: list[str]) -> dict:
    """card id -> [plays, opponent Active changed, own Active changed] over Trainer plays."""
    out: dict = collections.defaultdict(lambda: [0, 0, 0])
    for lines, g, _, _ in games(folders):
        dec = [ln for ln in lines if ln.get("event") == "decision" and ln.get("obs")]
        for i, ln in enumerate(dec[:-1]):
            o = ln["obs"]
            sel = o["select"]
            if sel.get("context") != X_MAIN or not ln.get("choice"):
                continue
            opt = sel["option"][ln["choice"][0]]
            if opt.get("type") != T_PLAY:
                continue
            p = ln["player"]
            hand = o["current"]["players"][p].get("hand") or []
            idx = opt.get("index")
            if not isinstance(idx, int) or not 0 <= idx < len(hand) or not hand[idx]:
                continue
            cid = hand[idx].get("id")
            # the next main-phase decision of the same player in the same turn
            t = o["current"].get("turn")
            nxt = next((d["obs"] for d in dec[i + 1:] if d["player"] == p and d["obs"]["current"].get("turn") == t
                        and d["obs"]["select"].get("context") == X_MAIN), None)
            if nxt is None:
                continue
            c0, c1 = o["current"]["players"], nxt["current"]["players"]
            rec = out[cid]
            rec[0] += 1
            gone_op = {tm.active_key(c0[1 - p])} & {m.get("serial", (m.get("id"), m.get("maxHp")))
                                                    for m in tm.vanished(c0[1 - p], c1[1 - p])}
            if tm.active_key(c0[1 - p]) != tm.active_key(c1[1 - p]) and not gone_op:
                rec[1] += 1
            if tm.active_key(c0[p]) != tm.active_key(c1[p]) and not tm.vanished(c0[p], c1[p]):
                rec[2] += 1
    return dict(out)


def pick_ids(effects: dict, col: int) -> list[int]:
    return sorted(int(c) for c, r in effects.items() if r[0] >= MIN_PLAYS and r[col] / r[0] >= GUST_SHARE)


# ---------------------------------------------------------------- wall table

def find(pl: dict, m: dict):
    key = m.get("serial")
    for x in tm.mons(pl):
        if (key is not None and x.get("serial") == key) or (key is None and x.get("id") == m.get("id")):
            return x
    return None


def wall_obs(folders: list[str], chain) -> list[tuple]:
    """(defender id, attacker is ex, expected damage, observed share or None if knocked out)."""
    out = []
    for lines, _, _, _ in games(folders):
        dec = [ln for ln in lines if ln.get("event") == "decision" and ln.get("obs")]
        final = next((ln["obs"] for ln in lines if ln.get("event") == "final"), None)
        for i, ln in enumerate(dec):
            o = ln["obs"]
            sel = o["select"]
            if sel.get("context") != X_MAIN or not ln.get("choice"):
                continue
            if sel["option"][ln["choice"][0]].get("type") != T_ATTACK:
                continue
            p = ln["player"]
            pl = o["current"]["players"]
            att = (pl[p].get("active") or [None])[0]
            dfd = (pl[1 - p].get("active") or [None])[0]
            if not att or not dfd:
                continue
            expected = chain.attack_options(att, dfd, [])[0]
            if expected <= 0:
                continue
            t = o["current"].get("turn")
            nxt = next((d["obs"] for d in dec[i + 1:] if d["obs"]["current"].get("turn") != t), final)
            if nxt is None:
                continue
            after = find(nxt["current"]["players"][1 - p], dfd)
            share = None if after is None else max(0, (dfd.get("hp") or 0) - (after.get("hp") or 0)) / expected
            out.append((dfd.get("id"), chain.prize_value(att) >= 2, expected, share))
    return out


def wall_table(obs: list[tuple]) -> dict:
    """defender id -> [factor vs non-ex, factor vs ex, attacks seen]; a knockout counts as share 1."""
    acc: dict = collections.defaultdict(lambda: [[0.0, 0], [0.0, 0]])
    for cid, ex, _, share in obs:
        s = 1.0 if share is None else min(share, 3.0)
        a = acc[cid][int(ex)]
        a[0] += s
        a[1] += 1
    out = {}
    for cid, cls in acc.items():
        f = [(s + WALL_PRIOR) / (n + WALL_PRIOR) for s, n in cls]
        if any(abs(x - 1) >= WALL_KEEP for x in f):
            out[str(cid)] = [round(f[0], 3), round(f[1], 3), cls[0][1] + cls[1][1]]
    return out


# ---------------------------------------------------------------- fitting

def fit_logistic(X, y, l2: float = 1e-2, iters: int = 50) -> np.ndarray:
    """L2-regularised logistic regression by Newton steps (no bias penalty: column 0 is the bias)."""
    X, y = np.asarray(X, float), np.asarray(y, float)
    w = np.zeros(X.shape[1])
    reg = np.full(X.shape[1], l2 * len(y))
    reg[0] = 0.0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30)))
        g = X.T @ (p - y) + reg * w
        H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(reg + 1e-9)
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-7:
            break
    return w


def fit_ridge(X, y, l2: float = 1e-2) -> np.ndarray:
    X, y = np.asarray(X, float), np.asarray(y, float)
    reg = np.full(X.shape[1], l2 * len(y))
    reg[0] = 0.0
    return np.linalg.solve(X.T @ X + np.diag(reg + 1e-9), X.T @ y)


def rows(folders: list[str], chain, with_value: bool, predict: bool = False):
    """Per turn: attack features ours / theirs, race facts, labels, (with_value) the value model's V
    and (predict) the chain's prediction. Observations aren't kept (a day of them is gigabytes)."""
    out = []
    for _, g, first_of, reply_kos in games(folders):
        for r in g["records"]:
            t, p = r["turn"], r["player"]
            o = first_of.get((t, p))
            if o is None or "reply_prizes" not in r or g.get("winner") not in (0, 1):
                continue
            x, xi = chain.attack_features(o, p, "ours", owner_turn=True)
            y, yi = chain.attack_features(o, p, "theirs", owner_turn=False)
            out.append({"p": p, "turn": t, "x": x, "y": y, "xp": xi["ko_prizes"], "yp": yi["ko_prizes"],
                        "facts": chain.race_facts(o, p), "damage": r["damage"], "ko": int(r["kos"] > 0),
                        "prizes": r["prizes_taken"], "reply_prizes": r["reply_prizes"],
                        "reply_damage": r.get("reply_damage", 0), "reply_ko": int(reply_kos.get((t, p), 0) > 0),
                        "won": int(g["winner"] == p),
                        "v": chain.direct_value(o, p) if with_value else None,
                        "pred": chain.predict(o, p) if predict else None})
    return out


def fit(train: list[str], chain) -> tuple[dict, dict]:
    chain.set_tables({})
    effects = card_effects(train)
    gust, switch = pick_ids(effects, 1), pick_ids(effects, 2)
    wall = wall_table(wall_obs(train, chain))
    chain.set_tables({"gust_ids": gust, "switch_ids": switch, "wall": wall})
    data = rows(train, chain, with_value=True)
    X = [d["x"] for d in data]
    Y = [d["y"] for d in data]
    heads = {"ko": fit_logistic(X, [d["ko"] for d in data]).tolist(),
             "damage": fit_ridge(X, [d["damage"] for d in data]).tolist(),
             "reply_ko": fit_logistic(Y, [d["reply_ko"] for d in data]).tolist(),
             "reply_damage": fit_ridge(Y, [d["reply_damage"] for d in data]).tolist()}
    rate = float(np.mean([d["prizes"] for d in data]))
    tables = {"version": 1, "features": chain.FEATURES, "gust_ids": gust, "switch_ids": switch, "wall": wall,
              "heads": heads, "rate": rate}
    chain.set_tables(tables)
    B, Bn, won = [], [], []
    for d in data:
        att = chain.apply_heads(d["x"], d["xp"], d["y"], d["yp"])
        race = chain.race_layer(None, d["p"], att, d["facts"])
        Bn.append(chain.blend_inputs(None, race))
        if d["v"] is not None:
            B.append(chain.blend_inputs(d["v"], race))
            won.append(d["won"])
    tables["blend_no_value"] = fit_logistic(Bn, [d["won"] for d in data]).tolist()
    if B:
        tables["blend"] = fit_logistic(B, won).tolist()
    tables = {k: (round_all(v) if k in ("heads", "blend", "blend_no_value") else v) for k, v in tables.items()}
    chain.set_tables(tables)
    info = {"train_turns": len(data), "with_value": len(B), "gust_ids": len(gust), "switch_ids": len(switch),
            "wall_cards": len(wall), "trainer_cards_seen": len(effects), "rate": round(rate, 3)}
    return tables, info


def round_all(v):
    if isinstance(v, dict):
        return {k: round_all(x) for k, x in v.items()}
    if isinstance(v, list):
        return [round_all(x) for x in v]
    return round(float(v), 5)


# ---------------------------------------------------------------- scoring

def mean(xs) -> float | None:
    xs = list(xs)
    return round(sum(xs) / len(xs), 4) if xs else None


def score(test: list[str], chain) -> dict:
    data = rows(test, chain, with_value=True, predict=True)
    preds = [d["pred"] for d in data]
    n = len(data)
    if not n:
        return {"turns": 0}
    base_ko = sum(d["ko"] for d in data) / n
    out = {"turns": n, "games_turn_mean_damage": mean(d["damage"] for d in data),
           "damage_mae": mean(abs(p["damage"] - d["damage"]) for p, d in zip(preds, data, strict=True)),
           "damage_mae_constant": mean(abs(d["damage"] - out_mean(data, "damage")) for d in data),
           "ko_brier": mean((p["ko"] - d["ko"]) ** 2 for p, d in zip(preds, data, strict=True)),
           "ko_brier_constant": mean((base_ko - d["ko"]) ** 2 for d in data),
           "prizes_mae": mean(abs(p["prizes"] - d["prizes"]) for p, d in zip(preds, data, strict=True)),
           "reply_prizes_mae": mean(abs(p["reply_prizes"] - d["reply_prizes"]) for p, d in zip(preds, data, strict=True)),
           "errors": sum(1 for p in preds if "error" in p)}
    pairs = [(p["win"], d["won"]) for p, d in zip(preds, data, strict=True)]
    vpairs = [(d["v"], d["won"]) for d in data if d["v"] is not None]
    out["win"] = {"brier": mean((w - y) ** 2 for w, y in pairs), "auc": tm.auc([w for w, _ in pairs], [y for _, y in pairs]),
                  "calibration": tm.calibration(pairs)}
    out["value_alone"] = {"brier": mean((w - y) ** 2 for w, y in vpairs),
                          "auc": tm.auc([w for w, _ in vpairs], [y for _, y in vpairs])}
    out["win_by_phase"] = {}
    for lo, hi, name in tm.PHASES:
        sel = [(p["win"], d["won"], d["v"]) for p, d in zip(preds, data, strict=True) if lo <= d["turn"] <= hi]
        if sel:
            out["win_by_phase"][name] = {"n": len(sel), "chain_auc": tm.auc([a for a, _, _ in sel], [b for _, b, _ in sel]),
                                         "value_auc": tm.auc([c for _, _, c in sel if c is not None],
                                                             [b for _, b, c in sel if c is not None])}
    # walls: attacks that did 0 to a target the printed numbers said they'd hurt
    w = wall_obs(test, chain)
    zero = [x for x in w if x[3] is not None and x[3] == 0]
    chain_saw = 0
    for cid, ex, _, _ in zero:
        row = chain.tables()["_wall"].get(cid)
        chain_saw += bool(row and row[int(ex)] < 0.5)
    out["walls"] = {"attacks": len(w), "attacks_for_0": len(zero), "foreseen_by_wall_table": chain_saw}
    return out


def out_mean(data, key):
    return sum(d[key] for d in data) / len(data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", nargs="+", required=True)
    ap.add_argument("--test", nargs="*", default=[])
    ap.add_argument("--agent", default=str(ROOT / "agent"), help="folder with chain.py, value model, card table")
    ap.add_argument("--out", default="reports/artifacts/chain_tables.json")
    ap.add_argument("--report", default="reports/artifacts/chain_eval.json")
    a = ap.parse_args()
    chain, vf = load_chain(a.agent)
    if not vf.has_table():
        print("no card_table.json in", a.agent, "(python tools/build_card_table.py first)")
        return 1
    tables, info = fit(a.train, chain)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(tables, indent=1))
    print("CHAIN_TABLES", json.dumps(info))
    report = {"fit": info, "blend": dict(zip(chain.BLEND_NAMES, tables.get("blend", []), strict=False)),
              "heads": tables["heads"]}
    if a.test:
        report["test"] = score(a.test, chain)
        t = report["test"]
        print("CHAIN_EVAL", json.dumps({k: t.get(k) for k in ("turns", "damage_mae", "damage_mae_constant", "ko_brier",
                                                              "ko_brier_constant", "prizes_mae", "reply_prizes_mae",
                                                              "errors")}))
        print("CHAIN_WIN", json.dumps({"chain": t.get("win", {}).get("auc"), "value": t.get("value_alone", {}).get("auc"),
                                       "by_phase": t.get("win_by_phase")}))
        print("CHAIN_WALLS", json.dumps(t.get("walls")))
        bar = t.get("ko_brier") is not None and t["ko_brier"] < 0.220 and t["damage_mae"] < 51
        print(f"STEP1_BAR ko_brier<0.220 and damage_mae<51: {'PASS' if bar else 'FAIL'}")
    Path(a.report).parent.mkdir(parents=True, exist_ok=True)
    Path(a.report).write_text(json.dumps(report, indent=1, default=lambda x: None if isinstance(x, float) and math.isnan(x) else x))
    return 0


if __name__ == "__main__":
    sys.exit(main())
