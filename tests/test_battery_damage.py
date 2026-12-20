import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

from test_turn_search import TurnEngine, make_ctx, obs_root

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "agents/battery")]
import battery_damage
import damage_search as damage


def players(hp):
    return [
        {"prize": [None] * 6},
        {"active": [{"serial": 1, "hp": hp}], "prize": [None] * 6},
    ]


def test_spread_and_missing():
    before = players(60)
    before[1]["bench"] = [{"serial": 2, "hp": 100}]
    after = players(70)
    after[1]["active"][0]["serial"] = 2
    assert damage.effective(before, after, 0) == 30
    after[0]["prize"].pop()
    assert damage.effective(before, after, 0) == 90
    assert damage.effective(players(60), players(-270), 0) == 60


def test_terminal_priority():
    def score(hit, win, terminal):
        return damage.evaluate([hit] * 4, [0] * 4, 0, 0, win, terminal)[0]

    assert score(0, 1, True) > score(330, 1, False)
    assert score(330, 0, True) < score(0, 0, False)


class EightTurns(TurnEngine):
    def search_begin(self, *args):
        self.begins += 1
        return SimpleNamespace(searchId=(0, None, 1000))

    def search_step(self, sid, choice):
        k, arm, hp = sid
        if k == 0:
            arm = choice[0]
            if not arm:
                hp -= 100
        elif k % 2 == 0 and arm:
            hp -= 250
        obs = obs_root(2)
        obs["current"].update(
            turn=4 + k, yourIndex=1 - k % 2, players=players(hp), h=[]
        )
        obs["select"]["option"] = [{"type": 13}, {"type": 14}]
        return SimpleNamespace(searchId=(k + 1, arm, hp), observation=obs)


def test_staged_setup_beats_one_hit(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "candidate"
    battery_damage.stage(folder)
    spec = importlib.util.spec_from_file_location(
        "damage_test", folder / "battery_v114_search.py"
    )
    ts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ts)
    ts.api = EightTurns(None)
    ts.world_guess = lambda *args: ()
    ts.MAX_WORLDS = 14
    obs = obs_root(2)
    obs["current"]["players"] = players(1000)
    obs["select"]["option"] = [{"type": 13}, {"type": 7}]
    ctx = make_ctx(leaf=lambda h: 0.5)
    move, info = ts.decide(obs, ctx, 3)
    assert move == [1], info
    assert info["guard"]["reason"] == "accepted"
    assert info["prediction"]["effective_damage"] == 750
    assert info["default_prediction"]["effective_damage"] == 100
    assert info["prediction"]["dealt_3"] == 250
    assert info["prediction"]["incoming_damage"] == 0
    ts.MAX_STEPS = 2
    move, info = ts.decide(obs, ctx, 3)
    assert move is None and info["worlds"] == 0
    assert ts.api.begins == ts.api.ends
