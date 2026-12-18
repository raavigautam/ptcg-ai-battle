"""v11 step 1: per-turn measurement of our agents' games (docs/strategy/v11.md, section 6).

Reads run_matches.py replays (no engine needed) and labels every turn of every game with what
happened, and with what the agent predicted where it predicted anything:

- Attack: damage dealt to the opponent's Pokémon this turn (damage counters added, plus the
  remaining HP of each Pokémon knocked out), knockouts, attacking for 0.
- Prizes: prizes each side took this turn and in the opponent's reply (2-turn prize difference).
- Race / win chance: a judge value model's P(win) for the turn's player at the start of the turn
  and at the start of their next turn (after the reply): turn gain. Calibration and AUC of the
  judge per phase. The agent's own search prediction for the same point (the chosen candidate's
  mean leaf score: the 2-ply search's leaf is the start of our next turn) against the judge's
  value of what actually happened, where the agent searched.
- Non-prize endings: how games ended; turns that end with our bench empty or our deck low.
- Loop links (section 6, "The complete loop"): deck read by turn 2 / 4 / end of game (the
  agent's own deck-prior guess vs the true list), their reply (the agent's opponent model,
  generic_choice, vs the opponent's actual main-phase pick), turn -> attack (attack available but
  not used; energy, evolution or a Supporter left at the end of the turn), intuition calls (gust
  with no attack, switching the Active and not attacking this turn or next), match (game 2-3 vs
  game 1, going first), observe -> measure (share of turns with each prediction logged).
- Turn regret and the chain's simulated predictions come from tools/turn_regret.py (engine
  needed, Railway) and are joined here with --regret.

Every count is a diagnostic, not a verdict: a pattern in losses is a lead until a switch-off test
says otherwise (lessons learned, 2026-12-16).

Usage:
  python tools/turn_metrics.py replays/<run> [replays/<run2> ...] \\
      [--value-agent agents/v8] [--card-table agent/card_table.json] [--regret logs/turn_regret/*.jsonl]
      [--out logs/turn_metrics] [--json reports/artifacts/turn_metrics.json]

--value-agent is the folder whose value model judges every position (default: none, so no win
chance; on Railway pass a folder with value_weights.npz and card_table.json). Use one judge for
every agent being compared. The agent's own prior and opponent model come from the A agent's
folder named in each replay (its deck_prior.json and search_core.py); --core overrides it.
"""

import argparse
import collections
import gzip
import importlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAY, ATTACH, EVOLVE, ABILITY, RETREAT, ATTACK, END = 7, 8, 9, 10, 12, 13, 14
T_YES = 1
X_MAIN, X_IS_FIRST = 0, 41
END_REASON = {1: "prizes", 2: "deck out", 3: "no Pokémon in play", 4: "card effect"}
LOW_DECK = 5
PHASES = ((1, 6, "turns 1-6"), (7, 12, "turns 7-12"), (13, 999, "turns 13+"))
VALUE_SCALE = 1000.0  # search_core: a leaf scores (V - 0.5) * 2 * VALUE_SCALE
FILE_RE = re.compile(r"(?:m|e)(\d+)_g(\d+)")  # run_matches m0003_g1_aseat0, daily_turns e<episode>_g1
CHAIN_KEYS = ("damage", "ko", "prizes", "reply_prizes", "win")  # an agent's own prediction (LAST_PREDICTION)


# ---------------------------------------------------------------- replay reading

def _valid_choice(ln: dict) -> bool:
    """A decision line whose choice is a list of option indices in range (some daily-data actions are not)."""
    if ln.get("event") != "decision":
        return True
    ch, opts = ln.get("choice"), ((ln.get("obs") or {}).get("select") or {}).get("option") or []
    return isinstance(ch, list) and all(isinstance(i, int) and 0 <= i < len(opts) for i in ch)


def read_replay(path: Path) -> list[dict]:
    """A replay's lines, without decision lines whose recorded choice isn't a valid list of option indices."""
    with gzip.open(path, "rt") as fh:
        return [ln for ln in (json.loads(x) for x in fh if x.strip()) if _valid_choice(ln)]


def mons(pl: dict) -> list[dict]:
    return [m for m in [*(pl.get("active") or []), *(pl.get("bench") or [])] if m]


def counters(pl: dict) -> int:
    """Damage on a player's Pokémon in play (max HP - HP, summed)."""
    return sum(max(0, (m.get("maxHp") or 0) - (m.get("hp") or 0)) for m in mons(pl))


def lineage(m: dict) -> set:
    return {m.get("id"), *(c.get("id") for c in m.get("preEvolution") or [] if c)}


def vanished(before: dict, after: dict) -> list[dict]:
    """Pokémon of a player in play in `before` and no longer in play in `after` (knocked out, or
    rarely returned to hand or deck). Matched by `serial` when the engine gives one, else by card
    id, where an evolved Pokémon still carries its earlier card in preEvolution."""
    b, a = mons(before), mons(after)
    if b and all("serial" in m for m in b + a):
        left = {m["serial"] for m in a}
        return [m for m in b if m["serial"] not in left]
    pool = [lineage(m) for m in a]
    gone = []
    for m in b:
        hit = next((i for i, lin in enumerate(pool) if m.get("id") in lin), None)
        if hit is None:
            gone.append(m)
        else:
            pool.pop(hit)
    return gone


def damage_dealt(before: dict, after: dict) -> int:
    """Damage done to one player's side between two boards: counters added on the Pokémon still in
    play plus the remaining HP of each one that left play. Healing lowers it; never below 0."""
    gone = vanished(before, after)
    return max(0, counters(after) - counters(before) + sum(m.get("maxHp") or 0 for m in gone))


def active_key(pl: dict):
    act = [m for m in pl.get("active") or [] if m]
    if not act:
        return None
    m = act[0]
    return m.get("serial", (m.get("id"), m.get("maxHp")))


def prizes(pl: dict) -> int:
    return len(pl.get("prize") or [])


def owner(turn: int, first: int) -> int:
    """Turn 1 is the first player's; turns alternate."""
    return first if turn % 2 == 1 else 1 - first


def end_reason(lines: list[dict]) -> str | None:
    for ln in lines:
        if ln.get("event") == "final":
            for lg in (ln.get("obs") or {}).get("logs") or []:
                if lg.get("type") == 23:
                    return END_REASON.get(lg.get("reason"), str(lg.get("reason")))
    return None


# ---------------------------------------------------------------- helpers loaded from agent folders

_modules: dict = {}


def load_from(folder: str | Path, name: str):
    """Import module `name` from an agent folder, one copy per folder (agents ship their own)."""
    folder = str(Path(folder).resolve())
    key = (folder, name)
    if key in _modules:
        return _modules[key]
    own = {p.stem for p in Path(folder).glob("*.py")} - {"main"}
    saved = {m: sys.modules.pop(m) for m in list(sys.modules) if m in own}
    sys.path.insert(0, folder)
    try:
        mod = importlib.import_module(name)
    except Exception:  # noqa: BLE001 - a missing helper only drops the metrics that need it
        mod = None
    finally:
        sys.path.remove(folder)
        for m in own:
            sys.modules.pop(m, None)
        sys.modules.update(saved)
    _modules[key] = mod
    return mod


class Judge:
    """One value model scores every position (the same judge for every agent compared)."""

    def __init__(self, folder: str | None):
        self.model = None
        self.error = None
        if folder:
            vm = load_from(folder, "value_model")
            if vm is None:
                self.error = "value_model not importable"
            else:
                try:
                    self.model = vm.get()
                except Exception as e:  # noqa: BLE001
                    self.error = f"{type(e).__name__}: {e}"
                if self.model is None and not self.error:
                    self.error = "no weights or no card_table.json next to them"

    def value(self, obs: dict | None, me: int) -> float | None:
        if self.model is None or obs is None:
            return None
        res = obs["current"].get("result", -1)
        if res is not None and res >= 0:
            return 0.5 if res == 2 else float(res == me)
        try:
            return self.model.value(obs, me)
        except Exception:  # noqa: BLE001
            return None


def load_table(path: str | None) -> dict:
    if not path or not Path(path).exists():
        return {}
    raw = json.loads(Path(path).read_text())
    return {int(k): v for k, v in raw.get("cards", {}).items()}


# ---------------------------------------------------------------- one game -> turn records

def hand_kind(obs: dict, opt: dict, table: dict):
    """(kind, stage, trainer) of the hand card an option plays, from the card table, or None."""
    me = obs["current"]["yourIndex"]
    hand = obs["current"]["players"][me].get("hand") or []
    i = opt.get("index")
    if opt.get("area", 2) != 2 or i is None or i >= len(hand) or not hand[i]:
        return None
    row = table.get(hand[i].get("id"))
    return (row[0], row[3], row[14]) if row else None


def end_tags(obs: dict, chosen_type: int, table: dict) -> list[str]:
    """What was left unused when the turn ended (choosing END, or attacking)."""
    cur, sel = obs["current"], obs["select"]
    types = {o.get("type") for o in sel["option"]}
    tags = []
    if chosen_type == END and ATTACK in types:
        tags.append("attack available, not used")
    if not cur.get("energyAttached") and ATTACH in types:
        tags.append("attach available, not used")
    if EVOLVE in types:
        tags.append("evolution available, not used")
    if table:
        kinds = [hand_kind(obs, o, table) for o in sel["option"] if o.get("type") == PLAY]
        me = cur["players"][cur["yourIndex"]]
        if not cur.get("supporterPlayed") and any(k and k[0] == 1 and k[2] == 2 for k in kinds):
            tags.append("Supporter available, not played")
        if len(me.get("bench") or []) < (me.get("benchMax") or 5) and any(k and k[0] == 0 and k[1] == 0 for k in kinds):
            tags.append("bench room with a Basic in hand")
    return tags


def predicted_value(search: dict | None) -> float | None:
    """The search's prediction of P(win) at the start of our next turn for the move it chose."""
    if not search or not search.get("means"):
        return None
    chosen = search.get("chosen")
    v = search["means"].get(str(chosen))
    if v is None:
        return None
    return min(1.0, max(0.0, v / (2 * VALUE_SCALE) + 0.5))


def game_turns(lines: list[dict], judge: Judge, table: dict, opp_model=None) -> dict:
    """Per-turn records for both seats of one game, plus game facts."""
    start = next((ln for ln in lines if ln.get("event") == "start"), {})
    result = next((ln for ln in lines if ln.get("event") == "result"), {})
    final = next((ln["obs"] for ln in lines if ln.get("event") == "final"), None)
    decisions = [ln for ln in lines if ln.get("event") == "decision" and ln.get("obs")]
    first = None
    by_turn: dict = collections.defaultdict(list)
    for ln in decisions:
        cur = ln["obs"]["current"]
        if first is None and cur.get("turn", 0) >= 1 and cur.get("firstPlayer") is not None:
            first = cur["firstPlayer"]
        by_turn[cur.get("turn", 0)].append(ln)
    game = {"winner": result.get("winner"), "a_seat": result.get("a_seat"), "agents": result.get("agents"),
            "decks": start.get("decks"), "end": end_reason(lines), "first": first,
            "turns": (final or {}).get("current", {}).get("turn"), "go_first": {}}
    for ln in decisions:  # who chose to go first (IS_FIRST), and what
        sel = ln["obs"]["select"]
        if sel.get("context") == X_IS_FIRST and ln.get("choice"):
            o = sel["option"][ln["choice"][0]]
            game["go_first"][ln["player"]] = o.get("type") == T_YES
    if first is None:
        game["records"] = []
        return game
    turns = sorted(t for t in by_turn if t >= 1)
    last = max(turns) if turns else 0

    def board(t):
        """Any observation at the start of turn t (the final board after the last turn)."""
        if t in by_turn:
            return by_turn[t][0]["obs"]
        return final if t > last else None

    def view(t, p):
        """Player p's first observation in turn t (their own view, hand included)."""
        for ln in by_turn.get(t, []):
            if ln["player"] == p:
                return ln["obs"]
        return final if t > last and final is not None else None

    records = []
    for t in turns:
        p = owner(t, first)
        o = 1 - p
        s0, s1, s2 = board(t), board(t + 1), board(t + 2)
        if s0 is None or s1 is None:
            continue
        pl0, pl1 = s0["current"]["players"], s1["current"]["players"]
        rec = {"turn": t, "player": p, "prizes_taken": prizes(pl0[p]) - prizes(pl1[p]),
               "prizes_lost": prizes(pl0[o]) - prizes(pl1[o]),
               "damage": damage_dealt(pl0[o], pl1[o]), "kos": len(vanished(pl0[o], pl1[o])),
               "own_kos": len(vanished(pl0[p], pl1[p]))}
        if s2 is not None:
            pl2 = s2["current"]["players"]
            rec["reply_prizes"] = prizes(pl1[o]) - prizes(pl2[o])
            rec["reply_damage"] = damage_dealt(pl1[p], pl2[p])
            rec["prize_diff_2"] = rec["prizes_taken"] - rec["reply_prizes"]
        mine = [ln for ln in by_turn[t] if ln["player"] == p]
        main = [ln for ln in mine if ln["obs"]["select"].get("context") == X_MAIN and ln.get("choice")]
        picked = collections.Counter(ln["obs"]["select"]["option"][ln["choice"][0]].get("type") for ln in main)
        rec.update(decisions=len(mine), attacked=picked[ATTACK] > 0, retreated=picked[RETREAT] > 0,
                   abilities=picked[ABILITY], plays=picked[PLAY], evolves=picked[EVOLVE], attaches=picked[ATTACH])
        rec["attack_for_0"] = rec["attacked"] and rec["damage"] == 0 and rec["prizes_taken"] == 0
        if main:
            end = main[-1]
            ct = end["obs"]["select"]["option"][end["choice"][0]].get("type")
            if ct in (END, ATTACK):
                rec["end_tags"] = end_tags(end["obs"], ct, table)
        if mine:  # Active changes inside our turn (no knockout): gust, retreat or switch
            c0, c1 = mine[0]["obs"]["current"]["players"], mine[-1]["obs"]["current"]["players"]
            opp_gone = {m.get("serial", m.get("id")) for m in vanished(c0[o], c1[o])}
            gusted = (active_key(c0[o]) != active_key(c1[o]) and active_key(c0[o]) is not None
                      and active_key(c0[o]) not in opp_gone and rec["kos"] == 0)
            rec["gust_no_attack"] = gusted and not rec["attacked"]
            rec["switched"] = (active_key(c0[p]) != active_key(c1[p]) and not vanished(c0[p], c1[p]))
        after = pl1[p]
        rec["bench_empty_end"] = not [m for m in after.get("bench") or [] if m]
        rec["deck_low_end"] = (after.get("deckCount") or 0) <= LOW_DECK
        searched = [ln for ln in mine if ln.get("search")]
        rec["searched"] = len(searched)
        rec["overrides"] = sum(1 for ln in searched if ln["search"].get("chosen") != ln["search"].get("base"))
        rec["pred_value"] = predicted_value(searched[-1]["search"]) if searched else None
        own = [ln["pred"] for ln in mine if isinstance(ln.get("pred"), dict)]
        if own:  # the agent's own chain prediction for this turn, made at its first decision (v11 agent)
            rec["agent_pred"] = {k: own[0][k] for k in CHAIN_KEYS if isinstance(own[0].get(k), (int, float))}
        v0, v2 = judge.value(view(t, p), p), judge.value(view(t + 2, p), p)
        rec["v_start"], rec["v_after_reply"] = v0, v2
        rec["turn_gain"] = None if v0 is None or v2 is None else v2 - v0
        if opp_model is not None:  # the agent's opponent model on the opponent's main-phase picks
            hits = tot = 0
            for ln in by_turn.get(t, []):
                sel = ln["obs"]["select"]
                if ln["player"] != p or sel.get("context") != X_MAIN or sel.get("maxCount") != 1 or not ln.get("choice"):
                    continue
                try:
                    guess = opp_model(ln["obs"])
                except Exception:  # noqa: BLE001, S112 - a model error just skips the pick
                    continue
                tot += 1
                hits += guess[:1] == ln["choice"][:1]
            rec["model_hits"], rec["model_picks"] = hits, tot
        records.append(rec)
    # switching the Active and not attacking this turn or next own turn
    by_key = {(r["player"], r["turn"]): r for r in records}
    for r in records:
        nxt = by_key.get((r["player"], r["turn"] + 2))
        r["switch_dead"] = bool(r.get("switched")) and not r["attacked"] and not (nxt and nxt["attacked"])
    game["records"] = records
    return game


# ---------------------------------------------------------------- deck read (the agent's prior)

def deck_read(lines: list[dict], seat: int, prior: list[list[int]], core, carried: dict) -> dict:
    """The agent's deck guess (search_core.opponent_deck's top choice: the prior deck sharing most
    cards with what it has seen; seen cards carry over a match's games) against the true list.
    Returns, at turns 2 and 4 and the end of the game: whether the guess is the prior deck
    closest to the truth, and the share of the true 60 cards the guess holds."""
    start = next((ln for ln in lines if ln.get("event") == "start"), {})
    decks = start.get("decks")
    if not decks or core is None:
        return {}
    truth = collections.Counter(decks[1 - seat])
    best = max(range(len(prior)), key=lambda i: core.overlap(truth, prior[i])) if prior else None
    seen = carried
    out = {}

    def score():
        if not prior:
            return None
        scored = sorted(((core.overlap(seen, d), i) for i, d in enumerate(prior)), reverse=True)
        if not scored or scored[0][0] == 0:
            guess = collections.Counter(seen) + collections.Counter(decks[seat])  # step 0 filler
            right = False
        else:
            guess = collections.Counter(prior[scored[0][1]])
            right = scored[0][1] == best
        share = sum(min(n, guess[c]) for c, n in truth.items()) / 60
        return {"right": right, "share": round(share, 3)}

    marks = [2, 4]
    for ln in lines:
        if ln.get("event") != "decision" or ln.get("player") != seat or not ln.get("obs"):
            continue
        cur = ln["obs"]["current"]
        while marks and cur.get("turn", 0) > marks[0]:
            out[f"turn{marks.pop(0)}"] = score()
        for c, n in core.seen_counts(cur, 1 - seat, seat).items():
            seen[c] = max(seen.get(c, 0), n)
    for m in marks:
        out[f"turn{m}"] = score()
    out["end"] = score()
    return out


# ---------------------------------------------------------------- statistics

def auc(scores: list[float], labels: list[int]) -> float | None:
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return None
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):  # average ranks over ties
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    rpos = sum(r for r, y in zip(ranks, labels) if y)
    return (rpos - pos * (pos + 1) / 2) / (pos * neg)


def calibration(pairs: list[tuple[float, int]], bins: int = 5) -> list[dict]:
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [(v, y) for v, y in pairs if lo <= v < hi or (b == bins - 1 and v == 1.0)]
        if sel:
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": len(sel), "mean_pred": round(sum(v for v, _ in sel) / len(sel), 3),
                        "won": round(sum(y for _, y in sel) / len(sel), 3)})
    return out


def mean(xs) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def rate(xs) -> float | None:
    xs = list(xs)
    return sum(1 for x in xs if x) / len(xs) if xs else None


# ---------------------------------------------------------------- report

def seats(g: dict) -> list[int]:
    """The seats measured: the agent under test (A), or both for daily top-player games."""
    return [g["a_seat"]] if g.get("a_seat") is not None else [0, 1]


def label(g: dict) -> str:
    a, agents = g.get("a_seat"), g.get("agents") or []
    if a is not None and a < len(agents):
        return agents[a]
    return agents[0] if agents else "unknown"


def summarize(games: list[dict], regret: dict) -> dict:
    """Per-agent summary of the measured seats' turns: A, the agent under test in run_matches
    replays, or both seats of daily top-player games (label daily-top)."""
    out = {}
    by_agent = collections.defaultdict(list)
    for g in games:
        if g.get("agents"):
            by_agent[label(g)].append(g)
    for agent, gs in sorted(by_agent.items()):
        s: dict = {"games": len(gs), "both_seats": all(g.get("a_seat") is None for g in gs)}
        a_turns, labelled = [], []
        seat_games = [(g, p) for g in gs for p in seats(g) if g["winner"] in (0, 1, 2)]
        for g in gs:
            for r in g["records"]:
                if r["player"] not in seats(g):
                    continue
                won = g["winner"] == r["player"]
                lost_by = g["end"] if g["winner"] in (0, 1) and not won else None
                r = {**r, "won": won, "file": g["file"], "lost_by": lost_by}
                rg = regret.get((g["file"], r["turn"]))
                if rg:
                    r.update(rg)
                a_turns.append(r)
                if r.get("v_start") is not None:
                    labelled.append((r["v_start"], int(won), r["turn"]))
        wins = [(g, p) for g, p in seat_games if g["winner"] == p]
        s["game_win_rate"] = round(len(wins) / max(len(seat_games), 1), 4)
        s["turns"] = len(a_turns)
        groups = {"all": a_turns, "won": [r for r in a_turns if r["won"]], "lost": [r for r in a_turns if not r["won"]]}
        attack = {}
        for name, rs in groups.items():
            attack[name] = {
                "turns": len(rs),
                "attacked": rate(r["attacked"] for r in rs),
                "damage_mean": mean(r["damage"] for r in rs),
                "ko_turns": rate(r["kos"] > 0 for r in rs),
                "attack_for_0": rate(r["attack_for_0"] for r in rs),
                "prizes_per_turn": mean(r["prizes_taken"] for r in rs),
                "reply_prizes_per_turn": mean(r.get("reply_prizes") for r in rs),
                "prize_diff_2": mean(r.get("prize_diff_2") for r in rs),
            }
        s["attack_prizes"] = attack
        tags = collections.Counter(t for r in a_turns for t in r.get("end_tags") or [])
        s["turn_to_attack"] = {name: {t: round(c / max(len(rs), 1), 4) for t, c in collections.Counter(
            t for r in rs for t in r.get("end_tags") or []).most_common()} for name, rs in groups.items()}
        s["turn_to_attack"]["counts_all"] = dict(tags.most_common())
        s["intuition"] = {name: {k: rate(r.get(k) for r in rs) for k in
                                 ("gust_no_attack", "switch_dead", "bench_empty_end", "deck_low_end")}
                          for name, rs in groups.items()}
        ends = collections.Counter(g["end"] for g, p in seat_games if g["winner"] in (0, 1) and g["winner"] != p)
        s["non_prize"] = {"losses_by": dict(ends.most_common()),
                          "wins_by": dict(collections.Counter(g["end"] for g, _ in wins).most_common())}
        # do the risk flags foresee the non-prize losses? P(lose that way | flag) vs P(lose that way | no flag)
        for flag, mode in (("bench_empty_end", "no Pokémon in play"), ("deck_low_end", "deck out")):
            on = [r for r in a_turns if r.get(flag)]
            off = [r for r in a_turns if not r.get(flag)]
            s["non_prize"][flag] = {"turns": len(on), "lost_that_way": rate(r["lost_by"] == mode for r in on),
                                    "base_rate": rate(r["lost_by"] == mode for r in off)}
        # win chance: calibration, AUC per phase; turn gain; the search's prediction vs the judge
        race = {}
        for lo, hi, name in ((0, 999, "all"), *PHASES):
            sel = [(v, y) for v, y, t in labelled if lo <= t <= hi]
            race[name] = {"n": len(sel), "auc": None if not sel else auc([v for v, _ in sel], [y for _, y in sel])}
        race["calibration"] = calibration([(v, y) for v, y, _ in labelled])
        race["turn_gain_mean"] = {name: mean(r.get("turn_gain") for r in rs) for name, rs in groups.items()}
        pred = [(r["pred_value"], r["v_after_reply"]) for r in a_turns
                if r.get("pred_value") is not None and r.get("v_after_reply") is not None]
        race["search_pred_vs_judge"] = {"n": len(pred), "mae": mean(abs(p - v) for p, v in pred),
                                        "bias": mean(p - v for p, v in pred)}
        s["race"] = race
        # biggest losing turns: lowest turn gain in lost games
        worst = sorted((r for r in groups["lost"] if r.get("turn_gain") is not None), key=lambda r: r["turn_gain"])[:10]
        s["worst_turns"] = [{"file": r["file"], "turn": r["turn"], "gain": round(r["turn_gain"], 3),
                             "attacked": r["attacked"], "tags": r.get("end_tags"), "regret": r.get("regret")} for r in worst]
        # regret and chain predictions (tools/turn_regret.py)
        rg = [r for r in a_turns if r.get("regret") is not None]
        if rg:
            s["choose"] = {"turns_probed": len(rg), "regret_mean": mean(r["regret"] for r in rg),
                           "regret_lost": mean(r["regret"] for r in rg if not r["won"]),
                           "regret_won": mean(r["regret"] for r in rg if r["won"]),
                           "share_regret_over_5pct": rate(r["regret"] > 0.05 for r in rg)}
            ch = [r for r in rg if r.get("pred_damage") is not None]
            s["chain"] = {
                "n": len(ch),
                "damage_mae": mean(abs(r["pred_damage"] - r["damage"]) for r in ch),
                "ko_brier": mean((r["pred_ko"] - (r["kos"] > 0)) ** 2 for r in ch),
                "prizes_mae": mean(abs(r["pred_prizes"] - r["prizes_taken"]) for r in ch),
                "reply_prizes_mae": mean(abs(r["pred_reply_prizes"] - r["reply_prizes"]) for r in ch
                                         if r.get("reply_prizes") is not None),
                "value_mae": mean(abs(r["pred_v"] - r["v_after_reply"]) for r in ch if r.get("v_after_reply") is not None),
            }
        # their reply: the agent's opponent model on the opponent's main-phase picks
        opp = [(r["model_hits"], r["model_picks"]) for g in gs for r in g["records"]
               if r["player"] not in seats(g) and r.get("model_picks")]
        if opp:
            s["their_reply_top1"] = round(sum(h for h, _ in opp) / max(sum(n for _, n in opp), 1), 4)
        reads = [g["deck_read"] for g in gs if g.get("deck_read")]
        if reads:
            s["deck_read"] = {k: {"right": rate(r[k]["right"] for r in reads if r.get(k)),
                                  "share": mean(r[k]["share"] for r in reads if r.get(k))}
                              for k in ("turn2", "turn4", "end")}
        # match: game 2-3 vs game 1; going first
        by_game = collections.defaultdict(list)
        for g, p in seat_games:
            by_game[g.get("game_no", 0)].append(g["winner"] == p)
        s["match"] = {f"game{k + 1}_win_rate": round(rate(v), 4) for k, v in sorted(by_game.items())}
        known = [(g, p) for g, p in seat_games if g.get("first") is not None]
        s["match"]["first_win_rate"] = rate(g["winner"] == p for g, p in known if g["first"] == p)
        s["match"]["second_win_rate"] = rate(g["winner"] == p for g, p in known if g["first"] != p)
        s["match"]["chose_first"] = rate(g["go_first"][p] for g, p in seat_games if p in g["go_first"])
        # the agent's own chain (v11: LAST_PREDICTION logged by run_matches) against what happened
        own = [r for r in a_turns if r.get("agent_pred")]
        if own:
            def err(key, actual, own=own):
                xs = [(r["agent_pred"][key], actual(r)) for r in own if key in r["agent_pred"] and actual(r) is not None]
                return {"n": len(xs), "mae": mean(abs(p - y) for p, y in xs), "bias": mean(p - y for p, y in xs)}
            s["agent_chain"] = {"damage": err("damage", lambda r: r["damage"]),
                                "ko (Brier)": err("ko", lambda r: float(r["kos"] > 0)),
                                "prizes": err("prizes", lambda r: r["prizes_taken"]),
                                "reply_prizes": err("reply_prizes", lambda r: r.get("reply_prizes")),
                                "win vs result": err("win", lambda r: float(r["won"])),
                                "win vs judge after reply": err("win", lambda r: r.get("v_after_reply"))}
            ko = s["agent_chain"]["ko (Brier)"]
            ko["brier"] = mean((r["agent_pred"]["ko"] - (r["kos"] > 0)) ** 2 for r in own if "ko" in r["agent_pred"])
        # observe -> measure: share of A's turns with each layer's prediction logged
        n = max(len(a_turns), 1)
        s["coverage"] = {"outcomes": 1.0,
                         "win_chance_pred (agent search)": round(sum(r.get("pred_value") is not None for r in a_turns) / n, 4),
                         "agent_chain_pred (own)": round(len(own) / n, 4),
                         "chain_pred (turn_regret probe)": round(sum(r.get("pred_damage") is not None for r in a_turns) / n, 4),
                         "judge_value": round(sum(r.get("v_start") is not None for r in a_turns) / n, 4)}
        out[agent] = s
    return out


def fmt(v, pct=False) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.1%}" if pct else f"{v:.3f}"
    return str(v)


def print_report(summary: dict, judge: Judge) -> None:
    print(f"judge value model: {'loaded' if judge.model else 'none (' + str(judge.error) + ')'}")
    for agent, s in summary.items():
        print(f"\n==== {agent}: {s['games']} games, game win rate {fmt(s['game_win_rate'], True)}, {s['turns']} turns")
        who = "both seats" if s.get("both_seats") else "A's turns"
        print(f"Attack -> prizes ({who}: all / won games / lost games)")
        for k in ("attacked", "ko_turns", "attack_for_0"):
            print(f"  {k:24s} " + "  ".join(fmt(s['attack_prizes'][g][k], True) for g in ("all", "won", "lost")))
        for k in ("damage_mean", "prizes_per_turn", "reply_prizes_per_turn", "prize_diff_2"):
            print(f"  {k:24s} " + "  ".join(fmt(s['attack_prizes'][g][k]) for g in ("all", "won", "lost")))
        print("Turn -> attack: unused at the end of the turn (share of turns: all / won / lost)")
        for t in s["turn_to_attack"]["counts_all"]:
            print(f"  {t:36s} " + "  ".join(fmt(s['turn_to_attack'][g].get(t, 0.0), True) for g in ("all", "won", "lost")))
        print("Intuition calls and endings at risk (share of turns: all / won / lost)")
        for k in ("gust_no_attack", "switch_dead", "bench_empty_end", "deck_low_end"):
            print(f"  {k:24s} " + "  ".join(fmt(s['intuition'][g][k], True) for g in ("all", "won", "lost")))
        npz = s["non_prize"]
        print(f"Non-prize endings: losses by {npz['losses_by']}; wins by {npz['wins_by']}")
        for flag in ("bench_empty_end", "deck_low_end"):
            f = npz[flag]
            print(f"  {flag}: {f['turns']} turns, lost that way later {fmt(f['lost_that_way'], True)}"
                  f" (turns without the flag {fmt(f['base_rate'], True)})")
        r = s["race"]
        print("Race / win chance (judge): AUC " + ", ".join(f"{k} {fmt(v['auc'])} (n {v['n']})" for k, v in r.items()
                                                         if isinstance(v, dict) and "auc" in v))
        print(f"  calibration {r['calibration']}")
        print(f"  turn gain mean: all {fmt(r['turn_gain_mean']['all'])}, won {fmt(r['turn_gain_mean']['won'])},"
              f" lost {fmt(r['turn_gain_mean']['lost'])}")
        sp = r["search_pred_vs_judge"]
        print(f"  agent search prediction vs judge after reply: n {sp['n']}, MAE {fmt(sp['mae'])}, bias {fmt(sp['bias'])}")
        if "choose" in s:
            c = s["choose"]
            what = ("Gap to top players (our best option's value minus the move they played; positive = we"
                    " disagree, usually our model's error)" if s.get("both_seats") else "Choose: turn regret")
            print(f"{what}: mean {fmt(c['regret_mean'])} (lost {fmt(c['regret_lost'])}, won {fmt(c['regret_won'])}),"
                  f" turns with regret > 5 points {fmt(c['share_regret_over_5pct'], True)} of {c['turns_probed']}")
            print(f"Chain (simulated) vs actual: {s['chain']}")
        if "agent_chain" in s:
            print(f"Agent's own chain vs actual: {s['agent_chain']}")
        if "their_reply_top1" in s:
            print(f"Read their reply: opponent model top-1 on their main-phase picks {fmt(s['their_reply_top1'], True)}")
        if "deck_read" in s:
            print("Read deck (right prior deck / share of true list): " + ", ".join(
                f"{k} {fmt(v['right'], True)} / {fmt(v['share'], True)}" for k, v in s["deck_read"].items()))
        print(f"Match: {s['match']}")
        print(f"Observe -> measure coverage: {s['coverage']}")
        print("Worst turns in lost games (lowest turn gain): " + "; ".join(
            f"{w['file']} t{w['turn']} {w['gain']:+.2f}" for w in s["worst_turns"][:5]))


def load_regret(paths: list[str]) -> dict:
    out = {}
    for p in paths:
        if not Path(p).exists():  # an unmatched glob, or a probe that failed
            continue
        with open(p) as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    r["regret_decisions"] = r.pop("decisions", [])
                    out[(r["file"], r["turn"])] = r
    return out


def analyze(folders: list[str], judge: Judge, table: dict, core_override: str | None = None) -> list[dict]:
    games = []
    carried: dict = {}
    files = sorted(f for folder in folders for f in Path(folder).glob("*.jsonl.gz"))
    for f in files:
        lines = read_replay(f)
        res = next((ln for ln in lines if ln.get("event") == "result"), {})
        a = res.get("a_seat")
        agents = res.get("agents") or []
        folder = core_override or (agents[a] if a is not None and a < len(agents) else None)
        core = load_from(folder, "search_core") if folder and Path(folder).is_dir() else None
        opp_model = getattr(core, "generic_choice", None) if core else None
        g = game_turns(lines, judge, table, opp_model)
        g["file"] = f"{f.parent.name}/{f.name}"
        m = FILE_RE.search(f.name)
        g["match"], g["game_no"] = (f"{f.parent.name}/{m.group(1)}", int(m.group(2))) if m else (g["file"], 0)
        if g["game_no"] == 0:
            carried = {}
        if core is not None and a is not None:
            prior = core.load_prior(Path(folder) / "deck_prior.json") if hasattr(core, "load_prior") else []
            g["deck_read"] = deck_read(lines, a, prior, core, carried)
        games.append(g)
    return games


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--value-agent", default=None, help="folder whose value model judges every position")
    ap.add_argument("--card-table", default=str(ROOT / "agent" / "card_table.json"))
    ap.add_argument("--core", default=None, help="agent folder for the prior and opponent model (default: A's)")
    ap.add_argument("--regret", nargs="*", default=[], help="tools/turn_regret.py outputs to join")
    ap.add_argument("--out", default=None, help="folder for per-turn records (turns.jsonl.gz)")
    ap.add_argument("--json", default=None, help="write the summary here")
    args = ap.parse_args()

    judge = Judge(args.value_agent)
    games = analyze(args.folders, judge, load_table(args.card_table), args.core)
    regret = load_regret(args.regret)
    summary = summarize(games, regret)
    print(f"{len(games)} games from {len(args.folders)} folder(s)")
    print_report(summary, judge)
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        with gzip.open(out / "turns.jsonl.gz", "wt") as f:
            for g in games:
                for r in g["records"]:
                    f.write(json.dumps({"file": g["file"], "a_seat": g["a_seat"], "winner": g["winner"], **r}) + "\n")
        print(f"per-turn records: {out / 'turns.jsonl.gz'}")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(summary, indent=1, default=lambda x: None))
        print(f"summary: {args.json}")


if __name__ == "__main__":
    sys.exit(main())
