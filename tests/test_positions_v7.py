"""v7 step 2 (docs/strategy/v7.md): the v6 rules as a stateless search policy, and per-game
memory that resets on a new game of the match (`round_reset`).

Kaggle asks for the deck once per match and keeps the agent's module for all three games
(evals/2026-12-15_v7-smoke.md), so v1-v6 carried last game's turn, prize count and pending
hit into the next game. Walls (their cards our attacks can't damage) stay for the match.
"""

from test_positions import ATTACK, END, chosen, mon, obs, player, v1

M_EN, P_EN = 8, 5
WALL = 9001  # a wall seen earlier in the match
TARGET = 9002  # what game 1 attacks last


def gross():
    return mon(v1.METAGROSS, hp=340, energies=[M_EN, M_EN, P_EN])


def game_one_end():
    """Late in game 1: a wall is known and a hit is pending."""
    me = player(active=gross(), bench=[mon(v1.BELDUM)])
    them = player(active=mon(TARGET, hp=110, player=1), idx=1)
    chosen(obs(me, them, [ATTACK, END], turn=20, round=1),
           memory={"walls": {(WALL, True)}, "item_lock_turn": 20, "round": 1})
    assert v1._memory["hit"] is not None
    return me, them


def test_new_round_resets_per_game_memory_and_keeps_walls():
    me, them = game_one_end()
    v1.choose(obs(me, them, [ATTACK, END], turn=2, round=2))
    m = v1._memory
    assert m["round"] == 2 and m["turn"] == 2
    assert m["item_lock_turn"] is None and m["ko_last_turn"] is False
    assert m["walls"] == {(WALL, True)}


def test_without_a_round_the_turn_going_back_starts_a_new_game():
    me, them = game_one_end()
    v1._memory["round"] = None
    v1.choose(obs(me, them, [ATTACK, END], turn=2))
    assert v1._memory["item_lock_turn"] is None and v1._memory["walls"] == {(WALL, True)}


def test_a_round_that_never_changes_still_resets_on_the_turn_going_back():
    me, them = game_one_end()  # round 1
    v1.choose(obs(me, them, [ATTACK, END], turn=2, round=1))
    assert v1._memory["item_lock_turn"] is None and v1._memory["walls"] == {(WALL, True)}


def test_round_reset_switch_off_keeps_last_games_memory(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"round_reset"})
    me, them = game_one_end()
    v1.choose(obs(me, them, [ATTACK, END], turn=2, round=2))
    assert v1._memory["item_lock_turn"] == 20


def test_decide_matches_choose_and_leaves_live_memory_alone():
    me, them = game_one_end()
    live = v1.memory_copy()
    o = obs(me, them, [ATTACK, END], turn=22, round=1)
    mine = v1.memory_copy()
    choice, _ = v1.decide(o, mine)
    assert v1._memory == live  # the search's memory changed, the live one did not
    assert mine != live  # check_hit ran on the copy
    assert choice == v1.choose(o)[0]


def test_memory_copy_is_deep():
    v1._memory.update(walls={(WALL, True)}, hit={"turn": 1, "id": WALL})
    c = v1.memory_copy()
    c["walls"].add((1, False))
    c["hit"]["turn"] = 9
    assert v1._memory["walls"] == {(WALL, True)} and v1._memory["hit"]["turn"] == 1
