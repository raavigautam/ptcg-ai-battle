import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from battery_pilot import DECK, observe, prepare
from run_matches import Agent


def test_isolation(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    expected = Counter(map(int, DECK.read_text().split()))
    assert expected.total() == 60
    assert {i: expected[i] for i in (641, 747, 1406, 1123, 1182, 5, 8)} == {
        641: 3,
        747: 2,
        1406: 2,
        1123: 1,
        1182: 2,
        5: 10,
        8: 8,
    }
    for exc in (True, False):
        folder = tmp_path / str(exc)
        prepare(folder, exc)
        assert Counter(Agent(str(folder), 0).deck()) == expected
        policy = (
            ROOT
            / "agent"
            / ("move_models/ft-1406.npz" if exc else "policy_weights.npz")
        )
        assert (folder / "policy_weights.npz").read_bytes() == policy.read_bytes()
    assert Counter(Agent("agent", 1).deck()) != expected


def test_setup_and_attack():
    pl = {
        "active": [{"id": 1406, "energies": [8, 8, 8, 5, 5]}],
        "bench": [{"id": 641}],
        "prize": [0] * 6,
    }
    obs = {
        "current": {"turn": 4, "players": [{}, pl]},
        "select": {"context": 0, "option": [{"type": 13}]},
    }
    action = {
        "event": "decision",
        "player": 1,
        "obs": obs,
        "choice": [0],
        "reason": "policy",
    }
    stats = observe(
        [
            action,
            action,
            {"event": "final", "obs": obs},
            {"event": "result", "winner": 0, "a_seat": 1},
        ]
    )
    assert stats["loaded"] == stats["attacked"] == stats["blank"] == stats["early"] == 1
    assert stats["main"] == 2


def test_registered_transfer(tmp_path, monkeypatch):
    import json

    from v11_bundle import read_deck, transfer_errors

    monkeypatch.chdir(ROOT)
    index = json.loads((ROOT / "agent/move_models/index.json").read_text())
    for exc in (False, True):
        folder = tmp_path / str(exc)
        prepare(folder, exc)
        deck = read_deck(folder)
        assert not transfer_errors(folder, deck, index)
        assert transfer_errors(folder, deck[1:] + [9999], index)
        assert transfer_errors(folder, deck, {})
        (folder / "battery-policy.txt").write_text("849" if exc else "1406")
        assert transfer_errors(folder, deck, index)
        (folder / "battery-policy.txt").write_text("../unknown")
        assert transfer_errors(folder, deck, index)


def test_frozen_attack_encoder_collision():
    # Changing only attackId at a fixed option position leaves the V11.3 features identical.
    f = Agent(str(ROOT / "agent"), 0).module["policy_features"]
    if f is None:
        import pytest

        pytest.skip("V11 model unavailable")
    option = {"type": 13, "attackId": 100}
    active = {"id": 747, "hp": 360, "energies": [5]}
    obs = {
        "current": {"yourIndex": 0, "players": [{"active": [active]}, {}]},
        "select": {"option": [option, {"type": 14}], "context": 0},
    }
    before = f.option_features(obs, 0)
    option["attackId"] = 101
    assert before == f.option_features(obs, 0)
