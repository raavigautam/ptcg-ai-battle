"""Agent checks. The first group runs anywhere (CI included); the engine group needs data/."""

import importlib.util
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "agent" / "main.py"
ENGINE = ROOT / "data" / "local"


def load_agent():
    """Import main.py normally, to reach its helpers."""
    spec = importlib.util.spec_from_file_location("agent_main", AGENT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_like_kaggle():
    """Load main.py the way Kaggle does: exec() without __file__, last callable wins."""
    code = compile(AGENT.read_text(), str(AGENT), "exec")
    env = {}
    exec(code, env)  # noqa: S102 - same loading as Kaggle, own agent files only
    return env, [v for v in env.values() if callable(v)][-1]


def fake_obs(n_options, min_count, max_count):
    return {"select": {"option": [{"type": 3}] * n_options, "minCount": min_count, "maxCount": max_count},
            "logs": [], "current": {}}


def test_main_imports():
    load_agent()


def test_loads_the_kaggle_way():
    env, fn = load_like_kaggle()
    assert fn is env["agent"], "agent() must be the last function or class defined in main.py"
    deck = fn({"select": None, "logs": [], "current": None}, {"__raw_path__": str(AGENT)})
    assert len(deck) == 60
    obs = fake_obs(5, 1, 2)
    assert len(fn(obs, {"__raw_path__": str(AGENT)})) in (1, 2)


def test_deck_has_60_cards():
    deck = load_agent().agent({"select": None, "logs": [], "current": None})
    assert len(deck) == 60 and all(isinstance(c, int) for c in deck)


@pytest.mark.parametrize("n,lo,hi", [(1, 1, 1), (5, 0, 1), (5, 1, 1), (6, 2, 3), (4, 0, 4), (3, 0, 0)])
def test_choices_always_valid(n, lo, hi):
    mod = load_agent()
    for _ in range(200):
        choice = mod.agent(fake_obs(n, lo, hi))
        assert mod.is_valid(choice, fake_obs(n, lo, hi)["select"]), choice


def test_falls_back_when_strategy_crashes(monkeypatch):
    mod = load_agent()
    monkeypatch.setattr(mod, "choose", lambda obs: 1 / 0)
    obs = fake_obs(4, 1, 2)
    assert mod.is_valid(mod.agent(obs), obs["select"])
    assert mod.LAST_REASON.startswith("fallback")


@pytest.mark.skipif(not (ENGINE / "cg").exists(), reason="engine not built (needs data/)")
def test_full_games_against_engine():
    sys.path.insert(0, str(ENGINE))
    from cg import game

    mod = load_agent()
    deck = mod.agent({"select": None, "logs": [], "current": None})
    random.seed(0)
    for _ in range(20):
        obs, start = game.battle_start(deck, deck)
        assert obs is not None, f"deck rejected: {start.errorType}"
        try:
            while obs["current"]["result"] < 0:
                obs = game.battle_select(mod.agent(obs))
                assert not mod.LAST_REASON.startswith("fallback"), mod.LAST_REASON
        finally:
            game.battle_finish()
