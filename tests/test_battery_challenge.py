import sys
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agents/battery"))
from battery_challenge import identify, install, observe_attacks
from battery_pilot import prepare
from battery_plan import energy_need
from run_matches import Agent


@pytest.fixture
def model(tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "candidate"
    prepare(folder, False)
    install(folder, {"spread": 101, "damage": 102})
    player = Agent(str(folder), 0)
    assert len(player.deck()) == 60
    return player


def state(ctx, opts, active=639, bench=(), energies=(), hand=(), **extra):
    us = {
        "active": [{"id": active, "energies": list(energies)}],
        "bench": [{"id": c} for c in bench],
        "hand": [{"id": c} for c in hand],
        "prize": [{}] * 6,
    }
    them = {"active": [{"id": 849, "hp": 250, "serial": 9}], "bench": [{"id": 849}]}
    return {
        "current": {"turn": 3, "yourIndex": 0, "players": [us, them]},
        "select": {
            "context": ctx,
            "option": opts,
            "minCount": 1,
            "maxCount": 1,
            **extra,
        },
    }


def choose(model, obs):
    answer, why = model.act(obs)
    assert "battery policy:" in why, why
    return answer


def test_setup(model):
    assert choose(model, state(41, [{"type": 1}, {"type": 2}])) == [1]
    opts = [{"type": 3, "area": 1, "index": i} for i in range(5)]
    obs = state(
        5, opts, maxCount=4, deck=[{"id": c} for c in [184, 639, 745, 1387, 547]]
    )
    assert set(choose(model, obs)) == {1, 2, 3, 4}
    obs = state(
        7,
        opts[:2],
        deck=[{"id": 1126}, {"id": 1079}],
        hand=[641],
        bench=[547, 745, 1387],
    )
    assert choose(model, obs) == [1]
    assert choose(
        model, state(0, [{"type": 14}, {"type": 7, "index": 0}], hand=[1079, 641])
    ) == [1]


def test_energy(model):
    assert energy_need({"id": 1406, "energies": [8] * 5}, 8) == 0
    assert choose(
        model,
        state(
            0,
            [{"type": 14}, {"type": 10, "area": 4, "index": 0}],
            active=641,
            bench=[1406],
        ),
    ) == [1]
    opts = [{"type": 3, "area": 5, "index": i} for i in range(2)]
    for kind, idx in [(5, 0), (8, 1)]:
        obs = state(21, opts, active=641, bench=[747, 1406], contextCard={"id": kind})
        assert choose(model, obs) == [idx]


def test_attack(model):
    opts = [{"type": 13, "attackId": k} for k in [101, 102]]
    for count, idx in [(1, 0), (6, 1)]:
        obs = state(0, opts, active=747, energies=[5] * count, bench=[641, 745])
        assert choose(model, obs) == [idx]
        obs["select"]["option"] = list(reversed(opts))
        assert choose(model, obs) == [1 - idx]
    opts = [{"type": 13, "attackId": k} for k in [1747, 1748]]
    assert choose(model, state(0, opts, active=1406, energies=[8] * 3 + [5] * 2)) == [1]


def test_identity_evidence():
    obs = state(0, [{"type": 13, "attackId": 123}], active=747, bench=[641, 745])
    after = state(0, [], active=747, bench=[641, 745])
    for m in after["current"]["players"][0]["bench"]:
        m["energies"] = [5]
    lines = [
        {"event": "decision", "player": 0, "obs": obs, "choice": [0]},
        {"event": "final", "obs": after},
    ]
    counts = Counter(observe_attacks(lines))
    assert counts == {("spread", 123): 1}
    assert not identify(counts)
    counts.update(observe_attacks(lines))
    assert identify(counts) == {"spread": 123}
    counts["damage", 123] += 1
    assert not identify(counts)


def test_empty_setup_slots(model):
    opts = [{"type": 3, "area": 2, "index": i} for i in range(2)]
    obs = state(2, opts, hand=[184, 639])
    for player in obs["current"]["players"]:
        player.update(active=[None], bench=[None])
    assert choose(model, obs) == [1]


@pytest.mark.parametrize("case", ["direct", "late", "other", "missing", "stale"])
def test_damage_window(case):
    obs = state(0, [{"type": 13, "attackId": 1079}], active=747)
    after = state(0, [], active=747)
    after["current"]["players"][1]["active"][0]["hp"] -= 20
    attack = {"type": 15, "cardId": 747, "attackId": 1079}
    damage = {"type": 16, "cardId": 849, "value": -20}
    end = {"type": 3}
    after["logs"] = {
        "direct": [attack, damage, end],
        "late": [attack, end, damage],
        "other": [attack, dict(damage, cardId=123), end],
        "missing": [],
        "stale": [attack, damage, end, dict(attack, attackId=1078), end],
    }[case]
    lines = [
        {"event": "decision", "player": 0, "obs": obs, "choice": [0]},
        {"event": "final", "obs": after},
    ]
    assert list(observe_attacks(lines)) == (
        [("damage", 1079)] if case == "direct" else []
    )


def test_blank_stages():
    from battery_challenge import blank_loss

    row = {
        "event": "decision",
        "player": 1,
        "obs": state(0, [{"type": 13}, {"type": 14}]),
        "choice": [1],
    }
    lines = [dict(row, player=0, choice=[0]), row, {"event": "result", "a_seat": 1}]
    game = {"flags": {"blank": 2}, "misses": {}}
    assert blank_loss(lines, game)["stage"] == "offered_never_selected"
    row["choice"] = [0]
    assert blank_loss(lines, game)["first_attack"] == 1
    assert blank_loss(lines[:1] + lines[-1:], game)["stage"] == "never_offered"
    assert blank_loss(lines, {"flags": {}}) is None
