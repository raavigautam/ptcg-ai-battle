"""Saved positions from the hand-read ladder losses of sub-v1 and sub-v2
(evals/error_analysis/2026-12-14_ladder-losses-hand-read.md).

Each test is marked xfail(strict=True) while the bug it records is still in `agent/main.py`.
The fix for each one goes in alone, behind an `AGENT_OFF` switch, and is A/B'd against v2
(scripts/rule_buildup.sh). A fix that makes a test pass turns the xfail into a failure, so
whoever lands it removes the marker in the same commit.
"""

import pytest
from test_positions import END, chosen, mon, obs, player, v1

OGERPON, HYDRAPPLE, FEZ_OPP = 96, 9002, 9003  # opponent cards: only their HP matters here
MEOWTH = 1071  # Meowth ex: in agent/deck.csv, missing from POKEMON
MEOWTH_ATTACK = 1546
M_EN, P_EN = 8, 5


def opp(active, bench=()):
    return player(active=active, bench=list(bench), idx=1)


def to_active(n):
    return [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(n)]


def test_promote_metagross_not_an_unready_skarmory():
    # ep130554964_g0 T6 (sub-v2): Skarmory ex (0 energy) was promoted over Metagross ex (M+P),
    # then knocked out for 3 prizes. Neither can attack; Metagross ex is one attach from it.
    me = player(bench=[mon(v1.METAGROSS, energies=[M_EN, P_EN]), mon(v1.SKARMORY)])
    them = opp(mon(HYDRAPPLE, hp=300, player=1))
    choice, reason = chosen(obs(me, them, to_active(2), context=v1.X_TO_ACTIVE))
    assert choice == [0], reason


def test_promote_beldum_not_an_unready_skarmory():
    # ep130558359_g0 T3 (sub-v2): Skarmory ex (0 energy) promoted over two Beldum, KO'd for 3.
    me = player(bench=[mon(v1.SKARMORY), mon(v1.BELDUM), mon(v1.BELDUM)])
    them = opp(mon(OGERPON, player=1))
    choice, reason = chosen(obs(me, them, to_active(3), context=v1.X_TO_ACTIVE))
    assert choice != [0], reason


@pytest.mark.xfail(strict=True, reason="Meowth ex has no POKEMON entry; any offered attack is taken")
def test_no_attack_that_leaves_us_with_no_pokemon():
    # ep130560830_g0 T5 (sub-v2): Meowth ex, our only Pokémon, attacked and the game ended
    # at once ("no Pokémon left in play"): its attack takes it out of play.
    me = player(active=mon(MEOWTH, hp=170, energies=[M_EN, M_EN, M_EN]))
    them = opp(mon(FEZ_OPP, hp=210, player=1))
    attack = {"type": v1.T_ATTACK, "attackId": MEOWTH_ATTACK}
    choice, reason = chosen(obs(me, them, [attack, END]))
    assert choice == [1], reason


@pytest.mark.xfail(strict=True, reason="Meowth ex has no POKEMON entry (opens Active by active_value 30 > Beldum 10)")
def test_meowth_ex_has_a_rules_entry():
    # ep130559280_g0 T0 (sub-v2): Meowth ex opened Active over Beldum and never attacked.
    # The v3 deck added it without a POKEMON entry (docs/lessons-learned.md).
    assert MEOWTH in v1.POKEMON


def test_promote_metang_not_an_unready_kangaskhan():
    # ep130544527_g1 T4 (sub-v1, same class): Kangaskhan ex (1 energy) promoted over Metang
    # and two Beldum, knocked out for 3. The rule covers every 3-prize Pokémon in POKEMON.
    me = player(bench=[mon(v1.METANG), mon(v1.BELDUM), mon(v1.KANGASKHAN, energies=[P_EN])])
    choice, reason = chosen(obs(me, opp(mon(OGERPON, player=1)), to_active(3), context=v1.X_TO_ACTIVE))
    assert choice == [0], reason


def test_ready_skarmory_still_promoted():
    # The rule only demotes a 3-prize Pokémon that can't attack: a powered Skarmory ex goes in.
    me = player(bench=[mon(v1.METANG), mon(v1.SKARMORY, energies=[M_EN, M_EN, M_EN])])
    choice, reason = chosen(obs(me, opp(mon(OGERPON, player=1)), to_active(2), context=v1.X_TO_ACTIVE))
    assert choice == [1], reason


def test_mega_promote_switch_off_restores_old_choice(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"mega_promote"})
    me = player(bench=[mon(v1.SKARMORY), mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(OGERPON, player=1)), to_active(2), context=v1.X_TO_ACTIVE))
    assert choice == [0], reason


def retreat():
    return {"type": v1.T_RETREAT}


def test_unready_skarmory_retreats_into_a_shield():
    # ep130554964_g0 T7 (sub-v2): Skarmory ex (0 energy) Active, free retreat offered, we ended
    # the turn; it was knocked out for 3 prizes. Latias ex in play: Skyliner makes it free.
    me = player(active=mon(v1.SKARMORY), bench=[mon(v1.METAGROSS, energies=[M_EN, P_EN]), mon(v1.LATIAS)])
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=300, player=1)), [retreat(), END]))
    assert choice == [0], reason


def test_skarmory_one_energy_short_stays_to_attack():
    # One attachment powers it this turn: attach rather than retreat.
    me = player(hand=[v1.E_METAL], active=mon(v1.SKARMORY, energies=[M_EN, M_EN]), bench=[mon(v1.LATIAS)])
    attach = {"type": v1.T_ATTACH, "index": 0, "inPlayArea": 4, "inPlayIndex": 0}
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=300, player=1)), [attach, retreat(), END]))
    assert choice == [0], reason


def test_no_mega_pivot_into_beldum_only():
    # A lone Beldum is no shield (70 HP, and it is the Metagross line).
    me = player(active=mon(v1.SKARMORY), bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=300, player=1)), [retreat(), END]))
    assert choice == [1], reason


def test_mega_pivot_switch_off_stays(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"mega_pivot"})
    me = player(active=mon(v1.SKARMORY), bench=[mon(v1.METAGROSS, energies=[M_EN, P_EN]), mon(v1.LATIAS)])
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=300, player=1)), [retreat(), END]))
    assert choice == [1], reason
