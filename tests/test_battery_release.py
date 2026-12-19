import importlib.util
import sys
from pathlib import Path

import pytest
from test_turn_search import TurnEngine, make_ctx, obs_root

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents/battery"))
import battery_release
import release_search


@pytest.fixture
def search(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "staged"
    battery_release.stage(folder)
    spec = importlib.util.spec_from_file_location(
        "release_test", folder / "battery_v114_search.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.world_guess = lambda *a: ()
    mod.MAX_WORLDS = 4
    return mod


def test_fresh_pairs(search):
    value = lambda h: 0.8 if h[0] == 1 else 0.3
    engine = search.api = TurnEngine(value)
    order = []
    step = engine.search_step

    def record(sid, choice):
        if not engine.states[sid][0]:
            order.append(choice[0])
        return step(sid, choice)

    engine.search_step = record
    choice, info = search.decide(obs_root(), make_ctx(leaf=value), 1)
    assert choice == [1] and info["confirmed"]
    assert info["fresh_pairs"] == 4 and info["fresh_gain"] == 0.5
    assert order[-8:] == [0, 1, 1, 0] * 2
    assert engine.begins == engine.ends == 8


def test_reject_draw_dependent_branch(search):
    def value(h):
        return 0.5 if h[0] == 0 else (0.9 if h == (1, 1) else 0.1)

    search.api = TurnEngine(value)
    choice, info = search.decide(
        obs_root(), make_ctx(leaf=value, ours_probs=lambda d: [0.6, 0.4]), 1
    )
    assert choice == [0] and info["fresh_gain"] < 0 and info["screen_gain"] > 0


def test_cap_blocks_confirmation(search):
    def value(h):
        return 0.8 if h[0] == 1 else 0.3

    search.api = TurnEngine(value, reply=41)
    choice, info = search.decide(obs_root(), make_ctx(leaf=value), 1)
    assert choice == [0] and info["fresh_pairs"] == 0
    assert search.api.begins == search.api.ends


def test_metrics():
    def board(a, b):
        return {"current": {"players": [{"prize": [None] * n} for n in (a, b)]}}

    assert release_search.split_prizes(
        {}, board(6, 6), board(4, 6), board(4, 3), 0
    ) == {"turn_prizes": 2, "reply_turn_prizes": 3}


def test_attachment_route():
    class Cards:
        def prize_value(self, m):
            return 2

        def effective(self, d, *args):
            return d

    obs = obs_root()
    us, them = obs["current"]["players"]
    us.update(
        active=[{"id": 1406, "energies": [8, 8, 8, 5]}],
        prize=[None] * 2,
        hand=[{"id": 5}],
    )
    them.update(active=[{"hp": 310}])
    obs["select"]["option"][2] = {"type": 8, "index": 0, "inPlayArea": 4}
    assert release_search.winning_routes(obs, Cards()) == [[2]]
    us["prize"].append(None)
    assert not release_search.winning_routes(obs, Cards())


def test_release_ignores_cached_generic_search(tmp_path, monkeypatch):
    from run_matches import load_like_kaggle

    monkeypatch.chdir(ROOT)
    folder = tmp_path / "isolated"
    battery_release.stage(folder)
    monkeypatch.setitem(sys.modules, "turn_search", object())
    agent = load_like_kaggle(str(folder / "main.py"))
    assert not (folder / "turn_search.py").exists()
    assert agent["turn_search"].__name__ == "battery_v114_search"
    assert agent["__agent__"](
        {"select": None}, {"__raw_path__": str(folder / "main.py")}
    ) == [int(x) for x in (ROOT / "decks/battery_v11_4.csv").read_text().split()]

    def value(h):
        return 0.8 if h[0] == 1 else 0.3

    mod = agent["turn_search"]
    mod.api = TurnEngine(value)
    mod.MAX_WORLDS = 4
    mod.world_guess = lambda *args: ()
    agent["make_ctx"] = lambda *args: make_ctx(leaf=value)
    agent["turn_searchable"] = lambda obs: True
    records = []
    monkeypatch.setattr(agent["v11_core"], "log_search", records.append)
    choice, _ = agent["maybe_search"](obs_root(), None, [0], "policy")
    assert choice == [1]
    assert records[0]["battery_search_module"] == "battery_v114_search"
    assert records[0]["confirmation"] == "fresh"
    assert records[0]["fresh_pairs"] == 4
