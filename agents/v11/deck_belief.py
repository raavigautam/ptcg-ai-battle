"""v11 step 3a: reading the opponent's deck and hand (docs/strategy/v11.md 4.3).

Pure Python (math only), so the agent can use it later as is; the rates and the catalogue of
lists come from tools/opponent_model.py (daily data, numbers and card ids only).

Deck belief: a probability for each known 60-card list. Prior: how many seats played it in the
training days. Evidence, per game of the match: for every card id c, how many copies r_c the
opponent has shown (running maximum over the game: in play with energy, tools and earlier stages,
discard, face-up prizes, their Stadium) after n of their own turns. Under a list L holding k_c
copies, r_c ~ Binomial(k_c, q_c(n)), where q_c(n) is the learned chance that one copy of c is shown
by their n-th turn. So a card shown counts for the lists that hold it, and a card a list holds
many copies of but nobody has seen counts against that list (the "cards not played" evidence).
Showing more copies than L holds costs log(EPS) per extra copy, so a list one or two cards off
the real one keeps some weight. Games multiply (the deck is the same all match).

Hidden cards: for a list L, the unseen pool is L minus what has been shown. Uniform guess: each
unseen copy is in the hand with chance h / U (h hand size, U pool size). Behaviour weighting:
each copy of c starts at weight 1 and, for each of their past turns in which c was not played,
is multiplied by (1 - p_c * h_t / U_t): p_c is the learned chance a card held at the start of a
turn is played that turn, h_t / U_t the chance a given unseen copy was in hand then. A player who
never attached an energy probably holds none. Per-copy inclusion is then h * w_c / sum(u * w),
capped at 1 (a mean-field approximation of a weighted draw); P(c in hand) = 1 - (1 - pi_c)^u_c.
"""

import math

EPS = 0.02  # chance per copy of seeing a card the list doesn't have that many of (near lists)
Q_TURNS = 16  # q_c(n) is learned for n = 0 .. Q_TURNS - 1 own turns; later turns use the last
DEFAULT_Q = 0.15  # reveal rate of a card with no data
DEFAULT_P = 0.3  # play rate of a card with no data
TOP_LISTS = 20  # hand probabilities mix the most likely lists only


def counts(ids) -> dict:
    out: dict = {}
    for c in ids:
        if c is not None:
            out[c] = out.get(c, 0) + 1
    return out


def overlap(a: dict, b: dict) -> int:
    """Cards in common between two count dicts."""
    return sum(min(n, b.get(c, 0)) for c, n in a.items())


def _log_binom(k: int, r: int, q: float) -> float:
    """log P(r shown of k copies), each shown with chance q; r > k costs log(EPS) per extra copy."""
    q = min(max(q, 1e-4), 1 - 1e-4)
    extra = max(0, r - k)
    r = min(r, k)
    return (math.lgamma(k + 1) - math.lgamma(r + 1) - math.lgamma(k - r + 1)
            + r * math.log(q) + (k - r) * math.log(1 - q) + extra * math.log(EPS))


class Rates:
    """Learned reveal rates q_c(n) and play rates p_c, with defaults for unknown cards."""

    def __init__(self, reveal: dict | None = None, play: dict | None = None, default_q=None, default_p=DEFAULT_P):
        self.reveal = {int(c): list(v) for c, v in (reveal or {}).items()}
        self.play = {int(c): float(v) for c, v in (play or {}).items()}
        self.default_q = list(default_q) if default_q else [DEFAULT_Q] * Q_TURNS
        self.default_p = default_p

    def q(self, c, n: int) -> float:
        v = self.reveal.get(c, self.default_q)
        return v[min(max(n, 0), len(v) - 1)]

    def p(self, c) -> float:
        return self.play.get(c, self.default_p)

    def to_json(self) -> dict:
        return {"reveal": {str(c): v for c, v in self.reveal.items()}, "play": {str(c): v for c, v in self.play.items()},
                "default_q": self.default_q, "default_p": self.default_p}

    @classmethod
    def from_json(cls, d: dict) -> "Rates":
        return cls(d.get("reveal"), d.get("play"), d.get("default_q"), d.get("default_p", DEFAULT_P))


class DeckBelief:
    """Posterior over a catalogue of lists, from the cards shown in each game of the match."""

    def __init__(self, lists: list[dict], rates: Rates, prior_smooth: float = 1.0):
        """lists: [{"ids": [60 card ids], "seats": n, ...}]; prior proportional to seats + prior_smooth."""
        self.lists = [counts(d["ids"]) for d in lists]
        self.meta = lists
        self.rates = rates
        tot = sum(d.get("seats", 0) + prior_smooth for d in lists) or 1.0
        self.log_prior = [math.log((d.get("seats", 0) + prior_smooth) / tot) for d in lists]
        self.games: list[tuple[dict, int]] = []  # finished games: (shown counts, their own turns)
        self.current: tuple[dict, int] = ({}, 0)

    def observe(self, shown: dict, own_turns: int) -> None:
        """This game's evidence so far: cards shown (running maximum, id -> copies), their turns begun."""
        cur = dict(self.current[0])
        for c, n in shown.items():
            cur[c] = max(cur.get(c, 0), n)
        self.current = (cur, max(own_turns, self.current[1]))

    def end_game(self) -> None:
        if self.current[0]:
            self.games.append(self.current)
        self.current = ({}, 0)

    def log_like(self, i: int) -> float:
        lst, q = self.lists[i], self.rates.q
        total = 0.0
        for shown, n in [*self.games, self.current]:
            if not shown and n == 0:
                continue
            for c, k in lst.items():
                total += _log_binom(k, shown.get(c, 0), q(c, n))
            for c, r in shown.items():
                if c not in lst:
                    total += r * math.log(EPS)
        return total

    def log_post(self) -> list[float]:
        return [lp + self.log_like(i) for i, lp in enumerate(self.log_prior)]

    def probs(self) -> list[float]:
        lp = self.log_post()
        if not lp:
            return []
        m = max(lp)
        e = [math.exp(x - m) for x in lp]
        s = sum(e)
        return [x / s for x in e]

    def ranked(self, k: int | None = None) -> list[tuple[int, float]]:
        p = self.probs()
        order = sorted(range(len(p)), key=lambda i: -p[i])
        return [(i, p[i]) for i in order[:k]]


# ---------- hidden cards ----------

def pool(lst: dict, shown: dict) -> dict:
    """The unseen copies of a list once the shown cards are taken out."""
    out = {c: k - shown.get(c, 0) for c, k in lst.items()}
    return {c: n for c, n in out.items() if n > 0}


def behaviour_weights(unseen: dict, history: list[tuple[float, set]], rates: Rates) -> dict:
    """Per-copy weight of each unseen card: for every past turn (h/U then, cards played then) in which
    the card was not played, times (1 - p_c * h/U)."""
    w = {}
    for c in unseen:
        x = 1.0
        for frac, played in history:
            if c not in played:
                x *= max(1e-3, 1.0 - rates.p(c) * min(1.0, frac))
        w[c] = x
    return w


def hand_probs_list(lst: dict, shown: dict, hand: int, history=None, rates: Rates | None = None) -> dict:
    """P(at least one copy of c in their hand) for each unseen card of one list; uniform without
    history, behaviour-weighted with it."""
    unseen = pool(lst, shown)
    if hand <= 0 or not unseen:
        return {c: 0.0 for c in unseen}
    w = behaviour_weights(unseen, history, rates) if history and rates else {c: 1.0 for c in unseen}
    z = sum(n * w[c] for c, n in unseen.items()) or 1.0
    out = {}
    for c, n in unseen.items():
        pi = min(1.0, hand * w[c] / z)
        out[c] = 1.0 - (1.0 - pi) ** n
    return out


def hand_probs(belief: list[tuple[dict, float]], shown: dict, hand: int, history=None, rates=None) -> dict:
    """The mixture over lists (list counts, probability), renormalised over the lists given."""
    tot = sum(p for _, p in belief) or 1.0
    out: dict = {}
    for lst, p in belief:
        for c, x in hand_probs_list(lst, shown, hand, history, rates).items():
            out[c] = out.get(c, 0.0) + p / tot * x
    return out
