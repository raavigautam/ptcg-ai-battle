"""Saved positions for v5's fixes (docs/strategy/v5.md), taken from sub-v4's leaderboard
losses (evals/error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md).

Fix 1 `xboot_type`: X-Boot puts each energy where its type counts. The engine names the
energy being placed in `select.contextCard` (probe run 20261214-204838_06159757-a342-4f).
Fix 2 `paid_retreat`: pay a retreat cost when our Active does no damage to theirs.
Fix 3 `low_deck`: no deck-thinning plays with 8 or fewer cards left.
Fix 4 `crustle_keep`: against Crustle, Ultra Ball keeps Deoxys (else the last Metang).
"""

from test_positions import ATTACK, END, chosen, mon, obs, play, player, v1

M_EN, P_EN = 8, 5
HYDRAPPLE = 150


def opp(active, bench=()):
    return player(active=active, bench=list(bench), idx=1)


def lucario(hp=340):
    return mon(v1.MEGA_LUCARIO, hp=hp, player=1)


def crustle(hp=170):
    return mon(v1.CRUSTLE, hp=hp, player=1)


def active_opt():
    return {"type": v1.T_CARD, "area": 4, "index": 0, "inPlayArea": 4, "inPlayIndex": 0, "playerIndex": 0}


def bench_opt(i):
    return {"type": v1.T_CARD, "area": 5, "index": i, "inPlayArea": 5, "inPlayIndex": i, "playerIndex": 0}


def xboot(me, them, options, energy):
    o = obs(me, them, options, context=v1.X_ATTACH_TARGET)
    o["select"]["contextCard"] = {"id": energy, "serial": 999, "playerIndex": 0}
    return o


def retreat():
    return {"type": v1.T_RETREAT}


# ---------------------------------------------------------------- Fix 1: X-Boot energy types
def deoxys_vs_lucario():
    # ep130600923_g2 T7 (sub-v4, vs Mega Lucario ex): Deoxys (0 energy) Active, Metang just
    # evolved into Metagross ex on the bench. X-Boot put the Metal on Deoxys, which needs
    # three Psychic; Deoxys never attacked and was knocked out.
    return player(active=mon(v1.DEOXYS), bench=[mon(v1.METAGROSS)])


def test_x_boot_metal_not_on_deoxys():
    choice, reason = chosen(xboot(deoxys_vs_lucario(), opp(lucario()), [active_opt(), bench_opt(0)], M_EN))
    assert choice == [1], reason


def test_x_boot_psychic_on_deoxys():
    choice, reason = chosen(xboot(deoxys_vs_lucario(), opp(lucario()), [active_opt(), bench_opt(0)], P_EN))
    assert choice == [0], reason


def test_x_boot_switch_off_puts_metal_on_deoxys(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"xboot_type"})
    choice, reason = chosen(xboot(deoxys_vs_lucario(), opp(lucario()), [active_opt(), bench_opt(0)], M_EN))
    assert choice == [0], reason


def excadrill_board():
    # ep130600616_g0 T9 (sub-v4, vs Dragapult ex): Mega Excadrill ex benched with Psychic +
    # Metal got a second Psychic from X-Boot; it needs three Metal for Maximum Drilling and
    # never attacked. Here the Active can already attack, so only the bench is in question.
    return player(active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                  bench=[mon(v1.EXCADRILL, energies=[P_EN, M_EN]), mon(v1.METAGROSS, energies=[M_EN])])


def test_x_boot_psychic_not_on_excadrill_short_of_three_metal():
    choice, reason = chosen(xboot(excadrill_board(), opp(mon(HYDRAPPLE, hp=320, player=1)),
                                  [bench_opt(0), bench_opt(1)], P_EN))
    assert choice == [1], reason


def test_x_boot_psychic_on_excadrill_with_switch_off(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"xboot_type"})
    choice, reason = chosen(xboot(excadrill_board(), opp(mon(HYDRAPPLE, hp=320, player=1)),
                                  [bench_opt(0), bench_opt(1)], P_EN))
    assert choice == [0], reason


def test_x_boot_metal_on_excadrill():
    choice, reason = chosen(xboot(excadrill_board(), opp(mon(HYDRAPPLE, hp=320, player=1)),
                                  [bench_opt(0), bench_opt(1)], M_EN))
    assert choice == [0], reason


def test_x_boot_psychic_on_excadrill_once_it_has_three_metal():
    # The two extra Energy for 330 can be any type.
    me = player(active=mon(v1.METAGROSS, energies=[M_EN, P_EN, P_EN]),
                bench=[mon(v1.EXCADRILL, energies=[M_EN, M_EN, M_EN])])
    choice, reason = chosen(xboot(me, opp(mon(HYDRAPPLE, hp=320, player=1)), [active_opt(), bench_opt(0)], P_EN))
    assert choice == [1], reason


def test_energy_fit_typed_slots_first():
    assert v1.energy_fit(mon(v1.LATIAS), v1.M) == 1  # fills Latias ex's Colorless slot
    assert v1.energy_fit(mon(v1.METAGROSS), v1.P) == 1  # Metal + Psychic arrive one at a time
    assert v1.energy_fit(mon(v1.DEOXYS), v1.M) == 0
    assert v1.energy_fit(mon(v1.EXCADRILL, energies=[M_EN]), v1.P) == 0
    assert v1.energy_fit(mon(v1.LATIAS, energies=[P_EN, P_EN]), v1.M) == 1
    assert v1.energy_fit(mon(v1.GENESECT, energies=[M_EN]), v1.M) == 2
    assert v1.energy_fit(mon(v1.METAGROSS, energies=[M_EN]), v1.P) == 1
    assert v1.energy_fit(mon(v1.DEOXYS, energies=[P_EN] * 3), v1.M) == 1  # extra Energy for the bench hit
    assert v1.energy_fit(mon(v1.DEOXYS, energies=[P_EN] * 5), v1.M) == 0


# ---------------------------------------------------------------- Fix 2: paid retreat
def walled():
    # ep130599991_g0 T8 (sub-v4, vs Crustle): Metagross ex Active (3 energies, retreat 3) does
    # 0 to Crustle; Deoxys benched with Psychic x3 + 2. We attacked for 0 on 8 turns.
    return player(active=mon(v1.METAGROSS, hp=320, energies=[M_EN, P_EN, M_EN]),
                  bench=[mon(v1.METAGROSS), mon(v1.LATIAS), mon(v1.BELDUM),
                         mon(v1.DEOXYS, energies=[P_EN, P_EN, M_EN, M_EN, P_EN])])


def test_pays_retreat_into_deoxys_when_walled():
    choice, reason = chosen(obs(walled(), opp(crustle()), [retreat(), ATTACK, END]))
    assert choice == [0], reason


def test_paid_retreat_switch_off_attacks_for_zero(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"paid_retreat"})
    choice, reason = chosen(obs(walled(), opp(crustle()), [retreat(), ATTACK, END]))
    assert choice == [1], reason


def test_no_paid_retreat_when_the_active_does_damage():
    me = walled()
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=330, player=1)), [retreat(), ATTACK, END]))
    assert choice == [1], reason


# ---------------------------------------------------------------- Fix 3: low deck
def test_no_lillie_with_eight_cards_left():
    # ep130599991_g1 T23 (sub-v4): Lillie's Determination and two Ultra Balls at 9 cards; the
    # deck ran out on turn 26.
    me = player(hand=[v1.LILLIE, v1.E_METAL], active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]), deck=8)
    choice, reason = chosen(obs(me, opp(crustle()), [play(0), END]))
    assert choice == [1], reason


def test_lillie_with_a_full_deck():
    me = player(hand=[v1.LILLIE, v1.E_METAL], active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]), deck=30)
    choice, reason = chosen(obs(me, opp(crustle()), [play(0), END]))
    assert choice == [0], reason


def test_no_ultra_ball_with_eight_cards_left():
    me = player(hand=[v1.ULTRA_BALL, v1.E_METAL, v1.E_METAL, v1.E_PSYCHIC],
                active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]), bench=[mon(v1.BELDUM)], deck=8)
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=330, player=1)), [play(0), END]))
    assert choice == [1], reason


# ---------------------------------------------------------------- Fix 4: keep Deoxys vs Crustle
def test_ultra_ball_keeps_deoxys_against_crustle():
    me = player(hand=[v1.DEOXYS, v1.E_METAL, v1.NIGHT_STRETCHER],
                active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]))
    discard = [{"type": v1.T_CARD, "area": 2, "index": i, "playerIndex": 0} for i in range(3)]
    choice, reason = chosen(obs(me, opp(crustle()), discard, context=v1.X_DISCARD, minc=2, maxc=2))
    assert 0 not in choice, reason
