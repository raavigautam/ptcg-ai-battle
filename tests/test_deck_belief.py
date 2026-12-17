"""agent/deck_belief.py (v11 step 3a): deck belief from shown cards, hidden-hand probabilities."""

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))
import deck_belief as db

# Two lists that share 50 cards: A plays 4x card 1, B plays 4x card 2.
BASE = [9] * 50
A = BASE + [1] * 4 + [3] * 6
B = BASE + [2] * 4 + [3] * 6
RATES = db.Rates({1: [0.5] * db.Q_TURNS, 2: [0.5] * db.Q_TURNS}, {}, [0.2] * db.Q_TURNS)


def belief(seats_a=10, seats_b=10):
    return db.DeckBelief([{"ids": A, "seats": seats_a}, {"ids": B, "seats": seats_b}], RATES)


def test_prior_follows_seats():
    p = belief(30, 10).probs()
    assert abs(p[0] - 31 / 42) < 1e-9


def test_a_revealed_card_picks_its_list():
    b = belief(10, 30)
    b.observe({1: 1}, 2)
    assert b.ranked(1)[0][0] == 0


def test_cards_not_played_count_against_a_list():
    b = belief()
    b.observe({9: 5}, 6)  # many turns, shared cards only: neither 1 nor 2 seen
    p0 = b.probs()
    assert abs(p0[0] - 0.5) < 1e-9  # symmetric so far
    b2 = db.DeckBelief([{"ids": A, "seats": 10}, {"ids": BASE + [3] * 10, "seats": 10}], RATES)
    b2.observe({9: 5}, 6)
    p = b2.probs()
    assert p[1] > 0.8  # 4 copies of card 1 never shown by turn 6 makes list A unlikely


def test_more_copies_than_a_list_holds_is_penalised_not_impossible():
    b = belief()
    b.observe({1: 5}, 3)  # one more than A holds
    p = b.probs()
    assert p[0] > p[1] > 0


def test_games_add_up_across_the_match():
    b = belief(10, 30)
    b.observe({1: 1}, 2)
    b.end_game()
    b.observe({9: 3}, 1)  # game 2 shows nothing new
    assert b.ranked(1)[0][0] == 0
    assert len(b.games) == 1


def test_uniform_hand_probs_and_exclusion_of_shown_cards():
    lst = db.counts(A)
    p = db.hand_probs_list(lst, {1: 4}, 6)
    assert 1 not in p  # all copies shown
    # 56 unseen, 6 in hand: per copy 6/56
    assert abs(p[3] - (1 - (1 - 6 / 56) ** 6)) < 1e-9


def test_behaviour_lowers_cards_they_would_have_played():
    lst = db.counts(A)
    rates = db.Rates({}, {1: 0.9, 3: 0.0, 9: 0.0})
    hist = [(0.2, set()), (0.2, set())]  # two turns, nothing played
    u = db.hand_probs_list(lst, {}, 6)
    w = db.hand_probs_list(lst, {}, 6, hist, rates)
    assert w[1] < u[1] and w[9] > u[9]
    expected = sum(n * (1 - (1 - x) ** (1 / n)) for c, n, x in [(c, lst[c], w[c]) for c in w])
    assert abs(expected - 6) < 0.2  # expected hand size kept (mean field)


def test_mixture_weights_lists():
    p = db.hand_probs([(db.counts(A), 0.75), (db.counts(B), 0.25)], {}, 7)
    assert p[1] > p[2] > 0
    assert math.isclose(p[1] / p[2], 3.0, rel_tol=1e-9)


def test_rates_round_trip():
    r = db.Rates.from_json(RATES.to_json())
    assert r.q(1, 3) == 0.5 and r.q(7, 99) == 0.2 and r.p(5) == db.DEFAULT_P
