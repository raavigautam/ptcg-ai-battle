"""v7 search core (agent/search_core.py): hidden-card guesses and probe safety. Runs on CI."""

import importlib.util
import random
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_core():
    spec = importlib.util.spec_from_file_location("search_core_test", ROOT / "agent" / "search_core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def board(deck_count=40, hand_count=6, op_hidden_prizes=6):
    me = {"active": [{"id": 1, "energyCards": [{"id": 8}], "tools": [], "preEvolution": []}],
          "bench": [], "discard": [{"id": 2}], "prize": [None] * 6, "hand": [{"id": 3}] * 7,
          "deckCount": deck_count, "handCount": 7}
    op = {"active": [{"id": 900, "energyCards": [], "tools": [], "preEvolution": []}],
          "bench": [], "discard": [], "prize": [None] * op_hidden_prizes, "hand": [],
          "deckCount": 47, "handCount": hand_count}
    return {"current": {"yourIndex": 0, "turn": 3, "players": [me, op], "stadium": []}}


def test_guesses_fill_every_hidden_zone():
    core = load_core()
    deck = [1] * 4 + [2] * 4 + [3] * 12 + [8] * 40
    obs = board()
    your_deck, your_prize, opp_deck, opp_prize, opp_hand = core.guesses(obs, deck, [900] + deck, random.Random(1))
    assert len(your_prize) == 6 and len(your_deck) == 40
    assert len(opp_hand) == 6 and len(opp_prize) == 6 and len(opp_deck) == 47
    # cards we can see are not guessed again: one Basic (1) is in play, so at most 3 hide
    assert (your_deck + your_prize).count(1) <= 3


def test_probe_never_runs_without_engine_or_on_trivial_picks():
    core = load_core()
    core.api = None
    obs = board()
    obs["select"] = {"option": [{}, {}], "minCount": 1, "maxCount": 1}
    obs["search_begin_input"] = "x"
    assert core.probe(obs, [1] * 60, {}) is None




def sel(types=None, ctx=0, lo=1, hi=1, opts=None):
    opts = opts if opts is not None else [{"type": t} for t in types]
    return {"select": {"option": opts, "minCount": lo, "maxCount": hi, "context": ctx}}


def test_generic_policy_main_phase_order():
    core = load_core()
    R, A, E, EV, P = core.T_RETREAT, core.T_ATTACK, core.T_END, core.T_EVOLVE, core.T_PLAY
    assert core.generic_choice(sel([R, A, A, E])) == [2]  # last attack, never retreat
    assert core.generic_choice(sel([E, A, P, EV])) == [3]  # evolve first
    assert core.generic_choice(sel([R, E])) == [1]


def test_generic_policy_other_picks():
    core = load_core()
    bench = sel(ctx=core.X_TO_BENCH, lo=0, hi=3, opts=[{}] * 5)
    assert core.generic_choice(bench) == [0, 1, 2]
    discard = sel(ctx=8, lo=2, hi=4, opts=[{}] * 6)
    assert core.generic_choice(discard) == [0, 1]
    attach = sel(ctx=core.X_ATTACH_TARGET, opts=[{"area": 5}, {"area": core.A_ACTIVE}])
    assert core.generic_choice(attach) == [1]
    for o in (bench, discard, attach):
        assert core.is_valid(core.generic_choice(o), o["select"])


class FakeEngine:
    """Stand-in forward model: players alternate a decision each step; turn goes up every 2."""

    def __init__(self):
        self.steps = []

    def state(self, k):
        cur = NS(result=-1, turn=1 + k // 2, yourIndex=k % 2)
        return NS(searchId=k, observation=NS(current=cur, select=NS(option=[0, 1], minCount=1, maxCount=1)))

    def search_step(self, sid, choice):
        self.steps.append(choice)
        return self.state(sid + 1)


def test_rollout_stops_at_the_turn_and_replaces_bad_answers():
    core = load_core()
    fake = FakeEngine()
    core.api = fake
    core.to_dict = lambda o: {"current": vars(o.current), "select": {"option": [{}, {}], "minCount": 1, "maxCount": 1}}

    def bad(_d):
        raise RuntimeError("bug")

    stats = {}
    end = core.rollout(fake.state(0), 0, 4, (lambda d: [1], bad), stats)
    assert end.observation.current.turn == 4
    assert stats["decisions"] == [3, 3] and stats["policy_errors"] == 3
    assert fake.steps == [[1], [0]] * 3  # our [1]; theirs fell back to the first option
    stats = {}
    core.rollout(fake.state(0), 0, 2, (lambda d: [5], lambda d: [0]), stats)
    assert stats["invalid"] == 1


# ---------- step 3: evaluator, budget, prior, search ----------
def mon2(hp, max_hp, energies=0):
    return {"id": 1, "hp": hp, "maxHp": max_hp, "energyCards": [{"id": 8}] * energies}


def two_player(my_prizes=6, op_prizes=6, my_bench=1, op_bench=1, act_hp=100, hand=5, deck=30):
    me = {"active": [mon2(act_hp, 100)], "bench": [mon2(60, 60)] * my_bench, "prize": [None] * my_prizes,
          "handCount": hand, "deckCount": deck}
    op = {"active": [mon2(100, 100)], "bench": [mon2(60, 60)] * op_bench, "prize": [None] * op_prizes,
          "handCount": 5, "deckCount": 30}
    return {"current": {"result": -1, "players": [me, op]}}


def test_evaluator_six_terms_have_the_right_signs():
    core = load_core()
    base = core.heuristic(two_player(), 0)
    assert set(core.eval_terms(two_player(), 0)) == {"prize", "board", "bench", "hand", "deck", "ko_risk"}
    assert core.heuristic(two_player(my_prizes=5), 0) - base == 300  # we took a prize
    assert core.heuristic(two_player(my_bench=0), 0) < base - 80  # our bench emptied
    assert core.heuristic(two_player(op_bench=0), 0) > base  # theirs emptied
    assert core.heuristic(two_player(hand=8), 0) > base
    assert core.heuristic(two_player(deck=2), 0) == base - 120
    hurt = core.heuristic(two_player(act_hp=50), 0)
    assert hurt == base - 0.5 * 50 - 120 * 0.5  # less HP on the board, and KO risk
    won = two_player()
    won["current"]["result"] = 0
    assert core.heuristic(won, 0) == core.WIN and core.heuristic(won, 1) == -core.WIN
    t0, t1 = core.eval_terms(two_player(my_prizes=5), 0), core.eval_terms(two_player(my_prizes=5), 1)
    assert t0["prize"] == -t1["prize"] == 300 and t0["board"] == -t1["board"]  # each side's view


def test_budget_spreads_75s_over_the_searches_left_and_stops_at_400s():
    core = load_core()
    assert core.decision_budget(0, 0, 1) == 75 / 56  # ~1.3 s each over ~56 searches
    assert core.decision_budget(60, 50, 1) == (75 - 60) / 12  # never plan for fewer than 12
    assert core.decision_budget(0, 50, 1) == 3.0  # capped per search
    assert core.decision_budget(80, 10, 1) == 0.1  # past the target: minimum
    assert core.decision_budget(400, 10, 1) == 0.0  # hard stop: v6 instantly
    assert core.decision_budget(0, 0, 0.1) == 0.1 * 75 / 56  # test-only scale


def test_planned_game_time_lands_in_the_target():
    core = load_core()
    for searches, lo, hi in ((56, 65, 76), (100, 70, 85)):  # the measured count, and a long game
        used = 0.0
        for done in range(searches):
            used += core.decision_budget(used, done, 1)
        assert lo <= used <= hi, (searches, used)


def test_prior_picks_decks_matching_what_we_saw():
    core = load_core()
    prior = [[1] * 30 + [2] * 30, [3] * 60, [1] * 4 + [3] * 56]
    rng = random.Random(0)
    picks = {tuple(core.opponent_deck({2: 3, 1: 1}, [9] * 60, prior, rng))[:1] for _ in range(20)}
    assert picks <= {(1,)}  # decks 0 (overlap 4) and 2 (overlap 1) both start with card 1
    assert core.opponent_deck({7: 2}, [9] * 58, prior, rng) == [7, 7] + [9] * 58  # no overlap


def test_shipped_prior_matches_the_pool():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_deck_prior.py"), "--check"], check=False)
    assert r.returncode == 0
    core = load_core()
    prior = core.load_prior()
    assert len(prior) >= 20 and all(len(d) == 60 for d in prior)


class FakeSearch:
    """Stand-in engine: stepping option i ends the game at once with a board worth values[i]."""

    def __init__(self, values, refuse=()):
        self.values, self.refuse, self.ended = values, set(refuse), 0

    def to_observation_class(self, obs):
        return obs

    def search_begin(self, *_a):
        return NS(searchId=0)

    def search_step(self, _sid, choice):
        i = choice[0]
        if i in self.refuse:
            raise ValueError("refused")
        return NS(observation=NS(current=NS(result=-1, turn=99, value=self.values[i]), select=None))

    def search_end(self):
        self.ended += 1


def fake_core(values, refuse=()):
    core = load_core()
    core.api = FakeSearch(values, refuse)
    core.to_dict = lambda o: {"v": o.current.value}
    core.evaluate = lambda d, me, leaf=None: d["v"]
    core.guesses = lambda *a: ()
    return core


def obs3():
    return {"current": {"yourIndex": 0, "turn": 3}, "select": {"option": [{}, {}, {}]}}


def run(core, cands=(0, 1, 2), v6=0, budget=0.05):
    return core.search(obs3(), [], list(cands), v6, lambda: None, budget, list)


def test_search_switches_only_when_clearly_better():
    core = fake_core({0: 100, 1: 100 + core_margin() + 1, 2: 0})
    idx, info = run(core)
    assert idx == 1 and info["worlds"] >= 1 and core.api.ended == info["worlds"]
    core = fake_core({0: 100, 1: 100 + core_margin() - 1, 2: 0})
    assert run(core)[0] == 0  # within the margin: v6's move


def core_margin():
    return load_core().SEARCH_MARGIN


def test_search_drops_refused_lines_and_never_raises():
    core = fake_core({0: 0, 1: 0, 2: 500}, refuse={2})
    assert run(core)[0] == 0
    core = fake_core({0: 0, 1: 900, 2: 0})
    core.guesses = lambda *a: 1 / 0
    idx, info = run(core)
    assert idx == 0 and info["errors"]
    core = fake_core({0: 0, 1: 900})
    assert run(core, budget=0)[0] == 0  # out of game time: v6 instantly


# ---------- v8 step 3: learned leaf value ----------
class FakeModel:
    def __init__(self, v=0.75, fail=False):
        self.v, self.fail = v, fail

    def value(self, obs, me):
        if self.fail:
            raise ValueError("bad leaf")
        return self.v if me == 0 else 1 - self.v


def test_evaluate_uses_the_learned_value_and_keeps_terminal_scores(monkeypatch):
    core = load_core()
    monkeypatch.setattr(core, "leaf_model", lambda: FakeModel(0.75))
    assert core.evaluate(two_player(), 0) == 500.0 and core.evaluate(two_player(), 1) == -500.0
    won = two_player()
    won["current"]["result"] = 1
    assert core.evaluate(won, 1) == core.WIN  # decided games stay +/-WIN
    monkeypatch.setattr(core, "leaf_model", lambda: FakeModel(fail=True))
    assert core.evaluate(two_player(), 0) == core.heuristic(two_player(), 0)  # a failing model falls back
    monkeypatch.setattr(core, "leaf_model", lambda: None)
    assert core.evaluate(two_player(), 0) == core.heuristic(two_player(), 0)


def test_agent_off_value_model_switches_the_model_off(monkeypatch):
    monkeypatch.setenv("AGENT_OFF", "value_model")
    core = load_core()
    assert core.USE_VALUE is False and core.leaf_model() is None


def test_evaluate_counts_model_leaves_and_errors(monkeypatch):
    core = load_core()
    leaf: dict = {}
    monkeypatch.setattr(core, "leaf_model", lambda: FakeModel(0.75))
    core.evaluate(two_player(), 0, leaf)
    core.evaluate(two_player(), 0, leaf)
    assert leaf["n"] == 2 and leaf["ms"] >= 0
    monkeypatch.setattr(core, "leaf_model", lambda: FakeModel(fail=True))
    core.evaluate(two_player(), 0, leaf)
    assert leaf["errors"] == {"ValueError: bad leaf": 1} and leaf["n"] == 2


def test_pick_keeps_v6_inside_the_margin():
    core = load_core()
    assert core.pick({0: 0.0, 1: 30.0}, 0, 40.0) == 0
    assert core.pick({0: 0.0, 1: 50.0}, 0, 40.0) == 1
    assert core.pick({0: 10.0, 1: 10.0}, 1, 40.0) == 1


def test_shipped_weights_match_the_feature_code():
    np = pytest.importorskip("numpy")
    path = Path(__file__).resolve().parents[1] / "agent" / "value_weights.npz"
    if not path.exists():
        pytest.skip("no weights shipped")
    sys.path.insert(0, str(path.parent))
    import value_model

    m = value_model.ValueModel.load(path)
    assert len(m.names) == m.layers[0][0].shape[0] and np.isfinite(m.mean).all()


def test_log_runs_also_record_what_the_heuristic_would_pick():
    core = fake_core({0: 100, 1: 100 + core_margin() + 1, 2: 0})
    core.LOG_PATH, core.leaf_model = "x", lambda: object()
    core.heuristic = lambda d, me: -d["v"]  # the heuristic prefers option 2
    idx, info = run(core)
    assert idx == 1 and info["chosen"] == 1 and info["chosen_h"] == 2 and "means_h" in info
