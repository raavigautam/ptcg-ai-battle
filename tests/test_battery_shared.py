import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

from test_battery_damage import EightTurns, players
from test_turn_search import make_ctx, obs_root

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "agents/battery")]
import battery_shared
import train_battery_damage
import utility_policy


def test_holdout_is_whole_matches():
    rows = [{"episode": str(i)} for i in range(10) for _ in range(3)]
    training, test = train_battery_damage.split(rows)
    assert len(test) == 6
    assert not {r["episode"] for r in training} & {r["episode"] for r in test}


def test_pooled_choices_and_empty_pick():
    features = SimpleNamespace(features=lambda obs: ([1], [[0], [1]]))
    rows = utility_policy.encode(obs_root(2), [[], [0, 1], [1, 0]], features)
    assert rows[1] == rows[2]
    assert utility_policy.predict(rows, [0, 0, 0, 1, 0]) == [0, 0.5, 0.5]


def test_non_main_and_opponent_turn(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "shared"
    battery_shared.stage(folder)
    spec = importlib.util.spec_from_file_location(
        "shared_test", folder / "battery_v114_search.py"
    )
    ts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ts)
    ts.api = EightTurns(None)
    ts.world_guess = lambda *args: ()
    ts.MAX_WORLDS = 14
    obs = obs_root(2)
    obs["current"].update(players=players(1000), firstPlayer=1)
    obs["select"]["context"] = 9
    _, info = ts.decide(obs, make_ctx(leaf=lambda h: 0.5), 3)
    assert info.get("objective") == "effective_damage_4", info
    assert info["steps"] == 9 * 2 * 14
    assert info["damage_arms"]["0"]["effective_damage"] == 0
    assert ts.api.begins == ts.api.ends


def test_root_reorders_without_losing_expert(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "shared"
    battery_shared.stage(folder)
    ns = train_battery_damage.run_matches.load_like_kaggle(str(folder / "main.py"))
    obs = obs_root(2)
    ns.update(
        turn_searchable=lambda _: True,
        policy_choice=lambda _: ([0], "expert"),
        policy_rank=lambda _: [0, 1],
        policy_features=SimpleNamespace(features=lambda _: ([1], [[0], [1]])),
    )
    ns["turn_search"].searchable = lambda _: None
    ns["turn_search"].v11_features = SimpleNamespace(cards=None)
    ns["utility_policy"].model = {"weights": [0, 0, 0, 1, 0]}
    obs["select"]["context"] = 9
    assert ns["choose"](obs) == ([1], "battery utility")
    assert ns["ROOT_PRIOR"]["choices"] == [[0], [1]]
