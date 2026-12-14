"""Saved positions for v3, from the sub-v1 leaderboard losses
(evals/error_analysis/2026-12-14_sub-v1-ladder-losses.md and the Gemini reviews).
Card effects behind each rule were checked against the card text on Railway
(run 20261214-070137_5317b047-0f87-47)."""

from test_positions import ATTACK, END, chosen, mon, obs, play, player, v1

OGERPON, YANMA = 96, 9001  # Yanma: any non-ex Pokémon the opponent benches


def opp(active, bench=()):
    return player(active=active, bench=list(bench), idx=1)


def retreat():
    return {"type": v1.T_RETREAT}


def evolve(i, area=5, at=0):
    return {"type": v1.T_EVOLVE, "index": i, "inPlayArea": area, "inPlayIndex": at}


def test_boss_around_crustle():
    # ep130539468_g1 T24: ready Latias ex can't hurt Crustle; Boss's Orders the bench instead.
    me = player(hand=[v1.BOSS], active=mon(v1.LATIAS, energies=[5, 5, 5]), bench=[mon(v1.BELDUM)])
    them = opp(mon(v1.CRUSTLE, player=1), [mon(YANMA, hp=70, player=1)])
    choice, reason = chosen(obs(me, them, [play(0), ATTACK, END]))
    assert choice == [0], reason


def test_no_damage_to_crustle_from_ex():
    crustle = mon(v1.CRUSTLE, player=1)
    assert v1.damage(v1.METAGROSS, crustle, None) == 0
    assert v1.damage(v1.METANG, crustle, None) == 70


def test_keep_a_metang_against_crustle():
    me = player(hand=[v1.METAGROSS], active=mon(v1.METAGROSS, energies=[8, 8, 5]), bench=[mon(v1.METANG)])
    them = opp(mon(v1.CRUSTLE, player=1))
    choice, reason = chosen(obs(me, them, [evolve(0), END]))
    assert choice == [1], reason


def test_never_promote_unpowered_kangaskhan():
    # ep130537424_g0 T8: Kangaskhan ex (0 energy) was promoted and KO'd for 3 prizes.
    me = player(bench=[mon(v1.KANGASKHAN), mon(v1.SKARMORY, energies=[5]), mon(v1.LATIAS, energies=[5]),
                       mon(v1.FEZANDIPITI), mon(v1.BELDUM)])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(5)]
    choice, reason = chosen(obs(me, opp(mon(OGERPON, player=1)), options, context=v1.X_TO_ACTIVE))
    assert choice != [0], reason


def test_pivot_unpowered_kangaskhan_out():
    me = player(active=mon(v1.KANGASKHAN), bench=[mon(v1.LATIAS), mon(v1.METAGROSS)])
    choice, reason = chosen(obs(me, opp(mon(OGERPON, player=1)), [retreat(), END]))
    assert choice == [0], reason


def test_retreat_into_skarmory_for_the_knockout():
    # ep130537424_g2 T13: Metagross ex (200) can't KO Ogerpon ex (210); Skarmory ex (220) can.
    me = player(active=mon(v1.METAGROSS, energies=[8, 8, 5]),
                bench=[mon(v1.SKARMORY, energies=[8, 8, 5]), mon(v1.LATIAS)], prizes=2)
    choice, reason = chosen(obs(me, opp(mon(OGERPON, hp=210, player=1)), [retreat(), ATTACK, END]))
    assert choice == [0], reason


def test_no_retreat_into_beldum_for_chip_damage():
    # ep130537113_g0 T7: Latias ex retreated into a 70-HP Beldum to hit for 30.
    me = player(active=mon(v1.LATIAS, energies=[8, 5]), bench=[mon(v1.BELDUM, energies=[8, 8])])
    choice, reason = chosen(obs(me, opp(mon(9002, hp=140, player=1)), [retreat(), END]))
    assert choice == [1], reason


def test_lillie_under_budew_item_lock():
    # ep130538965_g0 T9: Item-locked, holding Lillie's Determination, passed 5 turns.
    me = player(hand=[v1.LILLIE, v1.RARE_CANDY, v1.METAGROSS, v1.JUDGE], active=mon(v1.LATIAS),
                bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(v1.BUDEW, player=1)), [play(0), play(3), END]))
    assert choice == [0], reason


def test_item_lock_detected_when_rare_candy_is_not_offered():
    me = player(hand=[v1.LILLIE, v1.RARE_CANDY, v1.METAGROSS], active=mon(v1.LATIAS), bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [play(0), END]))
    assert choice == [0], reason


def test_no_second_latias_when_one_is_active():
    # ep130538352_g0 T4: benched a 2nd Latias ex while one was Active.
    me = player(hand=[v1.LATIAS], active=mon(v1.LATIAS), bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [play(0), END]))
    assert choice == [1], reason


def test_fezandipiti_only_after_a_knockout():
    me = player(hand=[v1.FEZANDIPITI], active=mon(v1.METAGROSS), bench=[mon(v1.BELDUM)])
    o = obs(me, opp(mon(9003, player=1)), [play(0), END])
    assert chosen(o)[0] == [1]
    assert chosen(o, memory={"turn": 4, "opp_prizes": 6, "ko_last_turn": True})[0] == [0]


def test_bench_clefairy_against_dragapult():
    # ep130538965_g1 T13: Clefairy ex sat in hand against Dragapult ex.
    me = player(hand=[v1.CLEFAIRY], active=mon(v1.LATIAS), bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(121, hp=320, player=1)), [play(0), END]))
    assert choice == [0], reason
    assert v1.damage(v1.LATIAS, mon(121, hp=320, player=1), v1.Board(obs(
        player(active=mon(v1.LATIAS), bench=[mon(v1.CLEFAIRY)]), opp(mon(121, player=1)), [END]))) == 400


def test_no_ultra_ball_for_basics_with_a_full_bench():
    # Latias ex isn't in play, so v2 searched for it even with no room to bench it.
    bench = [mon(v1.BELDUM), mon(v1.METANG), mon(v1.FEZANDIPITI), mon(v1.GENESECT), mon(v1.SKARMORY)]
    me = player(hand=[v1.ULTRA_BALL, v1.JUDGE, v1.E_METAL, v1.METAGROSS], active=mon(v1.KANGASKHAN), bench=bench)
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [play(0), END]))
    assert choice == [1], reason


def test_skarmory_does_not_target_benched_tera():
    me = player(active=mon(v1.SKARMORY, energies=[8, 8, 5]))
    them = opp(mon(9003, hp=300, player=1), [mon(OGERPON, hp=10, player=1), mon(YANMA, hp=70, player=1)])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 1} for i in range(2)]
    choice, reason = chosen(obs(me, them, options, context=v1.X_TARGET))
    assert choice == [1], reason


# ---- owner's v3 guardrails (2026-12-14), each switchable with AGENT_OFF for the A/B


def test_judge_when_opponent_is_two_prizes_from_winning():
    me = player(hand=[v1.JUDGE, v1.E_METAL, v1.POKE_PAD, v1.E_PSYCHIC], active=mon(v1.METAGROSS))
    them = player(active=mon(9003, player=1), prizes=2, idx=1)
    choice, reason = chosen(obs(me, them, [play(0), END]))
    assert choice == [0], reason


def test_judge_when_opponent_hand_is_big():
    me = player(hand=[v1.JUDGE, v1.E_METAL, v1.POKE_PAD, v1.E_PSYCHIC, v1.ULTRA_BALL], active=mon(v1.METAGROSS))
    them = player(hand=[1] * 8, active=mon(9003, player=1), idx=1)
    choice, reason = chosen(obs(me, them, [play(0), END]))
    assert choice == [0], reason


def test_no_judge_that_shuffles_away_the_combo():
    me = player(hand=[v1.JUDGE, v1.RARE_CANDY, v1.METAGROSS], active=mon(v1.LATIAS), bench=[mon(v1.BELDUM)])
    them = player(active=mon(9003, player=1), prizes=2, idx=1)
    choice, reason = chosen(obs(me, them, [play(0), END]))
    assert choice == [1], reason


def test_never_promote_unpowered_metagross():
    # 3 retreat: an unpowered Metagross ex in the Active spot is stuck there.
    me = player(bench=[mon(v1.METAGROSS), mon(v1.GENESECT, energies=[8])])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(2)]
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), options, context=v1.X_TO_ACTIVE))
    assert choice == [1], reason


def test_no_fezandipiti_against_spread_with_a_full_hand():
    me = player(hand=[v1.FEZANDIPITI, v1.E_METAL, v1.POKE_PAD], active=mon(v1.METAGROSS), bench=[mon(v1.BELDUM)])
    o = obs(me, opp(mon(121, hp=320, player=1)), [play(0), END])
    assert chosen(o, memory={"turn": 4, "opp_prizes": 6, "ko_last_turn": True})[0] == [1]


def test_night_stretcher_takes_clefairy_against_dragapult():
    me = player(active=mon(v1.METAGROSS))
    me["discard"] = [{"id": c, "serial": 900 + i, "playerIndex": 0}
                     for i, c in enumerate([v1.E_METAL, v1.BELDUM, v1.CLEFAIRY])]
    options = [{"type": v1.T_CARD, "area": 3, "index": i, "playerIndex": 0} for i in range(3)]
    choice, reason = chosen(obs(me, opp(mon(121, hp=320, player=1)), options, context=v1.X_FROM_DISCARD))
    assert choice == [2], reason


def test_night_stretcher_takes_metang_against_crustle():
    me = player(active=mon(v1.METAGROSS), bench=[mon(v1.BELDUM)])
    me["discard"] = [{"id": c, "serial": 910 + i, "playerIndex": 0}
                     for i, c in enumerate([v1.E_METAL, v1.METANG, v1.LATIAS])]
    options = [{"type": v1.T_CARD, "area": 3, "index": i, "playerIndex": 0} for i in range(3)]
    choice, reason = chosen(obs(me, opp(mon(v1.CRUSTLE, player=1)), options, context=v1.X_FROM_DISCARD))
    assert choice == [1], reason


def test_x_boot_second_energy_follows_the_first():
    # The first X-Boot energy went to Genesect ex; the second follows it, even though
    # Skarmory ex would score higher on its own. (Scoring alone rarely splits them; the
    # lock is a safety net.)
    gen, sk = mon(v1.GENESECT), mon(v1.SKARMORY)
    me = player(active=mon(v1.METAGROSS, energies=[8, 8, 5]), bench=[gen, sk])
    options = [{"type": v1.T_CARD, "inPlayArea": 5, "inPlayIndex": i, "area": 5, "index": i, "playerIndex": 0}
               for i in range(2)]
    o = obs(me, opp(mon(9003, player=1)), options, context=v1.X_ATTACH_TARGET)
    assert chosen(o)[0] == [1]  # no lock yet: Skarmory ex
    choice, reason = chosen(o, memory={"xboot": (4, gen["serial"])})
    assert choice == [0], reason
