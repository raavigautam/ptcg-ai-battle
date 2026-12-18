"""v11 step 4: whole-turn search (docs/strategy/v11.md 4.4, 4.5, 4.6; v11.1: docs/strategy/v11.1.md).

agent/main.py calls `decide(obs, ctx, budget_s)` at our decisions. For each candidate answer to the
current decision it plays the rest of our turn and the opponent's reply in the engine's forward model,
over several sampled worlds, and picks the candidate with the highest mean win chance after the reply.

One world (hidden cards guessed once, `search_begin` once):
1. Guess the hidden cards: the opponent's list from the deck belief (`ctx.sample_opp_deck`), their hand
   weighted by `ctx.opp_hand_probs` (cards they had reason to play and didn't are less likely held),
   our deck and prizes shuffled from what we haven't seen.
2. For each root candidate: step it, then complete our turn as a small tree. At the first `WIDE_NODES`
   of our later single-pick decisions the tree tries our policy's top `WIDTH` options (`ctx.ours_probs`,
   or the policy's move and the generic move); deeper, the policy's move. Opponent decisions inside our
   turn (a new Active after our knockout) are played by their move model.
3. When the turn passes, the end-of-turn position is hashed: positions reached by different orders are
   finished once per world. Finishing plays their reply with their deck's move model
   (`ctx.theirs_for(deck)`), and our side with `ctx.ours` where the horizon covers it, to the start of
   our next turn, then scores the leaf with `ctx.leaf` (the chain, or the value model): "win" is the
   objective. A decided game scores 1 / 0.5 / 0. Their move model plays only the first
   `REPLY_MODEL_STEPS` decisions of the reply (v11.2: the whole reply; past the cap the line stops and is scored).
4. A candidate's value in the world is its best completion; its value overall the mean over worlds.
   Our policy model plays every decision of ours; the first `OURS_MODEL_STEPS` after the root may branch.

v11.1: a world cut by the deadline keeps the candidates it finished (sub-v11 dropped the whole world, and on
the ladder 94% of searches finished none). The default is played first in every world, the other
candidates in an order that rotates by world, and each candidate is compared with the default over the
worlds where both finished.

The default move (`ctx.default`, the policy's) is kept unless a candidate beats it by `MARGIN` win
chance and by `Z` standard errors of the paired difference over at least `MIN_SWITCH_WORLDS` shared
worlds, so a noisy search can't make play worse than the policy by luck; of the candidates that pass,
the largest mean gain wins.

Width: the first world is played greedy (no branching after the root) and timed; later worlds branch
only if the budget leaves room for at least `MIN_WIDE_WORLDS` of them at the measured cost.

Bias, known: inside one world the completion tree knows that world's deck order, so a candidate's best
completion can exploit a lucky draw. The same holds for every candidate, branching is shallow, and the
mean over worlds averages it, but it slightly favours candidates followed by draw effects.

Hard limits: never raises, always `search_end()`s what it begins, returns a choice valid for
`obs["select"]` or None, and stops by min(ctx.deadline, start + budget_s) (one leaf may overrun by its
reply; `GRACE_S` bounds that). Any field of `ctx` may be missing; each has a fallback.
"""

import json
import math
import os
import random
import time

try:  # v11.2: agent/v11_core.py, the engine handle and hidden-card helpers (plumbing)
    import v11_core as search_core
except ImportError:  # pragma: no cover - only without the agent folder on sys.path
    search_core = None
try:  # v11.2: the v11 value model, the leaf when ctx.leaf is missing
    import v11_value
except ImportError:  # pragma: no cover - CI without numpy
    v11_value = None
try:  # v11.3: the encoder's damage-matrix effects steer the goal reply
    import v11_features
except ImportError:  # pragma: no cover - CI without numpy
    v11_features = None

api = getattr(search_core, "api", None)

OFF = set(filter(None, os.environ.get("AGENT_OFF", "").split(",")))

# Engine constants (docs/game-rules.md).
T_ATTACK, T_END = 13, 14
X_MAIN, X_GO_FIRST = 0, 41

MAX_CANDS = 4  # root candidates at a single pick (attacks and ending the turn are added on top)
MAX_MULTI = 4  # root candidate sets at a multi-card pick
WIDTH = 2  # options tried at a branching node of our turn
WIDE_NODES = 2  # our decisions after the root that branch (deeper: the policy's move)
MIN_ALT_P = 0.05  # an alternative option needs at least this policy probability
MIN_WIDE_WORLDS = 3  # branch only if this many branching worlds fit in the budget
WIDE_COST = 3.0  # a branching world's cost, in greedy worlds (for that check)
MAX_WORLDS = 64
MAX_STEPS = 400  # per line, to the leaf
MARGIN = 0.02  # win chance the best candidate must gain over the default
Z = 1.0  # ... and this many standard errors of the paired difference
MIN_SWITCH_WORLDS = 2
GRACE_S = 0.5  # a leaf's reply may overrun the deadline by at most this much
# The big move models cost ~3 ms a decision (step 3a, 2026-12-17) and a reply is 15-40 decisions: their
# first REPLY_MODEL_STEPS decisions after our turn use their move model; past it the line stops (v11.2)
# (cheap; it plays out what is left and attacks with the last attack offered).
REPLY_MODEL_STEPS = 40  # v11.2: their v11 move model plays the whole reply (stopping early would hide their attack)
# v11.3 (docs/strategy/v11.3.md): their reply is played several times and our line is scored against the worst for us:
# the greedy reply, a goal reply (the most likely option that completes a knockout, among options the model gives at
# least GOAL_MIN_P) when the greedy one passed such an option up, and REPLY_SAMPLES - 2 replies sampled from the model.
REPLY_SAMPLES = 3
GOAL_MIN_P = 0.03
KO_EFFECTS = ("atk_ko", "att_ko", "gust_ko", "switch_ko", "ret_ko", "pick_ko")
OURS_MODEL_STEPS = 10  # our decisions after the root that may branch (past it: the policy's move only)

_rng = random.Random()
LAST_PLAN: dict = {}


class OutOfTime(Exception):
    pass


def new_game() -> None:
    """main.py calls this at each new game of the match."""
    LAST_PLAN.clear()


# ---------------------------------------------------------------- small helpers
def _to_dict(o):
    return search_core.to_dict(o) if search_core is not None else o


def _is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (isinstance(choice, list) and all(isinstance(i, int) and 0 <= i < n for i in choice)
            and len(set(choice)) == len(choice) and select["minCount"] <= len(choice) <= select["maxCount"])


def _first(select: dict) -> list[int]:
    n = len(select["option"])
    return list(range(min(max(select["minCount"], min(1, select["maxCount"])), n)))


def _generic(d: dict) -> list[int]:
    """v11.2: no generic rule player; a policy that fails plays the first legal answer."""
    return _first(d["select"])


def turn_player(cur: dict):
    """Whose turn it is: the first player on odd turns, the other on even ones; None if unknown."""
    fp, t = cur.get("firstPlayer"), cur.get("turn")
    if fp is None or t is None or t < 1:
        return None
    return fp if t % 2 == 1 else 1 - fp


def _cur(o):
    """(turn, yourIndex, result) of a search state's observation (dataclass or dict)."""
    c = o["current"] if isinstance(o, dict) else o.current
    g = c.get if isinstance(c, dict) else lambda k, dv=None: getattr(c, k, dv)
    res = g("result", -1)
    return g("turn", 0), g("yourIndex", 0), -1 if res is None else res


def _select(o):
    return o.get("select") if isinstance(o, dict) else o.select


def _key(d: dict) -> str:
    """The end-of-turn position as a string: equal positions reached by different orders match."""
    cur = {k: v for k, v in (d.get("current") or {}).items() if k not in ("logs",)}
    return json.dumps([cur, d.get("select")], sort_keys=True, default=str)


def terminal_win(res: int, me: int) -> float:
    return 0.5 if res == 2 else (1.0 if res == me else 0.0)


# ---------------------------------------------------------------- searchable decisions and candidates
def searchable(obs: dict) -> str | None:
    """Why this decision is not searched (None = search it)."""
    if "turn_search" in OFF:
        return "off"
    if api is None or search_core is None:
        return "no engine"
    sel, cur = obs.get("select"), obs.get("current") or {}
    if not sel or not obs.get("search_begin_input"):
        return "no search input"
    if cur.get("turn", 0) < 1 or sel.get("context") == X_GO_FIRST:
        return "setup"
    if len(sel.get("option") or []) < 2 or sel.get("maxCount", 0) < 1:
        return "one option"
    return None


def _ranking(obs: dict, ctx) -> list[int]:
    n = len(obs["select"]["option"])
    r = getattr(ctx, "ranking", None)
    if r and sorted(r) == list(range(n)):
        return list(r)
    probs = _probs(obs, ctx)
    if probs:
        return sorted(range(n), key=lambda i: -probs[i])
    return list(range(n))


def _probs(d: dict, ctx) -> list[float] | None:
    f = getattr(ctx, "ours_probs", None)
    if f is None:
        return None
    try:
        p = f(d)
        p = [float(x) for x in p] if p is not None else None
    except Exception:  # noqa: BLE001
        return None
    return p if p and len(p) == len(d["select"]["option"]) else None


def candidates(obs: dict, ctx, default: list[int]) -> list[list[int]]:
    """Root candidates, the default first. Single pick: the policy's top MAX_CANDS (all options if
    fewer), plus every attack and ending the turn at the main step (goals first: attacks are always
    compared). Multi-card pick: the default set, the policy's top k-1 and k+1, the generic set."""
    sel = obs["select"]
    lo, hi = sel["minCount"], sel["maxCount"]
    order = _ranking(obs, ctx)
    out: list[list[int]] = [list(default)]
    if hi == 1:
        idx = [i for i in order if [i] != default][: max(0, MAX_CANDS - 1)]
        if sel.get("context") == X_MAIN:
            idx += [i for i, o in enumerate(sel["option"]) if (o or {}).get("type") in (T_ATTACK, T_END)
                    and i not in idx and [i] != default]
        out += [[i] for i in idx]
        if lo == 0 and default:
            out.append([])
        return [c for c in out if _is_valid(c, sel)]
    k = len(default)
    sets = [order[:k - 1], order[:k + 1], _generic(obs)]
    seen = {tuple(sorted(default))}
    for s in sets:
        s = list(s)
        if _is_valid(s, sel) and tuple(sorted(s)) not in seen and len(out) < MAX_MULTI:
            seen.add(tuple(sorted(s)))
            out.append(s)
    return out


# ---------------------------------------------------------------- hidden cards
def _weighted_order(pool: list[int], weight, rng) -> list[int]:
    """Pool ordered by weighted sampling without replacement (Efraimidis-Spirakis keys)."""
    keyed = [(rng.random() ** (1.0 / max(1e-3, weight(c))), i, c) for i, c in enumerate(pool)]
    return [c for _, _, c in sorted(keyed, reverse=True)]


def world_guess(obs: dict, my_deck: list[int], opp_deck: list[int], hand_probs: dict | None, rng):
    """Hidden-card guesses for search_begin, in its argument order (search_core.guesses, with the
    opponent's hand drawn by `hand_probs` = {card: P(at least one copy in hand)} when given)."""
    if not hand_probs:
        return search_core.guesses(obs, my_deck, opp_deck, rng)
    cur = obs["current"]
    me = cur["yourIndex"]
    mp, op = cur["players"][me], cur["players"][1 - me]
    my_left = search_core.unseen(my_deck, search_core.visible_ids(cur, me, me), rng)
    op_left = search_core.unseen(opp_deck, search_core.visible_ids(cur, 1 - me, me), rng)
    my_fill = max(set(my_deck), key=my_deck.count)
    op_fill = max(set(opp_deck), key=opp_deck.count)
    copies: dict = {}
    for c in op_left:
        copies[c] = copies.get(c, 0) + 1

    def per_copy(c):  # P(a given copy is in hand) from P(at least one copy is)
        p = min(0.999, max(0.0, float(hand_probs.get(c, 0.0))))
        return 1.0 - (1.0 - p) ** (1.0 / copies[c])

    op_left = _weighted_order(op_left, per_copy, rng)
    take = search_core.take
    your_prize, my_left = take(my_left, sum(1 for c in mp["prize"] if c is None), my_fill)
    your_deck, _ = take(my_left, mp["deckCount"], my_fill)
    opp_hand, op_left = take(op_left, op["handCount"], op_fill)
    rng.shuffle(op_left)
    opp_prize, op_left = take(op_left, sum(1 for c in op["prize"] if c is None), op_fill)
    opp_deck_g, _ = take(op_left, op["deckCount"], op_fill)
    return your_deck, your_prize, opp_deck_g, opp_prize, opp_hand


def _opp_deck(obs: dict, ctx, my_deck: list[int], rng) -> list[int]:
    f = getattr(ctx, "sample_opp_deck", None)
    if f is not None:
        try:
            d = list(f(rng))
            if len(d) == 60:
                return d
        except Exception:  # noqa: BLE001, S110 - a belief failure falls back to the prior's guess
            pass
    cur = obs["current"]
    me = cur["yourIndex"]
    return search_core.fallback_opp_deck(search_core.seen_counts(cur, 1 - me, me), my_deck)


# ---------------------------------------------------------------- leaves
def default_leaf(d: dict, me: int) -> dict:
    """Without ctx.leaf: the v11 value model's win chance, else a coin flip."""
    model = v11_value.get() if v11_value is not None else None
    if model is not None:
        try:
            return {"win": float(model.value(d, me))}
        except Exception:  # noqa: BLE001, S110 - a model failure scores the leaf as even
            pass
    return {"win": 0.5}


class _Search:
    """One decide() call: worlds, the completion tree, leaves, stats."""

    def __init__(self, obs: dict, ctx, t_end: float):
        self.obs, self.ctx, self.t_end = obs, ctx, t_end
        cur = obs["current"]
        self.me, self.turn = cur["yourIndex"], cur["turn"]
        tp = turn_player(cur)
        # Our turn: leaf at the start of our next turn. Their turn (we answer inside it): also through
        # our next turn and their reply.
        self.stop = self.turn + (2 if tp in (None, self.me) else 3)
        self.my_deck = list(getattr(ctx, "my_deck", None) or [])
        self.ours = getattr(ctx, "ours", None) or _generic
        self.stats = {"steps": 0, "leaves": 0, "cache_hits": 0, "lines": 0, "policy_errors": 0,
                      "invalid": 0, "leaf_errors": 0, "leaf_ms": 0.0, "reply_generic": 0,
                      "ours_generic": 0, "policy_ms": 0.0, "step_ms": 0.0, "replies": 0, "goal_replies": 0,
                      "worst_greedy": 0, "worst_goal": 0, "worst_sampled": 0, "reply_spread": 0.0}
        self.theirs = _generic
        self.theirs_probs = None  # v11.3: their move model's distribution (obs -> list | None)
        self.rng = getattr(ctx, "rng", None) or _rng
        self.cache: dict = {}
        self.width = 1

    # --- policies
    def _ask(self, policy, d: dict) -> list[int]:
        t = time.perf_counter()
        try:
            ch = policy(d)
        except Exception:  # noqa: BLE001 - a policy bug must not end the search
            self.stats["policy_errors"] += 1
            ch = None
        self.stats["policy_ms"] += 1000 * (time.perf_counter() - t)
        if not _is_valid(ch, d["select"]):
            if ch is not None:
                self.stats["invalid"] += 1
            ch = _generic(d)
            if not _is_valid(ch, d["select"]):
                ch = _first(d["select"])
        return ch

    def our_options(self, d: dict, branch: bool, model: bool = True) -> list[list[int]]:
        greedy = self._ask(self.ours, d)
        if not model:  # past OURS_MODEL_STEPS: the policy's move, no branching
            self.stats["ours_generic"] += 1
            return [greedy]
        sel = d["select"]
        if not branch or self.width < 2 or sel["maxCount"] != 1 or len(sel["option"]) < 2:
            return [greedy]
        out = [greedy]
        probs = _probs(d, self.ctx)
        if probs:
            for i in sorted(range(len(probs)), key=lambda i: -probs[i]):
                if len(out) >= self.width:
                    break
                if [i] not in out and probs[i] >= MIN_ALT_P:
                    out.append([i])
        else:
            g = _generic(d)
            if g != greedy and _is_valid(g, sel):
                out.append(g)
        return out

    # --- stepping
    def _check_time(self, grace: float = 0.0) -> None:
        if time.perf_counter() > self.t_end + grace:
            raise OutOfTime

    def step(self, st, choice):
        self.stats["steps"] += 1
        t = time.perf_counter()
        try:
            return api.search_step(st.searchId, choice)
        finally:
            self.stats["step_ms"] += 1000 * (time.perf_counter() - t)

    def segment(self, st, branches_left: int, plan: list) -> tuple[float, dict, list]:
        """Best (win, prediction, plan) over completions of our turn from state `st`."""
        for _ in range(MAX_STEPS):
            self._check_time()
            o = st.observation
            turn, who, res = _cur(o)
            if res >= 0 or _select(o) is None or turn > self.turn:
                return (*self.finish(st), plan)
            d = _to_dict(o)
            if who == self.me:
                opts = self.our_options(d, branches_left > 0, len(plan) < OURS_MODEL_STEPS)
                if len(opts) > 1:
                    best = None
                    for ch in opts:
                        try:
                            child = self.step(st, ch)
                        except ValueError:  # the engine refuses this line
                            continue
                        r = self.segment(child, branches_left - 1, plan + [self._desc(d, ch)])
                        if best is None or r[0] > best[0]:
                            best = r
                    if best is not None:
                        return best
                    opts = [_first(d["select"])]
                ch = opts[0]
                plan = plan + [self._desc(d, ch)]
            else:
                ch = self._ask(self.theirs, d)
            st = self.step(st, ch)
        return (*self.finish(st), plan)

    @staticmethod
    def _desc(d: dict, ch: list[int]):
        opts = d["select"]["option"]
        return {"context": d["select"].get("context"), "picks": [opts[i] for i in ch]}

    def finish(self, st) -> tuple[float, dict]:
        """Play their reply from the end of our turn to the leaf and score it (once per position per world).

        v11.3: several replies (greedy, goal, sampled) from the same position; the line scores as the worst for us."""
        self.stats["lines"] += 1
        o = st.observation
        _, _, res = _cur(o)
        key = None
        if res < 0 and _select(o) is not None:
            key = _key(_to_dict(o))
            if key in self.cache:
                self.stats["cache_hits"] += 1
                return self.cache[key]
        if res >= 0 or _select(o) is None:
            out = self.score(st)
        else:
            outs = []
            greedy, missed = self.reply(st, "greedy")
            outs.append(("greedy", greedy))
            if missed and self.theirs_probs is not None and v11_features is not None:
                self.stats["goal_replies"] += 1
                outs.append(("goal", self.reply(st, "goal")[0]))
            if self.theirs_probs is not None:
                for _ in range(max(0, REPLY_SAMPLES - len(outs) - (0 if missed else 1))):
                    outs.append(("sampled", self.reply(st, "sampled")[0]))
            kind, out = min(outs, key=lambda x: x[1][0])
            self.stats[f"worst_{kind}"] += 1
            self.stats["reply_spread"] += max(x[1][0] for x in outs) - out[0]
        if key is not None:
            self.cache[key] = out
        return out

    def reply(self, st, mode: str) -> tuple[tuple[float, dict], bool]:
        """One reply from `st` to the leaf: ((win, prediction), whether a knockout-completing option was passed up)."""
        self.stats["replies"] += 1
        theirs_model, missed = 0, False
        for _ in range(MAX_STEPS):
            o = st.observation
            turn, who, res = _cur(o)
            if res >= 0 or _select(o) is None or turn >= self.stop:
                break
            self._check_time(GRACE_S)
            d = _to_dict(o)
            if who == self.me:
                ch = self._ask(self.ours, d)
            elif theirs_model < REPLY_MODEL_STEPS:
                theirs_model += 1
                ch, passed = self._theirs_choice(d, who, mode)
                missed = missed or passed
            else:  # the reply stops at the move-model cap; the chain scores this position
                self.stats["reply_generic"] += 1
                break
            st = self.step(st, ch)
        return self.score(st), missed

    def _theirs_choice(self, d: dict, who, mode: str) -> tuple[list[int], bool]:
        """Their choice at one decision of the reply, and (greedy mode) whether a plausible option that completes a
        knockout was passed up."""
        sel = d["select"]
        if self.theirs_probs is None or sel.get("maxCount") != 1 or len(sel["option"]) < 2:
            return self._ask(self.theirs, d), False
        t = time.perf_counter()
        try:
            probs = self.theirs_probs(d)
        except Exception:  # noqa: BLE001 - no distribution: the greedy choice
            self.stats["policy_errors"] += 1
            probs = None
        self.stats["policy_ms"] += 1000 * (time.perf_counter() - t)
        if not probs or len(probs) != len(sel["option"]):
            return self._ask(self.theirs, d), False
        greedy = [max(range(len(probs)), key=lambda i: probs[i])]  # the move model's top choice, as its policy plays
        if mode == "sampled":
            i = self.rng.choices(range(len(probs)), weights=[max(0.0, float(p)) for p in probs])[0]
            return [i], False
        if mode == "greedy" and v11_features is None:
            return greedy, False
        plausible = [i for i in sorted(range(len(probs)), key=lambda i: -probs[i]) if probs[i] >= GOAL_MIN_P]
        ko = [i for i in plausible if self._completes_ko(d, i, who)]
        if mode == "goal":
            return ([ko[0]] if ko else greedy), False
        return greedy, bool(ko) and [ko[0]] != greedy

    def _completes_ko(self, d: dict, i: int, who) -> bool:
        if v11_features is None:
            return False
        try:
            f = v11_features.option_features(d, i, who)
        except Exception:  # noqa: BLE001 - an option the encoder can't read isn't steered to
            return False
        names = v11_features.OPT_NAMES
        return any(f[names.index(k)] > 0 for k in KO_EFFECTS)

    def score(self, st) -> tuple[float, dict]:
        self.stats["leaves"] += 1
        d = _to_dict(st.observation)
        res = _cur(d)[2]
        if res >= 0:
            w = terminal_win(res, self.me)
            return w, {"win": w}
        t = time.perf_counter()
        pred = None
        f = getattr(self.ctx, "leaf", None)
        if f is not None:
            try:
                pred = f(d, self.me)  # main's ctx.leaf passes root = this decision to chain.predict
                w = float(pred["win"])
                if not 0.0 <= w <= 1.0:
                    raise ValueError("win out of range")
            except Exception:  # noqa: BLE001 - a bad leaf falls back to the value model
                self.stats["leaf_errors"] += 1
                pred = None
        if pred is None:
            pred = default_leaf(d, self.me)
        self.stats["leaf_ms"] += 1000 * (time.perf_counter() - t)
        return float(pred["win"]), dict(pred)


def _theirs_policy(ctx, deck):
    f = getattr(ctx, "theirs_for", None)
    if f is not None:
        try:
            p = f(deck)
            if callable(p):
                return p
        except Exception:  # noqa: BLE001, S110 - a move-model failure plays the generic policy
            pass
    return _generic


def _theirs_probs(ctx, deck):
    """v11.3: their move model's distribution for a deck (obs -> list | None), or None."""
    f = getattr(ctx, "theirs_probs_for", None)
    if f is not None:
        try:
            p = f(deck)
            if callable(p):
                return p
        except Exception:  # noqa: BLE001, S110 - no distribution: greedy replies only
            pass
    return None


def _avg(preds: list[dict]) -> dict:
    out: dict = {}
    for k in {k for p in preds for k in p}:
        vals = [float(p[k]) for p in preds if isinstance(p.get(k), (int, float))]
        if vals:
            out[k] = round(sum(vals) / len(vals), 4)
    return out


def choose_best(vals: dict, worlds: int) -> tuple[int, dict]:
    """Index of the chosen candidate (0 = the default) and the statistics behind it.

    vals[j] = the candidate's value in each completed world (same worlds for every candidate)."""
    means = {j: sum(v) / len(v) for j, v in vals.items() if v}
    if 0 not in means:
        return 0, {"means": means}
    best = max(means, key=lambda j: (means[j], j == 0))
    st = {"means": means}
    if best == 0 or worlds < MIN_SWITCH_WORLDS:
        return 0, st
    diffs = [a - b for a, b in zip(vals[best], vals[0])]
    n = len(diffs)
    mean = sum(diffs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in diffs) / (n - 1)) if n > 1 else 0.0
    se = sd / math.sqrt(n)
    st.update(diff=round(mean, 4), se=round(se, 4))
    return (best if mean > MARGIN and mean > Z * se else 0), st


def choose(worlds: list[dict]) -> tuple[int, dict]:
    """v11.1: the chosen candidate (0 = the default) from the kept worlds, each {candidate: value}.

    Every candidate is compared with the default over the worlds where both finished (choose_best's
    paired test); of those that pass, the largest mean gain wins."""
    means: dict = {}
    for j in sorted({j for w in worlds for j in w}):
        v = [w[j] for w in worlds if j in w]
        means[j] = sum(v) / len(v)
    st: dict = {"means": means, "pairs": {}}
    best, best_st = 0, None
    for j in means:
        if j == 0:
            continue
        shared = [w for w in worlds if 0 in w and j in w]
        st["pairs"][j] = len(shared)
        if not shared:
            continue
        k, s2 = choose_best({0: [w[0] for w in shared], 1: [w[j] for w in shared]}, len(shared))
        if k == 1 and (best_st is None or s2["diff"] > best_st["diff"]):
            best, best_st = j, s2
    if best_st is not None:
        st.update(diff=best_st["diff"], se=best_st["se"])
    return best, st


def decide(obs: dict, ctx, budget_s: float):
    """Whole-turn search at one decision. Returns (choice | None, info); never raises."""
    t0 = time.perf_counter()
    info: dict = {"errors": {}, "budget_s": round(float(budget_s or 0), 3)}
    try:
        why = searchable(obs)
        if why is None and (budget_s or 0) <= 0:
            why = "no budget"
        default = list(getattr(ctx, "default", None) or [])
        if why is None and not _is_valid(default, obs["select"]):
            default = _generic(obs)
        cands = candidates(obs, ctx, default) if why is None else []
        if why is None and len(cands) < 2:
            why = "one candidate"
        if why is not None:
            info["skipped"] = why
            return None, info
        deadline = getattr(ctx, "deadline", None)
        t_end = t0 + float(budget_s)
        if isinstance(deadline, (int, float)):
            t_end = min(t_end, float(deadline))
        rng = getattr(ctx, "rng", None) or _rng
        return _run(obs, ctx, cands, t0, t_end, rng, info)
    except Exception as e:  # noqa: BLE001 - search must never cost a match
        key = f"{type(e).__name__}: {str(e)[:60]}"
        info["errors"][key] = info["errors"].get(key, 0) + 1
        info["ms"] = round(1000 * (time.perf_counter() - t0), 1)
        return None, info


def _run(obs, ctx, cands, t0, t_end, rng, info):
    s = _Search(obs, ctx, t_end)
    if not s.my_deck:
        info["skipped"] = "no deck"
        return None, info
    hp = None
    f = getattr(ctx, "opp_hand_probs", None)
    if f is not None:
        try:
            hp = dict(f() or {})
        except Exception:  # noqa: BLE001
            hp = None
    obs_cls = api.to_observation_class(obs)
    kept: list = []  # one entry per kept world: (mode, {candidate: (value, prediction, plan)})
    refused: set = set()
    worlds = {"greedy": 0, "wide": 0}
    partial = 0
    world_s = None
    others = list(range(1, len(cands)))
    while len(kept) < MAX_WORLDS and time.perf_counter() < t_end:
        tw = time.perf_counter()
        opp = _opp_deck(obs, ctx, s.my_deck, rng)
        s.theirs = _theirs_policy(ctx, opp)
        s.theirs_probs = _theirs_probs(ctx, opp)
        s.cache = {}
        guess = world_guess(obs, s.my_deck, opp, hp, rng)
        root = api.search_begin(obs_cls, *guess, [])
        got: dict = {}
        cut = False
        r = len(kept) % len(others) if others else 0
        order = [0] + others[r:] + others[:r]  # the default first, the rest rotating by world
        try:
            for j in order:
                if j in refused:
                    continue
                try:
                    st = s.step(root, cands[j])
                except ValueError:
                    refused.add(j)
                    continue
                got[j] = s.segment(st, WIDE_NODES, [])
        except OutOfTime:
            cut = True
        finally:
            try:
                api.search_end()
            except Exception as e:  # noqa: BLE001
                info["errors"][f"search_end {type(e).__name__}"] = 1
        live = [j for j in range(len(cands)) if j not in refused]
        if not live or 0 not in got or len(got) < 2 and cut:
            break  # nothing to compare from this world (a cut world needs the default and one more)
        mode = "wide" if s.width > 1 else "greedy"
        worlds[mode] += 1
        partial += cut
        kept.append((mode, got))
        if cut:
            break
        if world_s is None:  # first world, greedy: decide whether branching worlds fit
            world_s = time.perf_counter() - tw
            if t_end - time.perf_counter() >= MIN_WIDE_WORLDS * WIDE_COST * world_s:
                s.width = WIDTH
    # branching worlds only when there are enough of them; else pool them with the greedy one
    use = [g for m, g in kept if m == "wide"]
    if sum(0 in g for g in use) < MIN_SWITCH_WORLDS:
        use = [g for _, g in kept]
    use = [{j: v for j, v in g.items() if j not in refused} for g in use]
    n = len(use)
    info.update(cands=[c for c in cands], worlds=n, mode=dict(worlds), partial=partial, width=s.width,
                world_ms=round(1000 * world_s, 1) if world_s else None, refused=sorted(refused), **s.stats)
    for k in ("leaf_ms", "policy_ms", "step_ms", "reply_spread"):
        info[k] = round(info[k], 1)
    info["ms"] = round(1000 * (time.perf_counter() - t0), 1)
    if n == 0:
        info["skipped"] = "no world completed"
        return None, info
    j, st = choose([{k: v[0] for k, v in g.items()} for g in use])
    info["means"] = {str(k): round(v, 4) for k, v in st["means"].items()}
    info["pairs"] = {str(k): v for k, v in st["pairs"].items()}
    for k in ("diff", "se"):
        if k in st:
            info[k] = st[k]
    info["chosen"] = cands[j]
    info["changed"] = j != 0
    info["prediction"] = _avg([g[j][1] for g in use if j in g])
    info["default_prediction"] = _avg([g[0][1] for g in use if 0 in g])  # v11.3: the policy's move, for diagnosis
    plans = [g[j][2] for g in use if j in g]
    info["plan"] = plans[-1] if plans else []
    LAST_PLAN.clear()
    LAST_PLAN.update(turn=s.turn, chosen=cands[j], plan=info["plan"])
    return list(cands[j]), info
