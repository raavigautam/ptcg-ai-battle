import gzip
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pytest
from test_turn_search import TurnEngine, make_ctx, obs_root

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents/battery"))
import battery_observer
import reply_calibration as cal


def decision(turn, seat, prizes=(6, 6), attack_id=1078):
    players = [{"prize": [None] * n, "active": [{"id": 747}]} for n in prizes]
    return {
        "event": "decision",
        "player": seat,
        "choice": [0],
        "obs": {
            "current": {"players": players, "turn": turn},
            "select": {"context": 0, "option": [{"type": 13, "attackId": attack_id}]},
        },
        "search": {
            "reply_audit": {
                "used": 3,
                "excluded": {"cap": 1},
                "values": [0, 2, 1, 2],
                "action": [0],
            }
        },
    }


def game(seat):
    prizes = [6, 6]
    prizes[1 - seat] = 5
    return [
        decision(3, seat),
        decision(3, seat),
        decision(4, 1 - seat),
        {"event": "final", "obs": decision(4, 1 - seat, prizes)["obs"]},
        {"event": "result", "winner": 1 - seat, "a_seat": seat},
    ]


@pytest.mark.parametrize("seat", [0, 1])
def test_reply_and_attack(seat):
    counts = Counter()
    pointers = []
    rows = list(cal.extract(game(seat), "g", 2, counts, pointers))
    assert len(rows) == 1 and rows[0]["actual"] == 1 and rows[0]["terminal"]
    assert counts["world_cap"] == 1
    assert pointers[0]["attack"] == "Overflowing Wishes"
    assert pointers[0]["prizes_after_choice"] == 0


@pytest.mark.parametrize(
    "case",
    [
        "missing_forecast",
        "action_mismatch",
        "terminal_own",
        "invalid_prizes",
        "missing_final",
        "no_valid_world",
    ],
)
def test_exclusions(case):
    data = game(0)
    if case == "terminal_own":
        data.pop(2)
        data[-2]["obs"]["current"]["turn"] = 3
    if case == "missing_forecast":
        del data[0]["search"]
    if case == "action_mismatch":
        data[0]["search"]["reply_audit"]["action"] = [1]
    if case == "invalid_prizes":
        del data[2]["obs"]["current"]["players"][1]["prize"]
    if case == "missing_final":
        data.pop(-2)
    if case == "no_valid_world":
        data[0]["search"]["reply_audit"]["used"] = 0
    counts = Counter()
    assert not list(cal.extract(data, "g", 0, counts, []))
    assert counts[case] == 1


def test_leakage():
    row = next(iter(cal.extract(game(0), "g", 0, Counter(), [])))
    with pytest.raises(ValueError, match="Shared"):
        cal.compare([row], [dict(row, match=1)])
    report = cal.compare([row], [dict(row, match=2, actual=2)])
    assert report["mixture"]["mae"] == 1
    assert report["delta95"] is None


def test_report(tmp_path):
    runs = []
    for n in (1, 2):
        folder = tmp_path / str(n)
        folder.mkdir()
        for m in range(4):
            with gzip.open(folder / f"m{m:04}_g0_aseat{m % 2}.jsonl.gz", "wt") as f:
                for line in game(m % 2):
                    f.write(json.dumps(line) + "\n")
        runs.append(
            {
                "time": n,
                "engine_seed": n,
                "a": "a",
                "b": "b",
                "bo": 3,
                "matches": 4,
                "run": str(n),
                "game_w": 0,
                "game_l": 4,
                "game_d": 0,
                "replays": str(folder),
                "errors_a": 0,
                "errors_b": 0,
                "fallbacks_a": 0,
                "fallbacks_b": 0,
            }
        )
    from railway.run_report import build

    summary = cal.report(*runs, tmp_path / "logs")
    build(tmp_path, 0, 2)
    overview = (tmp_path / "logs/summary.md").read_text()
    assert "4/4 turns scored" in overview and "mixture 0.000" in overview
    assert summary["comparison"]["delta95"] == [-1, -1]
    assert summary["evaluation"]["conversion"]["Overflowing Wishes"]["no_gain"] == 8
    with pytest.raises(ValueError, match="later"):
        cal.report(runs[0], runs[0], tmp_path)


def test_observer_stage(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "observer"
    battery_observer.stage(folder)
    from run_matches import load_like_kaggle

    agent = load_like_kaggle(str(folder / "main.py"))
    spec = importlib.util.spec_from_file_location("observer", folder / "battery_v114_search.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class PrizeEngine(TurnEngine):
        def _state(self, hist, phase, k=0):
            state = super()._state(hist, phase, k)
            state.observation["current"]["players"] = [
                {"prize": [None] * 6},
                {"prize": [None] * (5 if phase == "leaf" else 6)},
            ]
            return state

    def value(h):
        return 0.8 if h[0] == 1 else 0.2

    mod.api = PrizeEngine(value)
    mod.MAX_WORLDS = 4
    mod.world_guess = lambda *args: ()
    ctx = make_ctx(leaf=value, theirs_probs_for=lambda deck: lambda d: [0.5, 0.5])
    obs = obs_root()
    del obs["current"]["firstPlayer"]
    obs["current"]["players"] = [{"prize": [None] * 6}, {"prize": [None] * 6}]
    chosen, info = mod.decide(obs, ctx, 1)
    assert chosen == [1] and info["confirmed"]
    assert info["reply_audit"] == {
        "action": [1],
        "values": [1, 1, 1, 1],
        "used": 4,
        "excluded": {},
    }

    agent["turn_searchable"] = lambda obs: True
    agent["run_turn_search"] = lambda *args: (chosen, info)
    agent["maybe_search"](obs, None, [0], "policy")
    assert agent["LAST_SEARCH"]["reply_audit"] == info["reply_audit"]
    mod.api = PrizeEngine(lambda h: 0.5, reply=41)
    ctx.leaf = lambda *args: {"win": 0.5}
    _, capped = mod.decide(obs, ctx, 1)
    assert capped["reply_audit"]["used"] == 0
    assert capped["reply_audit"]["excluded"]["cap"] > 0


def test_normal_reply_and_target():
    lines = game(0)
    lines.insert(3, decision(5, 0, (6, 4)))
    lines[4]["obs"]["current"]["turn"] = 5
    lines[0]["obs"]["current"]["players"][1]["active"][0]["hp"] = 180
    rows = []
    counts = Counter()
    scored = list(cal.extract(lines, "g", 0, counts, rows))
    assert scored[0]["actual"] == 2 and not scored[0]["terminal"]
    assert rows[0]["target_active_hp"] == 180
    assert counts["terminal_own"] == 1
