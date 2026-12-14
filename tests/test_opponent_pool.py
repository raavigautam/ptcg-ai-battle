"""Opponent pool and builder: deck bookkeeping and Gemini answer parsing (no data/ needed)."""

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import opponent_builder
import opponent_pool


def test_add_deck_skips_duplicates_and_bad_sizes(tmp_path, monkeypatch):
    monkeypatch.setattr(opponent_pool, "POOL", tmp_path)
    pool = {"decks": []}
    deck = list(range(1, 61))
    assert opponent_pool.add_deck(pool, "ladder Someone!", deck, "ladder: Someone (2 episodes)")
    assert not opponent_pool.add_deck(pool, "ladder other", list(reversed(deck)), "ladder: other")
    assert not opponent_pool.add_deck(pool, "short", deck[:59], "ladder: x")
    assert pool["decks"][0]["file"] == "ladder-someone.csv"
    assert (tmp_path / "ladder-someone.csv").read_text().split() == [str(c) for c in deck]
    opponent_pool.save_pool(pool)
    assert json.loads((tmp_path / "pool.json").read_text())["decks"][0]["held_out"] is False


def test_parse_decks_takes_the_json_list():
    text = 'Here you go:\n```json\n[{"name": "Swarm", "cards": [{"count": 4, "name": "Dhelmise"}]}, {"x": 1}]\n```'
    decks = opponent_builder.parse_decks(text)
    assert [d["name"] for d in decks] == ["Swarm"]
    assert opponent_builder.parse_decks("no list here") == []


def test_pilot_takes_the_first_options():
    spec = importlib.util.spec_from_file_location("pilot", ROOT / "agents" / "pilot" / "main.py")
    pilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)
    obs = {"select": {"option": [{}, {}, {}], "minCount": 2, "maxCount": 3}}
    assert pilot.agent(obs) == [0, 1]
