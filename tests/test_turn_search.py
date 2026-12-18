"""v11 step 4: whole-turn search (agent/turn_search.py) on a stand-in engine. Runs on CI (no data/)."""

import importlib.util
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))


def load():
    spec = importlib.util.spec_from_file_location("turn_search_test", ROOT / "agent" / "turn_search.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ME, TURN = 0, 3  # we went first, so turn 3 is ours


class TurnEngine:
    """Stand-in forward model for one turn.

    Our turn: up to `depth` decisions, each among `width` options (option type 14 ends the turn early).
    Then the opponent makes one decision (turn 4) and our next turn starts (turn 5): the leaf.
    The leaf's win chance is `value(history)`, history = our option indices in order.
    """

    def __init__(self, value, root_opts=3, width=2, depth=2, refuse=(), sleep=0.0, end_opt=None, reply=1):
        self.value, self.root_opts, self.width, self.depth, self.reply = value, root_opts, width, depth, reply
        self.refuse, self.sleep, self.end_opt = set(refuse), sleep, end_opt
        self.states, self.begins, self.ends, self.steps = {}, 0, 0, 0

    def to_observation_class(self, obs):
        return obs

    def _state(self, hist, phase, k=0):
        sid = len(self.states)
        if phase == "ours":
            n = self.root_opts if not hist else self.width
            opts = [{"type": 7} for _ in range(n)]
            if self.end_opt is not None and not hist:
                opts[self.end_opt] = {"type": 14}
            obs = {"current": {"turn": TURN, "yourIndex": ME, "firstPlayer": ME, "result": -1, "h": list(hist)},
                   "select": {"option": opts, "minCount": 1, "maxCount": 1, "context": 0}}
        elif phase == "theirs":
            obs = {"current": {"turn": TURN + 1, "yourIndex": 1 - ME, "firstPlayer": ME, "result": -1,
                               "h": list(hist)},
                   "select": {"option": [{}, {}], "minCount": 1, "maxCount": 1, "context": 0}}
        else:
            obs = {"current": {"turn": TURN + 2, "yourIndex": ME, "firstPlayer": ME, "result": -1,
                               "h": list(hist)}, "select": {"option": [{}], "minCount": 1, "maxCount": 1}}
        self.states[sid] = (tuple(hist), phase, k)
        return NS(searchId=sid, observation=obs)

    def search_begin(self, *_a):
        self.begins += 1
        return self._state((), "ours")

    def search_step(self, sid, choice):
        self.steps += 1
        if self.sleep:
            time.sleep(self.sleep)
        hist, phase, k = self.states[sid]
        if phase == "ours":
            if not hist and choice[0] in self.refuse:
                raise ValueError("refused")
            hist = hist + (choice[0],)
            ended = len(hist) >= self.depth or (self.end_opt is not None and len(hist) == 1
                                                 and choice[0] == self.end_opt)
            return self._state(hist, "theirs" if ended else "ours")
        if phase == "theirs" and k + 1 < self.reply:
            return self._state(hist, "theirs", k + 1)
        return self._state(hist, "leaf")

    def search_end(self):
        self.ends += 1


def obs_root(n=3, end_opt=None):
    opts = [{"type": 7} for _ in range(n)]
    if end_opt is not None:
        opts[end_opt] = {"type": 14}
    return {"current": {"turn": TURN, "yourIndex": ME, "firstPlayer": ME, "players": [{}, {}]},
            "select": {"option": opts, "minCount": 1, "maxCount": 1, "context": 0},
            "search_begin_input": "x"}


def make_ctx(default=(0,), leaf=None, **kw):
    def leaf_fn(d, me, root=None):
        return {"win": leaf(tuple(d["current"]["h"])), "prizes": 1}
    base = {"me": ME, "my_deck": [1] * 60, "default": list(default), "ranking": None,
            "ours": lambda d: [0], "theirs_for": lambda deck: (lambda d: [0]),
            "sample_opp_deck": lambda rng: [2] * 60, "opp_hand_probs": dict,
            "leaf": leaf_fn, "rng": random.Random(0), "deadline": time.perf_counter() + 60}
    base.update(kw)
    return NS(**base)


def setup(value, **eng):
    ts = load()
    ts.api = TurnEngine(value, **eng)
    ts.world_guess = lambda *a: ()
    return ts


def test_whole_turn_finds_a_line_the_policy_continuation_misses():
    # Root 1 is best only if followed by option 1 (not the policy's 0): a one-move search misses it.
    def value(h):
        return {(0, 0): 0.5, (0, 1): 0.5, (1, 0): 0.3, (1, 1): 0.9, (2, 0): 0.4, (2, 1): 0.4}[h]
    ts = setup(value)
    ctx = make_ctx(leaf=value, ours_probs=lambda d: [0.6, 0.4])
    choice, info = ts.decide(obs_root(), ctx, 1.0)
    assert choice == [1] and info["changed"] and info["width"] == 2
    assert info["plan"] and info["plan"][0]["context"] == 0  # the line after the root move
    assert abs(info["prediction"]["win"] - 0.9) < 1e-9 and info["prediction"]["prizes"] == 1
    assert ts.api.begins == ts.api.ends >= info["worlds"]  # every search_begin is ended


def test_greedy_only_when_branching_is_switched_off():
    def value(h):
        return {(0, 0): 0.5, (0, 1): 0.5, (1, 0): 0.3, (1, 1): 0.9, (2, 0): 0.4, (2, 1): 0.4}[h]
    ts = setup(value)
    ts.WIDTH = 1
    choice, info = ts.decide(obs_root(), make_ctx(leaf=value), 0.3)
    assert choice == [0] and not info["changed"]  # with the policy's continuation, 1 looks worse


def test_default_kept_within_the_margin():
    ts = setup(lambda h: 0.5 + (0.01 if h[0] == 2 else 0))
    choice, info = ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5 + (0.01 if h[0] == 2 else 0)), 0.3)
    assert choice == [0] and not info["changed"] and info["worlds"] >= ts.MIN_SWITCH_WORLDS


def test_refused_candidates_are_dropped_and_every_begin_is_ended():
    def value(h):
        return 0.9 if h[0] == 2 else 0.4
    ts = setup(value, refuse={2})
    choice, info = ts.decide(obs_root(), make_ctx(leaf=value), 0.2)
    assert choice == [0] and info["refused"] == [2]
    assert ts.api.begins == ts.api.ends >= 1


def test_transpositions_are_scored_once_per_world():
    ts = setup(lambda h: 0.5)
    # make every end-of-turn position look the same: the leaf's history is dropped from the key
    ts._key = lambda d: "same"
    _, info = ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5), 0.2)
    assert info["cache_hits"] >= 1 and info["leaves"] < info["lines"]


def test_long_replies_stop_at_the_move_model_cap():
    # v11.2: no generic player; past REPLY_MODEL_STEPS the line stops and the leaf is scored there
    ts = setup(lambda h: 0.5, reply=20)
    ts.REPLY_MODEL_STEPS = 12
    calls = []
    ctx = make_ctx(leaf=lambda h: 0.5, theirs_for=lambda deck: (lambda d: calls.append(1) or [0]))
    ts.WIDTH = 1
    ts.MAX_WORLDS = 1
    _, info = ts.decide(obs_root(), ctx, 1.0)
    lines = info["lines"] - info["cache_hits"]
    assert len(calls) == 12 * lines and info["reply_generic"] == lines


def test_terminal_leaves_score_the_result():
    ts = load()
    assert ts.terminal_win(0, 0) == 1.0 and ts.terminal_win(1, 0) == 0.0 and ts.terminal_win(2, 0) == 0.5


def test_never_raises_and_respects_the_deadline():
    ts = setup(lambda h: 0.5, sleep=0.01)
    t = time.perf_counter()
    choice, info = ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5), 0.05)
    assert time.perf_counter() - t < 0.05 + ts.GRACE_S + 0.2
    assert choice in (None, [0], [1], [2])
    # a broken engine: no exception, no choice
    ts = setup(lambda h: 0.5)
    ts.api.search_begin = lambda *a: 1 / 0
    choice, info = ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5), 0.2)
    assert choice is None and info["errors"]


def test_bad_leaf_and_bad_policies_fall_back():
    ts = setup(lambda h: 0.5)
    ts.default_leaf = lambda d, me: {"win": 0.5}

    def bad_leaf(d, me, root=None):
        raise RuntimeError("chain bug")
    ctx = make_ctx(leaf=lambda h: 0.5, ours=lambda d: 1 / 0, theirs_for=lambda deck: (lambda d: [9]))
    ctx.leaf = bad_leaf
    choice, info = ts.decide(obs_root(), ctx, 0.2)
    assert choice == [0] and info["leaf_errors"] >= 1 and info["policy_errors"] >= 1 and info["invalid"] >= 1


def test_skips_what_it_should_not_search():
    ts = setup(lambda h: 0.5)
    o = obs_root()
    o["search_begin_input"] = ""
    assert ts.decide(o, make_ctx(leaf=lambda h: 0.5), 1.0)[0] is None
    o = obs_root(n=1)
    assert ts.decide(o, make_ctx(leaf=lambda h: 0.5), 1.0)[1]["skipped"] == "one option"
    assert ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5), 0)[1]["skipped"] == "no budget"
    ts.OFF = {"turn_search"}
    assert ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5), 1.0)[1]["skipped"] == "off"
    ts = load()
    ts.api = None
    assert ts.decide(obs_root(), make_ctx(leaf=lambda h: 0.5), 1.0)[1]["skipped"] == "no engine"


def test_candidates_always_include_attacks_and_end():
    ts = load()
    opts = [{"type": 7}] * 12 + [{"type": 13}, {"type": 14}]
    o = {"select": {"option": opts, "minCount": 1, "maxCount": 1, "context": 0}}
    c = ts.candidates(o, NS(ranking=list(range(14))), [0])
    assert c[0] == [0] and [12] in c and [13] in c and len(c) == ts.MAX_CANDS + 2
    m = {"select": {"option": [{}] * 6, "minCount": 1, "maxCount": 3, "context": 8}, "current": {}}
    c = ts.candidates(m, NS(ranking=[5, 4, 3, 2, 1, 0]), [5, 4])
    assert c[0] == [5, 4] and [5] in c and [5, 4, 3] in c and len(c) <= ts.MAX_MULTI
    assert all(1 <= len(x) <= 3 and len(set(x)) == len(x) for x in c)


def test_choose_best_needs_margin_and_errors():
    ts = load()
    assert ts.choose_best({0: [0.5, 0.5], 1: [0.6, 0.6]}, 2)[0] == 1
    assert ts.choose_best({0: [0.5, 0.5], 1: [0.51, 0.51]}, 2)[0] == 0  # inside the margin
    assert ts.choose_best({0: [0.5, 0.5], 1: [0.9, 0.2]}, 2)[0] == 0  # noisy: one SE is 0.35
    assert ts.choose_best({0: [0.5], 1: [0.9]}, 1)[0] == 0  # one world never switches


def test_choose_compares_each_candidate_with_the_default_on_shared_worlds():
    ts = load()
    # 1 finished only one world with the default: never enough to switch; 2 is ahead on two shared worlds
    worlds = [{0: 0.5, 1: 0.95, 2: 0.6}, {0: 0.5, 2: 0.6}, {0: 0.5}]
    j, st = ts.choose(worlds)
    assert j == 2 and st["pairs"] == {1: 1, 2: 2} and abs(st["diff"] - 0.1) < 1e-9
    assert ts.choose([{0: 0.5, 1: 0.6}])[0] == 0  # one shared world never switches
    # of two that pass, the larger gain wins
    assert ts.choose([{0: 0.5, 1: 0.6, 2: 0.7}, {0: 0.5, 1: 0.6, 2: 0.7}])[0] == 2


def test_a_cut_world_keeps_the_candidates_it_finished():
    # v11.1: sub-v11 dropped a cut world whole, so long turns finished no world at all.
    def value(h):
        return 0.9 if h[0] == 1 else 0.5
    ts = setup(value, root_opts=4)
    ts.WIDTH = 1
    real_step = ts.api.search_step
    roots = []

    def step(sid, choice):  # 4 root moves of 20 ms a world: the deadline falls inside world 3
        if ts.api.states[sid][0] == ():
            roots.append(choice)
            time.sleep(0.02)
        return real_step(sid, choice)
    ts.api.search_step = step
    choice, info = ts.decide(obs_root(n=4), make_ctx(leaf=value), 0.22)
    assert info["worlds"] >= 3 and info["partial"] == 1  # world 3 was cut and still counted
    assert info["pairs"]["1"] >= 2 and choice == [1] and info["changed"]
    assert ts.api.begins == ts.api.ends


def test_candidates_rotate_after_the_default():
    ts = setup(lambda h: 0.5, root_opts=4)
    ts.WIDTH = 1
    ts.MAX_WORLDS = 3
    firsts = []
    real_step = ts.api.search_step

    def step(sid, choice):
        if ts.api.states[sid][0] == ():
            firsts.append(choice[0])
        return real_step(sid, choice)
    ts.api.search_step = step
    ts.decide(obs_root(n=4), make_ctx(leaf=lambda h: 0.5), 1.0)
    worlds = [firsts[i:i + 4] for i in range(0, 12, 4)]
    assert [w[0] for w in worlds] == [0, 0, 0] and [w[1] for w in worlds] == [1, 2, 3]


def test_our_model_plays_every_step_and_branches_only_early():
    ts = setup(lambda h: 0.5, depth=6)
    ts.WIDTH = 1
    ts.MAX_WORLDS = 1
    ts.OURS_MODEL_STEPS = 2
    calls = []
    ctx = make_ctx(leaf=lambda h: 0.5, ours=lambda d: calls.append(1) or [0])
    _, info = ts.decide(obs_root(), ctx, 1.0)
    # each line: 5 of our decisions after the root, all by the model; 3 past the branching limit
    assert info["ours_generic"] == 3 * len(info["cands"]) and len(calls) == 5 * len(info["cands"])
    assert info["policy_ms"] >= 0 and info["step_ms"] >= 0


def test_hand_guess_follows_hand_probs():
    ts = load()
    cur = {"yourIndex": 0, "stadium": [],
           "players": [{"active": [], "bench": [], "discard": [], "prize": [None] * 6, "hand": [],
                        "deckCount": 54, "handCount": 0},
                       {"active": [], "bench": [], "discard": [], "prize": [None] * 6, "hand": [],
                        "deckCount": 50, "handCount": 4}]}
    opp = [10] * 4 + [20] * 4 + [30] * 52
    rng = random.Random(1)
    held = {10: 0, 20: 0}
    for _ in range(200):
        _, _, deck, prize, hand = ts.world_guess({"current": cur}, [1] * 60, opp, {10: 0.99, 20: 0.0, 30: 0.3}, rng)
        assert len(hand) == 4 and len(deck) == 50 and len(prize) == 6
        held[10] += 10 in hand
        held[20] += 20 in hand
    assert held[10] > 190 and held[20] < 10


def test_turn_player():
    ts = load()
    assert ts.turn_player({"turn": 3, "firstPlayer": 0}) == 0
    assert ts.turn_player({"turn": 4, "firstPlayer": 0}) == 1
    assert ts.turn_player({"turn": 0, "firstPlayer": 0}) is None


# ---------- dev harness and report (tools/turn_search_dev, tools/turn_search_report.py) ----------
def test_dev_harness_loads_like_kaggle_and_logs(tmp_path, monkeypatch):
    import shutil

    sys.path.insert(0, str(ROOT / "tools"))
    import run_matches
    dev = tmp_path / "ts_dev"
    shutil.copytree(ROOT / "agents" / "v9", dev)
    shutil.copy(ROOT / "agents" / "v9" / "main.py", dev / "v9_main.py")
    shutil.copy(ROOT / "tools" / "turn_search_dev" / "main.py", dev / "main.py")
    shutil.copy(ROOT / "agent" / "turn_search.py", dev / "turn_search.py")
    log = tmp_path / "ts.jsonl"
    monkeypatch.setenv("SEARCH_SMOKE_LOG", str(log))
    env = run_matches.load_like_kaggle(str(dev / "main.py"))
    agent = env["__agent__"]
    cfg = {"__raw_path__": str(dev / "main.py")}
    assert len(agent({"select": None, "current": None, "logs": []}, cfg)) == 60
    o = obs_root()
    o["current"].update(round=1, players=[{"active": [], "bench": [], "prize": [None] * 6, "discard": [],
                                           "hand": [], "deckCount": 40, "handCount": 5}] * 2, stadium=[])
    assert agent(o, cfg) in ([0], [1], [2])
    rec = [__import__("json").loads(x) for x in log.read_text().splitlines()]
    assert rec and rec[0]["kind"] == "turn_search" and rec[0]["skipped"] == "no engine"
    sys.path.insert(0, str(ROOT / "tools"))
    import turn_search_report
    s = turn_search_report.summary(turn_search_report.load(str(log)))
    assert s["games"] == 1 and s["per_game"]["decisions_mean"] == 1 and s["skipped"] == {"no engine": 1}


def test_report_counts_searches_by_kind():
    sys.path.insert(0, str(ROOT / "tools"))
    import turn_search_report as rep
    recs = [{"kind": "turn_search", "inst": "a", "game": 0, "turn": 3, "context": 0, "multi": False,
             "cands": [[0], [1]], "worlds": 4, "width": 2, "ms": 400.0, "leaves": 8, "leaf_ms": 8.0,
             "lines": 10, "cache_hits": 2, "steps": 50, "changed": True, "diff": 0.05},
            {"kind": "turn_search", "inst": "a", "game": 0, "turn": 3, "context": 8, "multi": True,
             "cands": [[0, 1], [0]], "worlds": 2, "width": 1, "ms": 100.0, "leaves": 4, "leaf_ms": 2.0,
             "lines": 4, "cache_hits": 0, "steps": 20, "changed": False},
            {"kind": "turn_search", "inst": "a", "game": 1, "turn": 1, "skipped": "one candidate"}]
    s = rep.summary(recs)
    assert s["games"] == 2 and s["searched"] == 2 and s["skipped"] == {"one candidate": 1}
    assert s["by_kind"]["main"]["ms_per_world"] == 100.0 and s["by_kind"]["main"]["changed_share"] == 1.0
    assert s["by_kind"]["multi"]["cache_hit_share"] == 0.0 and s["per_game"]["searched_max"] == 2


# ---------- v11.3: several replies, the worst for us scores the line ----------
def _search(ts, **ctx_kw):
    s = ts._Search(obs_root(), make_ctx(leaf=lambda h: 0.5, **ctx_kw), time.perf_counter() + 60)
    return s


def _open_state():
    o = obs_root()
    o["current"].update(h=[], result=-1)
    return NS(searchId=0, observation=o)


def test_line_scores_as_the_worst_reply_and_runs_the_goal_reply_only_when_needed():
    ts = load()
    s = _search(ts)
    s.theirs_probs = lambda d: [0.5, 0.5]
    ts.v11_features = object()  # present (the goal reply is allowed)
    replies = {"greedy": ((0.7, {"win": 0.7}), True), "goal": ((0.3, {"win": 0.3}), False),
               "sampled": ((0.5, {"win": 0.5}), False)}
    s.reply = lambda st, mode: replies[mode]
    win, pred = s.finish(_open_state())
    assert win == 0.3 and pred == {"win": 0.3}
    assert s.stats["goal_replies"] == 1 and s.stats["worst_goal"] == 1 and abs(s.stats["reply_spread"] - 0.4) < 1e-9
    # greedy passed nothing up: no goal reply (it would be the same line), one sampled reply instead
    s2 = _search(ts)
    s2.theirs_probs = lambda d: [0.5, 0.5]
    replies["greedy"] = ((0.7, {"win": 0.7}), False)
    seen = []
    s2.reply = lambda st, mode: seen.append(mode) or replies[mode]
    assert s2.finish(_open_state())[0] == 0.5 and seen == ["greedy", "sampled"]


def test_goal_reply_takes_the_likely_option_that_completes_a_knockout():
    ts = load()
    s = _search(ts)
    probs = [0.6, 0.35, 0.05, 0.0]
    s.theirs_probs = lambda d: probs
    ts.v11_features = object()
    s._completes_ko = lambda d, i, who: i in (1, 3)  # option 3 completes one too, but the model rules it out
    d = {"select": {"option": [{}] * 4, "minCount": 1, "maxCount": 1, "context": 0}, "current": {}}
    assert s._theirs_choice(d, 1, "greedy") == ([0], True)  # greedy passes the knockout up
    assert s._theirs_choice(d, 1, "goal") == ([1], False)
    s._completes_ko = lambda d, i, who: False
    assert s._theirs_choice(d, 1, "greedy") == ([0], False) and s._theirs_choice(d, 1, "goal") == ([0], False)


def test_sampled_reply_draws_from_the_move_model():
    ts = load()
    s = _search(ts)
    s.theirs_probs = lambda d: [0.0, 1.0]
    d = {"select": {"option": [{}, {}], "minCount": 1, "maxCount": 1, "context": 0}, "current": {}}
    assert s._theirs_choice(d, 1, "sampled") == ([1], False)
    s.theirs_probs = None  # no distribution: their greedy policy
    assert s._theirs_choice(d, 1, "sampled") == ([0], False)
