import importlib.util
import sys
from pathlib import Path

from test_turn_search import TurnEngine, make_ctx, obs_root

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents/battery"))
import battery_guard


def test_thresholds():
    def check(kind, gains, original=1):
        obs = {"select": {"context": 0, "option": [{}, {"type": kind}]}}
        worlds = [{0: (0.0,), 1: (g,)} for g in gains] + [{0: (0.0,)}]
        return battery_guard.guard(obs, [[0], [1]], worlds, original, {})

    assert check(7, [0.1] * 11) == 0
    assert check(7, [0.1] * 12) == 1
    assert check(14, [0.1] * 23) == 0
    assert check(14, [0.1] * 24) == 1
    assert check(14, [0.1] * 24, 0) == 0
    assert check(14, [-0.03, 0.11] * 12) == 0
    assert check(7, [-0.03, 0.11] * 12) == 1


def test_staged_veto_keeps_default_plan(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "guard"
    battery_guard.stage(folder)
    spec = importlib.util.spec_from_file_location(
        "guard_test", folder / "battery_v114_search.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.world_guess = lambda *a: ()
    mod.MAX_WORLDS = 4

    def value(h):
        return 0.8 if h[0] == 1 else 0.3

    mod.api = TurnEngine(value)
    choice, info = mod.decide(obs_root(), make_ctx(leaf=value), 1)
    assert choice == info["chosen"] == mod.LAST_PLAN["chosen"] == [0]
    assert info["guard"]["reason"] == "too few pairs"
    assert len(info["guard"]["forecasts"]) == 2
    assert not info["confirmed"]


def test_explain_uses_matched_forecasts(tmp_path, monkeypatch):
    import battery_explain

    monkeypatch.chdir(ROOT)
    folder = tmp_path / "audit"
    battery_explain.stage(folder)
    spec = importlib.util.spec_from_file_location(
        "audit_test", folder / "battery_v114_search.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.world_guess = lambda *a: ()
    mod.MAX_WORLDS = 4

    def value(h):
        return 0.8 if h[0] == 1 else 0.3

    mod.api = TurnEngine(value)
    _, info = mod.decide(obs_root(), make_ctx(leaf=value), 1)
    assert len(info["paired"]) == 4
    a, b = battery_explain.summary(info["paired"])
    assert a["win"] == 0.3 and b["win"] == 0.8
    assert a["terms_n"] == 0


def test_explain_missing_reply_is_unknown():
    import battery_explain

    a, b = battery_explain.summary(
        [
            [{"win": 1}, {"win": 0, "replies": {"goal": 0.0}}],
            [{"win": 0.5, "terms": {"race": -0.1}}, {"win": 1}],
        ]
    )
    assert a["terms_n"] == 1 and a["terms"]["race"] == -0.1
    assert a["reply_turn_prizes"] is None
    assert b["replies"] == {"goal": 0.0}


def test_contributions_reconcile_and_skip_terminal():
    import battery_explain

    a = {"terms": {"value": 0.0, "race": 0.0}, "win": 0.5}
    b = {"terms": {"value": 1.2, "race": -0.2}, "win": 0.73105858}
    n, parts = battery_explain.contributions([(a, b), (a, {"win": 1.0})])
    assert n == 1 and parts["race"] < 0
    assert abs(sum(parts.values()) - 0.23105858) < 0.000002


def test_model_errors_block_override():
    obs = {"select": {"context": 0, "option": [{}, {"type": 14}]}}
    pairs = [{0: (0.1,), 1: (0.9,)}] * 24
    for name in ("policy_errors", "leaf_errors"):
        info = {name: 1}
        assert battery_guard.guard(obs, [[0], [1]], pairs, 1, info) == 0
        assert info["guard"]["reason"] == "model error"


def test_nullable_ability_and_card_owner(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "owners"
    battery_guard.stage(folder)
    monkeypatch.syspath_prepend(str(folder))
    spec = importlib.util.spec_from_file_location(
        "guard_features", folder / "v11_features.py"
    )
    features = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(features)
    players = [{"bench": [{"id": i}]} for i in (547, 641)]
    obs = {"current": {"players": players}}
    for me in (0, 1):
        for kind in (features.T_ABILITY, 3):
            option = {"type": kind, "area": features.A_BENCH, "index": 0}
            implicit = features._source_target(obs, option, me)
            for owner in (None, 0, 1):
                expected = me if owner is None else owner
                result = features._source_target(
                    obs, dict(option, playerIndex=owner), me
                )
                assert result[0] == players[expected]["bench"][0]
                assert result[2] == expected
                if owner is None:
                    assert result == implicit


def test_opponent_distribution_for_null_owner(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.chdir(ROOT)
    folder = tmp_path / "probabilities"
    battery_guard.stage(folder)
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from v11_move_model import PolicyModel
from pathlib import Path
from math import isclose

model = PolicyModel.load(next(Path("move_models").glob("ft-*.npz")))
for seat in (0, 1):
    players = [{"active": [{"id": 639, "hp": 70}], "bench": [{"id": 547, "hp": 220}]} for _ in range(2)]
    ability = dict(type=10, area=5, index=0, playerIndex=None)
    obs = dict(current=dict(players=players, yourIndex=seat, turn=4),
               select=dict(context=0, option=[ability, dict(type=14)], minCount=1, maxCount=1))
    nullable = model.probs(obs)
    ability["playerIndex"] = seat
    assert isclose(sum(nullable), 1.0)
    assert (nullable == model.probs(obs)).all()
""",
        ],
        cwd=folder,
        check=True,
    )
