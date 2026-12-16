"""PTCG agent entry point (Kaggle `cabt` environment). v9: v6's rules + 2-ply search + policy prior.

v6's rules choose every move; at high-leverage single picks, a search through the engine's
forward model (search_core.py, docs/strategy/v7.md "Step 3 design") may replace it.
v9 (docs/strategy/v9.md): a learned policy prior (policy_model.py, policy_weights.npz) picks the
search's candidates and plays our single picks inside its rollouts; without the weights (or with
AGENT_OFF=policy_model) the agent is v8.

Kaggle calls `agent(obs)` once per decision:
- First call of each match (best of 3; the module lasts all three games): `obs["select"]` is
  None and the agent returns its 60-card deck.
- After that: return a list of option indices for `obs["select"]["option"]`, of length
  between `minCount` and `maxCount`, with no duplicates.

Any invalid answer or exception loses the whole best-of-3 match, so `agent()` always
falls back to a valid answer.

How Kaggle loads this file (kaggle_environments/agent.py), and what it means here:
- It runs the source with exec() in an empty namespace: no __file__, no __name__.
- The agent is the LAST function or class defined in the file, so `agent` must stay last.
- This folder is on sys.path only while the file loads, so import everything at the top,
  never inside agent().
- It calls agent(obs, configuration), and configuration["__raw_path__"] is this file's path.

Strategy (docs/deck.md, "Play rules"): every main-phase option gets a score and the best
one is played, until only END (or an attack) is left. Setup and search choices rank cards
by what the board is missing. The game plan: bench Beldum, Latias ex and Mega Kangaskhan
ex early; Rare Candy into Steven's Metagross ex; X-Boot energy onto the attacker; pivot
for free with Latias ex (Basics have no retreat cost); attack every turn.
v2 (evals/error_analysis/2026-12-14_v1-vs-first.md): the first turn sets up the
second-turn Metagross ex (search Rare Candy and Metagross ex as soon as a Beldum is in
play or in hand, keep them), energy is attached last and to the next attacker, X-Boot
spreads instead of stacking, Latias ex stays on the bench, and the ready attacker gets
into the Active spot.
v3 (evals/error_analysis/2026-12-14_sub-v1-ladder-losses.md and the Gemini reviews of the
leaderboard losses, claims checked against the card text): Crustle and benched Tera
Pokémon take no damage from us, so we gust around them and keep a Metang; an unpowered
Mega Kangaskhan ex (3 prizes) is never promoted and is pivoted out; we retreat into a
bench attacker that knocks out what the Active can't; Lillie's Determination is played
under Budew's Item lock; Clefairy ex is benched against Dragapult; no duplicate Basics;
Fezandipiti ex only after a knockout; Ultra Ball isn't played for Basics with a full
bench; Boss's Orders, Petrel and Energy Recycler are kept from discards.
v4 (docs/strategy/v4.md, card claims checked on Railway): Mega Excadrill ex (3 prizes,
retreat 4) evolves from Drilbur on the bench only and is charged with X-Boot to 5 Energy
(330 damage); it is never promoted unready. When the opponent's Active is weak to Psychic
(Mega Lucario ex, or a Dragon under Fairy Zone) and a Psychic attacker of ours can knock it
out, that attacker gets the energy. 2 Deoxys (CRI 32, not an ex) hit Crustle. Four v3
rules that lost alone to v2 are gone (Ultra Ball with a full bench, Beldum only for a
knockout, no duplicate Basics in play, X-Boot lock). Meowth ex has a rules entry.
v4.1 (docs/strategy/v4.1.md): the Beldum engine comes first. Drilbur and Deoxys are benched,
searched and fetched by Poffin only once two Beldum lines are in play (Deoxys earlier against
Crustle or Mega Lucario ex), and Deoxys gets energy only in those matchups (`engine_first`).
Mega Excadrill ex evolves before X-Boot fires, and Night Stretcher for a key Pokémon is
played before the attack (`priority_fix`).
v5 (docs/strategy/v5.md, from sub-v3 / sub-v4's leaderboard losses): X-Boot puts each energy
where its type counts, read from `select.contextCard` (`xboot_type`); a walled Active pays its
retreat into a bench attacker that does damage (`paid_retreat`); no Lillie's Determination,
Ultra Ball, Poké Pad or Flip the Script with 8 or fewer cards in the deck (`low_deck`); against
Crustle, Ultra Ball keeps Deoxys or the last Metang (`crustle_keep`).
v6 (docs/strategy/v6.md, from sub-v5's leaderboard losses): a Pokémon that keeps its HP after
our attack is a wall for the rest of the game, whatever its card (`seen_wall`: damage() reads
0, so paid retreat, Boss's Orders at 86 and Deoxys as attacker follow); against any wall Ultra
Ball keeps Deoxys and Metang and Night Stretcher brings them back (`keep_nonex`); Energy
Recycler at 93 when one energy type is down to 1 in the deck with 2+ discarded
(`recycler_type`); a ready Active the engine offers no attack (Latias ex after Eon Blade)
counts as unable to attack when deciding to retreat (`attack_lock`). Deck: 9 Metal, 2 Deoxys.
This file reads the observation as a plain dict and doesn't import the engine's `cg`
package, so it loads on CI without `data/`.
"""

import copy
import os
import random
import time

try:  # v7 search core, next to this file (agent/search_core.py); absent in old copies
    import search_core
except ImportError:
    search_core = None
try:  # v9 policy prior (numpy), next to this file; absent in old copies and on CI without numpy
    import policy_features
    import policy_model
except ImportError:
    policy_features = policy_model = None

KAGGLE_AGENT_DIR = "/kaggle_simulations/agent"

# Why the last move was chosen. The local match runner writes it into replays.
LAST_REASON = ""
# v9: the search run for the last move (candidates, mean leaf scores, v6's move), or None.
# tools/run_matches.py keeps it in the replay as the teacher for tools/train_deck_policy.py.
LAST_SEARCH = None

# Answer to "go first?". v2 goes first: v2 going first beat v2 going second 57.2% ± 3.1%
# over 1000 matches (run 20261214-054307_744ca2d0-2c73-4c).
GO_FIRST = True

_deck_cache = None

# Rules switched off, for A/B tests only (e.g. AGENT_OFF=kanga_pivot,fez_ko on Railway).
# Kaggle never sets it, so a submission always runs every rule.
OFF = set(filter(None, os.environ.get("AGENT_OFF", "").split(",")))

# ---------------------------------------------------------------- card knowledge
# Our deck (decks/metal_toolbox.txt). Numbers are from the competition card list.
BELDUM, METANG, METAGROSS = 639, 640, 641
KANGASKHAN, SKARMORY, CLEFAIRY, GENESECT, LATIAS, FEZANDIPITI = 756, 1064, 272, 547, 184, 140
LILLIE, PETREL, BOSS, JUDGE = 1227, 1219, 1182, 1213
ULTRA_BALL, RARE_CANDY, POKE_PAD, POFFIN = 1121, 1079, 1152, 1086
ENERGY_RECYCLER, NIGHT_STRETCHER, TROLLEY, FULL_METAL_LAB = 1139, 1097, 1126, 1244
E_PSYCHIC, E_METAL = 5, 8
DRILBUR, EXCADRILL, DEOXYS, MEOWTH = 1387, 1406, 1304, 1071  # v4 deck (Meowth ex: v3 deck)
BASIC_ENERGY = {3: "W", 5: "P", 8: "M"}  # card id -> energy type

# Energy type numbers in `energies`: index into this string (C=0 ... M=8).
TYPES = "CGRWLPFDMNRT"
C, P, M = 0, 5, 8

# id: hp, type, stage (0 basic), retreat, attack cost, damage, prizes when knocked out
POKEMON = {
    BELDUM: (70, M, 0, 1, (M, C), 30, 1),
    METANG: (100, M, 1, 2, (M, C), 70, 1),
    METAGROSS: (340, M, 2, 3, (M, C, C), 200, 2),
    KANGASKHAN: (300, C, 0, 3, (C, C, C), 250, 3),  # 200 + 50 per heads; ~250 on average
    SKARMORY: (260, M, 0, 0, (M, M, C), 220, 3),  # Sonic Ripper: 220 to any target
    CLEFAIRY: (190, P, 0, 1, (P, C), 20, 2),  # +20 per benched Pokémon (both sides)
    GENESECT: (220, M, 0, 2, (M, M, C), 150, 2),
    LATIAS: (210, P, 0, 2, (P, P, C), 200, 2),
    FEZANDIPITI: (210, 7, 0, 1, (C, C, C), 100, 2),
    DRILBUR: (70, 6, 0, 2, (C, C, C), 50, 1),  # Fighting: X-Boot can't attach to it
    EXCADRILL: (340, M, 1, 4, (M, M, M), 200, 3),  # Maximum Drilling: +130 with 2 extra Energy
    DEOXYS: (120, P, 0, 2, (P, P, P), 120, 1),  # Psyspear: +120 to the bench with 2 extra Energy
    MEOWTH: (170, C, 0, 1, (C, C, C), 60, 2),  # Tuck Tail returns it to our hand
}
EXCADRILL_FULL = 5  # energies for Maximum Drilling's 330
UNDERMINE, MAXIMUM_DRILLING = 1747, 1748  # Mega Excadrill ex's attacks (ids from replays; Undermine did 90)
ATTACKER_RANK = {EXCADRILL: 110, DEOXYS: 50, DRILBUR: 4, METAGROSS: 100, SKARMORY: 90, GENESECT: 80, KANGASKHAN: 70, LATIAS: 60,
                 FEZANDIPITI: 30, CLEFAIRY: 20, METANG: 10, BELDUM: 5}
# Known opponent cards (the starter deck): weakness type and prizes.
WEAKNESS = {722: M, 723: M, 721: 4}
MEGA_LUCARIO = 678  # Mega Lucario ex: 340 HP, weak to {P} (card data, run 20261214-180937_940be13c-1c34-4d)
WEAKNESS[MEGA_LUCARIO] = P
OPP_PRIZES = {723: 3}
# Leaderboard opponents' cards (text checked on Railway, run 20261214-070137_5317b047-0f87-47).
CRUSTLE, DWEBBLE = 345, 344  # Mysterious Rock Inn: no damage from our Pokémon ex
BUDEW = 235  # Itchy Pollen: we can't play Items next turn
TERA_BENCH = {96, 121}  # Teal Mask Ogerpon ex, Dragapult ex: no damage while on the bench
DRAGONS = {121, 63}  # Dragapult ex, Raging Bolt ex ({N}); Clefairy ex's Fairy Zone makes them weak to {P}
# Spread and bench-snipe attackers: extra 2-prize support Pokémon on our bench are free
# prizes for them. Only Dragapult ex so far; Dusknoir and Alakazam ids still to be checked.
SPREAD = {121}
NON_EX = {BELDUM, METANG, DEOXYS, DRILBUR}  # our only Pokémon that can damage Crustle
ITEMS = {ULTRA_BALL, RARE_CANDY, POKE_PAD, POFFIN, ENERGY_RECYCLER, NIGHT_STRETCHER, TROLLEY}

# Memory. Kaggle requests the deck once per match and keeps this module for all three games,
# so per-game facts reset on a new `current.round` (v7 `round_reset`); `walls` (their cards our
# attacks can't damage) is about the opponent's deck and lasts the match.
PER_GAME = {"turn": None, "opp_prizes": None, "ko_last_turn": False, "item_lock_turn": None,
            "xboot": None, "hit": None, "clock": 0.0, "searches": 0}  # clock: our seconds this game; searches run
_memory = {**PER_GAME, "walls": set(), "round": None}
# v6 Fix 1 (`seen_wall`): an attack expected to do at least this much that leaves the target's
# HP unchanged marks the target's card as a wall (smaller hits could be undone by a Potion).
WALL_MIN_HIT = 50

# Main-phase option types.
T_NUMBER, T_YES, T_NO, T_CARD = 0, 1, 2, 3
T_PLAY, T_ATTACH, T_EVOLVE, T_ABILITY, T_RETREAT, T_ATTACK, T_END = 7, 8, 9, 10, 12, 13, 14
# Decision contexts.
X_MAIN, X_SETUP_ACTIVE, X_SETUP_BENCH, X_SWITCH, X_TO_ACTIVE, X_TO_BENCH = 0, 1, 2, 3, 4, 5
X_TO_HAND, X_DISCARD, X_FROM_DISCARD, X_TARGET = 7, 8, 9, 15
X_ATTACH_TARGET, X_PICK_FROM_DECK, X_PAY_ENERGY, X_EVOLVE_TARGET, X_COUNT, X_GO_FIRST = 21, 22, 30, 37, 38, 41
# Areas.
A_DECK, A_HAND, A_DISCARD, A_ACTIVE, A_BENCH, A_STADIUM = 1, 2, 3, 4, 5, 7


def deck_folders(configuration) -> list[str]:
    """Where deck.csv may be: next to this file (however it was loaded), Kaggle's dir, cwd."""
    folders = []
    raw_path = (configuration or {}).get("__raw_path__") if hasattr(configuration, "get") else None
    if isinstance(raw_path, str):
        folders.append(os.path.dirname(os.path.abspath(raw_path)))
    if "__file__" in globals():
        folders.append(os.path.dirname(os.path.abspath(globals()["__file__"])))
    return [*folders, KAGGLE_AGENT_DIR, os.getcwd()]


def read_deck(configuration=None) -> list[int]:
    """Return the 60 card IDs from deck.csv."""
    global _deck_cache
    if _deck_cache is None:
        for folder in deck_folders(configuration):
            path = os.path.join(folder, "deck.csv")
            if os.path.exists(path):
                with open(path) as f:
                    ids = [int(line) for line in f.read().split() if line.strip()]
                if len(ids) != 60:
                    raise ValueError(f"{path} has {len(ids)} cards, expected 60")
                _deck_cache = ids
                break
        else:
            raise FileNotFoundError("deck.csv not found")
    return list(_deck_cache)


def safe_default(select: dict) -> list[int]:
    """The simplest valid answer: the first minCount options (at least one if allowed)."""
    n = len(select["option"])
    k = max(select["minCount"], min(1, select["maxCount"]))
    return list(range(min(k, n)))


def is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (
        isinstance(choice, list)
        and all(isinstance(i, int) and 0 <= i < n for i in choice)
        and len(set(choice)) == len(choice)
        and select["minCount"] <= len(choice) <= select["maxCount"]
    )


# ---------------------------------------------------------------- board view
class Board:
    """The parts of an observation the rules use, from the acting player's side."""

    def __init__(self, obs: dict):
        cur = obs["current"]
        self.obs, self.cur, self.sel = obs, cur, obs["select"]
        self.me = cur["yourIndex"]
        self.my, self.opp = cur["players"][self.me], cur["players"][1 - self.me]
        self.turn = cur.get("turn", 0)
        first = cur.get("firstPlayer", -1)
        self.my_turn_no = (self.turn + 1) // 2 if first == self.me else self.turn // 2
        self.hand = [c["id"] for c in (self.my.get("hand") or [])]
        self.active = (self.my.get("active") or [None])[0]
        self.bench = list(self.my.get("bench") or [])
        self.in_play = [p for p in [self.active, *self.bench] if p]
        self.opp_active = (self.opp.get("active") or [None])[0]
        self.opp_bench = list(self.opp.get("bench") or [])
        self.bench_room = self.my.get("benchMax", 5) - len(self.bench)
        self.discard = [c["id"] for c in (self.my.get("discard") or [])]
        self.my_prizes = len(self.my.get("prize") or [])
        self.opp_prizes = len(self.opp.get("prize") or [])
        self.stadium = cur.get("stadium") or []
        self.deck_left = self._deck_left()

    def _deck_left(self) -> dict[int, int]:
        """Our cards not seen anywhere (deck or prizes): the deck list minus every known zone."""
        try:
            left: dict[int, int] = {}
            for c in read_deck():
                left[c] = left.get(c, 0) + 1
        except (OSError, ValueError):
            return {}
        seen = list(self.hand) + list(self.discard)
        for p in self.in_play:
            seen.append(p["id"])
            seen += [c["id"] for c in p.get("preEvolution") or []]
            seen += [c["id"] for c in p.get("energyCards") or []]
            seen += [c["id"] for c in p.get("tools") or []]
        seen += [s["id"] for s in self.stadium if s.get("playerIndex") == self.me]
        for c in seen:
            if left.get(c, 0) > 0:
                left[c] -= 1
        return left

    def count(self, card_id: int) -> int:
        return sum(1 for p in self.in_play if p["id"] == card_id)

    def has(self, card_id: int) -> bool:
        return self.count(card_id) > 0

    def in_deck(self, card_id: int) -> int:
        return self.deck_left.get(card_id, 0)

    def beldum_lines(self) -> int:
        return self.count(BELDUM) + self.count(METANG) + self.count(METAGROSS)

    def combo_live(self) -> bool:
        """A Beldum or Metang is in play or in hand: Rare Candy + Metagross ex can follow."""
        return self.has(BELDUM) or self.has(METANG) or BELDUM in self.hand

    def card_at(self, area: int, index: int, player: int | None = None) -> dict | None:
        """The card an option points at."""
        pl = self.cur["players"][self.me if player is None else player]
        try:
            if area == A_HAND:
                return (pl.get("hand") or [])[index]
            if area == A_ACTIVE:
                return (pl.get("active") or [])[0]
            if area == A_BENCH:
                return (pl.get("bench") or [])[index]
            if area == A_DISCARD:
                return (pl.get("discard") or [])[index]
            if area == A_DECK:
                return (self.sel.get("deck") or [])[index]
            if area == A_STADIUM:
                return self.stadium[index]
        except (IndexError, TypeError):
            return None
        return None

    def metal_lab_up(self) -> bool:
        return any(s.get("id") == FULL_METAL_LAB for s in self.stadium)


def energies(p: dict) -> list[int]:
    return list(p.get("energies") or [])


def missing_cost(p: dict, cost=None) -> int:
    """How many more energies Pokémon `p` needs for its attack (0 = can attack)."""
    info = POKEMON.get(p["id"])
    if info is None and cost is None:
        return 9
    need = list(cost if cost is not None else info[4])
    have = energies(p)
    unmatched = 0
    for t in [x for x in need if x != C]:
        if t in have:
            have.remove(t)
        else:
            unmatched += 1
    return unmatched + max(0, need.count(C) - len(have))


def needs_type(p: dict, etype: int) -> bool:
    """Would one energy of `etype` bring `p` closer to attacking?"""
    info = POKEMON.get(p["id"])
    if info is None or missing_cost(p) == 0:
        return False
    need = list(info[4])
    have = energies(p)
    for t in [x for x in need if x != C]:
        if t in have:
            have.remove(t)
        elif t == etype:
            return True
    return need.count(C) > len(have)


EXTRA_ENERGY = {EXCADRILL: EXCADRILL_FULL, DEOXYS: 5}  # attacks that grow with 2 more Energy of any type


def energy_fit(p: dict, etype: int) -> int:
    """How well one Basic Energy of `etype` suits `p` (v5 Fix 1, X-Boot):
    2 = fills a typed slot of its attack; 1 = fills a Colorless slot, or one of Excadrill's /
    Deoxys's two extra Energy once their typed slots are met; 0 = no use.
    A first cut refused off-type energy while any typed slot was open (strategy doc §3 Fix 1)
    and lost 11 points to v2 (25.6% vs 36.4%, run 20261214-205219_d65d95a1-0e11-42): X-Boot
    places its two energies one at a time, so a Psychic placed before the Metal was turned
    away from an empty Metagross ex, which then ended one short."""
    info = POKEMON.get(p["id"])
    if info is None:
        return 0
    have = energies(p)
    unmet = []
    for t in [x for x in info[4] if x != C]:
        if t in have:
            have.remove(t)
        else:
            unmet.append(t)
    if etype in unmet:
        return 2
    if info[4].count(C) > len(have):
        return 1  # a Colorless slot is still open
    if unmet:
        return 0  # only typed slots left, and this energy can't fill them
    return 1 if len(energies(p)) < EXTRA_ENERGY.get(p["id"], 0) else 0


def damage(attacker_id: int, target: dict | None, board: Board, bench_count: int = 0,
           attacker_energy: int = 0) -> int:
    info = POKEMON.get(attacker_id)
    if info is None or target is None:
        return 0
    if target["id"] == CRUSTLE and attacker_id not in NON_EX:
        return 0  # Mysterious Rock Inn
    if "seen_wall" not in OFF and (target["id"], attacker_id not in NON_EX) in _memory.get("walls", ()):
        return 0  # v6 Fix 1: this card took no damage from a hit like this one earlier in the game
    dmg = info[5]
    if attacker_id == CLEFAIRY:
        dmg += 20 * bench_count
    if attacker_id == EXCADRILL and attacker_energy >= EXCADRILL_FULL:
        dmg += 130
    weak = WEAKNESS.get(target["id"])
    if target["id"] in DRAGONS and board is not None and board.has(CLEFAIRY):
        weak = P  # Fairy Zone
    if weak == info[1]:
        dmg *= 2
    return dmg


def crustle_wall(board: Board) -> bool:
    """The opponent has Crustle (or Dwebble, which evolves into it) in play or discard, or (v6
    Fix 1) a Pokémon in play that took no damage from one of our ex this game (Sylveon,
    Cornerstone Mask Ogerpon ex): our non-ex attackers are the answer to both."""
    in_play = [p["id"] for p in [board.opp_active, *board.opp_bench] if p]
    seen = in_play + [c["id"] for c in (board.opp.get("discard") or [])]
    if CRUSTLE in seen or DWEBBLE in seen:
        return True
    return "seen_wall" not in OFF and any((cid, True) in _memory.get("walls", ()) for cid in in_play)


def dragon_seen(board: Board) -> bool:
    seen = [p["id"] for p in [board.opp_active, *board.opp_bench] if p]
    seen += [c["id"] for c in (board.opp.get("discard") or [])]
    return any(c in DRAGONS for c in seen)


def spread_seen(board: Board) -> bool:
    seen = [p["id"] for p in [board.opp_active, *board.opp_bench] if p]
    seen += [c["id"] for c in (board.opp.get("discard") or [])]
    return any(c in SPREAD for c in seen)


LOW_DECK = 8  # v5 Fix 3: at this many cards or fewer, stop thinning the deck


def deck_low(board: Board) -> bool:
    """sub-v4 lost ep130599991_g1 by decking out: Lillie's Determination and two Ultra Balls
    with 9-10 cards left, in a game where neither side had taken a prize."""
    return "low_deck" not in OFF and board.my.get("deckCount", 60) <= LOW_DECK


def item_locked(board: Board) -> bool:
    """Budew's Itchy Pollen: we can't play Items this turn."""
    if "lock" in OFF:
        return False
    if _memory.get("item_lock_turn") == board.turn:
        return True
    return board.opp_active is not None and board.opp_active["id"] == BUDEW


def opp_prize_value(p: dict) -> int:
    if p["id"] in OPP_PRIZES:
        return OPP_PRIZES[p["id"]]
    return 2 if p.get("maxHp", 0) >= 190 else 1


def primary_attacker(board: Board) -> dict | None:
    """The Pokémon our energy should go to: best attacker in play, nearest to ready."""
    pko = psychic_ko_attacker(board)
    if pko is not None and missing_cost(pko) > 0:
        return pko
    if active_can_attack_soon(board):
        return board.active
    best, best_key = None, None
    for p in board.in_play:
        rank = attacker_rank(p["id"], board)
        if p["id"] == BELDUM and (RARE_CANDY in board.hand and METAGROSS in board.hand):
            rank = 95  # about to become Metagross ex; energy carries over
        if p["id"] == EXCADRILL and not wants_energy(p):
            rank = 0  # fully charged: the energy goes elsewhere
        key = (rank, -missing_cost(p))
        if best_key is None or key > best_key:
            best, best_key = p, key
    return best


def ready(p: dict) -> bool:
    return POKEMON.get(p["id"]) is not None and missing_cost(p) == 0


def hits(p: dict, target: dict | None, board: Board) -> int:
    """Damage our Pokémon `p` would do to `target` with the energy it has now."""
    return damage(p["id"], target, board, len(board.bench) + len(board.opp_bench), len(energies(p)))


def wants_energy(p: dict) -> bool:
    """More energy helps: it can't attack yet, or it is Mega Excadrill ex short of 330."""
    if p["id"] == EXCADRILL and "excadrill" not in OFF:
        return len(energies(p)) < EXCADRILL_FULL
    return missing_cost(p) > 0


def engine_ready(board: Board) -> bool:
    """Two Beldum lines in play: the toolbox Pokémon may now take bench room and searches."""
    return "engine_first" in OFF or board.beldum_lines() >= 2


def deoxys_matchup(board: Board) -> bool:
    """Deoxys is an attacker here: Crustle (no damage from ex) or Mega Lucario ex (weak to {P})."""
    seen = [p["id"] for p in [board.opp_active, *board.opp_bench] if p]
    seen += [c["id"] for c in (board.opp.get("discard") or [])]
    return crustle_wall(board) or MEGA_LUCARIO in seen


def attacker_rank(cid: int, board: Board) -> int:
    if cid == DEOXYS and "engine_first" not in OFF and not deoxys_matchup(board):
        return 3  # a 1-prize shield in neutral matchups: Metagross ex gets the energy
    if cid == DEOXYS and "engine_first" not in OFF and crustle_wall(board):
        return 115  # Crustle takes no damage from our ex attackers: Deoxys is the attacker
    return ATTACKER_RANK.get(cid, 0)


def active_can_attack_soon(board: Board) -> bool:
    """X-Boot (2 energies) plus the manual attachment can power our Active this turn, and its
    attack does damage: it gets the energy before any benched Pokémon (v4.1 doc §3.3.1)."""
    a = board.active
    if "active_first" in OFF or a is None or POKEMON.get(a["id"]) is None or missing_cost(a) == 0:
        return False
    if POKEMON[a["id"]][1] not in (M, P):
        return False  # X-Boot only powers Metal and Psychic Pokémon
    return not (missing_cost(a) > 3
                or (board.opp_active is not None and damage(a["id"], board.opp_active, board) == 0))


def psychic_ko_attacker(board: Board) -> dict | None:
    """The opponent's Active is weak to {P} and one of our Psychic attackers would knock it out
    once powered (Latias ex 400, Clefairy ex, Deoxys): the one nearest to ready."""
    opp_a = board.opp_active
    if "psychic_ko" in OFF or opp_a is None:
        return None
    weak = WEAKNESS.get(opp_a["id"]) == P or (opp_a["id"] in DRAGONS and board.has(CLEFAIRY))
    if not weak:
        return None
    bench_count = len(board.bench) + len(board.opp_bench)
    cands = [p for p in board.in_play if p["id"] in (LATIAS, CLEFAIRY, DEOXYS)
             and damage(p["id"], opp_a, board, bench_count) >= opp_a["hp"]]
    if not cands:
        return None
    return min(cands, key=lambda p: (missing_cost(p), -damage(p["id"], opp_a, board, bench_count)))


# ---------------------------------------------------------------- card values
def bench_value(card_id: int, board: Board, bench_ids: list[int], room: int) -> int:
    """How much we want this Basic on the bench now (0 = don't bench it)."""
    lines = sum(1 for c in bench_ids if c in (BELDUM, METANG, METAGROSS))
    have = bench_ids.count(card_id)
    keep_open = room <= 1  # last slot stays open for Fezandipiti ex / Clefairy
    if card_id == BELDUM:
        return 90 if lines < 2 else (60 if lines < 3 and not keep_open else 0)
    if card_id == LATIAS:
        return 85 if have == 0 else 0
    if card_id == KANGASKHAN:
        return 80 if have == 0 and not keep_open else 0
    if card_id == GENESECT:
        return 75 if have == 0 and not keep_open else 0
    if card_id == SKARMORY:
        return 70 if have == 0 and not keep_open else 0
    if card_id == DRILBUR:
        line = bench_ids.count(DRILBUR) + bench_ids.count(EXCADRILL)
        if "engine_first" not in OFF and lines < 2:
            return 0  # the Beldum engine first
        return 78 if line == 0 and not keep_open else 0
    if card_id == DEOXYS:
        if deoxys_matchup(board) and have == 0:
            return 86
        if "engine_first" not in OFF and lines < 2:
            return 0
        return 50 if have == 0 and not keep_open else 0
    if card_id == FEZANDIPITI:
        if "spread_bench" not in OFF and spread_seen(board) and len(board.hand) > 2:
            return 0  # a 2-prize liability against spread; only for draw when the hand is nearly empty
        if "fez_ko" in OFF:
            return 40 if have == 0 and room >= 1 and board.my_turn_no >= 2 else 0
        return 87 if have == 0 and room >= 1 and _memory.get("ko_last_turn") else 0
    if card_id == CLEFAIRY:
        return 88 if have == 0 and room >= 1 and dragon_seen(board) else 0
    return 0


def active_value(card_id: int) -> int:
    """Preference for our first Active: a tank or a free pivot, never Beldum if avoidable."""
    return {KANGASKHAN: 100, GENESECT: 80, SKARMORY: 70, DEOXYS: 70, FEZANDIPITI: 60,
            CLEFAIRY: 50, LATIAS: 40, DRILBUR: 20, MEOWTH: 5, BELDUM: 10}.get(card_id, 30)


def need_value(card_id: int, board: Board) -> int:
    """How much we want this card in hand now (for searches)."""
    hand = board.hand
    beldum_in_play = any(p["id"] == BELDUM and not p.get("appearThisTurn") for p in board.in_play)
    metang_in_play = board.has(METANG)
    combo = board.combo_live()
    if card_id == METAGROSS:
        if METAGROSS in hand:
            return 30 if hand.count(METAGROSS) >= 1 and board.beldum_lines() <= 1 else 45
        if (beldum_in_play and RARE_CANDY in hand) or metang_in_play:
            return 100
        return 99 if combo else 85
    if card_id == RARE_CANDY:
        if RARE_CANDY in hand:
            return 20
        if beldum_in_play and METAGROSS in hand:
            return 98
        return 97 if combo else 70
    if card_id == TROLLEY:
        if board.bench_room >= 4 and board.my_turn_no <= 2:
            return 98  # an empty bench first: Rare Candy can't be played before next turn anyway
        return 92 if board.bench_room >= 3 and board.my_turn_no <= 2 else 30
    if card_id == METANG:
        return 75 if board.has(BELDUM) and not metang_in_play and RARE_CANDY not in hand else 25
    if card_id == BELDUM:
        if board.beldum_lines() + hand.count(BELDUM) == 0:
            return 101  # nothing to evolve yet: the line starts here
        return 88 if board.beldum_lines() + hand.count(BELDUM) < 2 else 35
    if card_id == LATIAS:
        return 86 if not board.has(LATIAS) and LATIAS not in hand else 10
    if card_id == KANGASKHAN:
        return 80 if not board.has(KANGASKHAN) and KANGASKHAN not in hand else 15
    if card_id == GENESECT:
        return 70 if not board.has(GENESECT) and GENESECT not in hand else 10
    if card_id == SKARMORY:
        return 65 if not board.has(SKARMORY) and SKARMORY not in hand else 10
    if card_id == EXCADRILL:
        if board.has(EXCADRILL) or EXCADRILL in hand:
            return 10
        return 84 if board.has(DRILBUR) else (50 if engine_ready(board) else 30)
    if card_id == DRILBUR:
        if board.has(DRILBUR) or board.has(EXCADRILL) or DRILBUR in hand:
            return 15
        return 74 if engine_ready(board) else 30
    if card_id == DEOXYS:
        if board.has(DEOXYS) or DEOXYS in hand:
            return 10
        if deoxys_matchup(board):
            return 90
        return 45 if engine_ready(board) else 25
    if card_id in ITEMS and item_locked(board):
        return 5  # can't play it this turn
    if card_id == POFFIN:
        drill = not (board.has(DRILBUR) or board.has(EXCADRILL)) and engine_ready(board)
        return 60 if board.beldum_lines() < 2 or drill else 15
    if card_id == ULTRA_BALL:
        return 55
    if card_id == BOSS:
        return 50 if board.opp_prizes <= 3 else 25
    if card_id == FULL_METAL_LAB:
        return 45 if not board.metal_lab_up() and FULL_METAL_LAB not in hand else 5
    if card_id == LILLIE:
        return 42
    if card_id == POKE_PAD:
        return 40
    if card_id == PETREL:
        return 38
    if card_id == FEZANDIPITI:
        return 35 if not board.has(FEZANDIPITI) else 5
    if card_id in (E_METAL, E_PSYCHIC):
        return 33
    if card_id == NIGHT_STRETCHER:
        return 25
    if card_id == ENERGY_RECYCLER:
        return 15
    if card_id == CLEFAIRY:
        return 80 if dragon_seen(board) and not board.has(CLEFAIRY) else 12
    if card_id == JUDGE:
        return 10
    return 20


def recover_value(card_id: int | None, board: Board) -> int:
    """What to take back from the discard pile (Night Stretcher): matchup counters first,
    then the Metagross ex line; Basic Energy last."""
    if card_id is None:
        return 1
    if card_id == CLEFAIRY and dragon_seen(board) and not board.has(CLEFAIRY):
        return 100
    if card_id == METANG and crustle_wall(board) and not board.has(METANG):
        return 98
    if card_id == METANG and "keep_nonex" not in OFF and crustle_wall(board) and board.count(METANG) < 2:
        return 97  # v6: a second non-ex attacker against a wall
    if card_id == DEOXYS and crustle_wall(board) and not board.has(DEOXYS):
        return 99
    v = {METAGROSS: 90, BELDUM: 85 if board.beldum_lines() < 2 else 55, METANG: 60,
         LATIAS: 80 if not board.has(LATIAS) else 20, SKARMORY: 70, GENESECT: 65,
         KANGASKHAN: 60, FEZANDIPITI: 30, CLEFAIRY: 20,
         EXCADRILL: 75 if not board.has(EXCADRILL) else 10, DEOXYS: 50,
         DRILBUR: 45 if not (board.has(DRILBUR) or board.has(EXCADRILL)) else 10}.get(card_id)
    if v is not None:
        return v
    return 5 if card_id in (E_METAL, E_PSYCHIC) else 10


def keep_value(card_id: int, board: Board) -> int:
    """How much we want to keep this card in hand (lowest gets discarded)."""
    hand = board.hand
    if card_id in (E_METAL, E_PSYCHIC):
        return 40 if hand.count(card_id) <= 1 else 15
    if card_id in (METAGROSS, RARE_CANDY):
        first_copy = hand.count(card_id) <= 1
        return (110 if board.combo_live() else 70) if first_copy else 50
    if card_id == LATIAS:
        return 95 if not board.has(LATIAS) and hand.count(LATIAS) <= 1 else 30
    if card_id == BELDUM:
        return 90 if board.beldum_lines() < 2 else 40
    if card_id == KANGASKHAN:
        return 60 if not board.has(KANGASKHAN) else 20
    if card_id == EXCADRILL:
        return 85 if hand.count(EXCADRILL) <= 1 and not board.has(EXCADRILL) else 20
    if "keep_nonex" not in OFF and crustle_wall(board):
        # v6 Fix 1: against any wall, Ultra Ball keeps both non-ex attackers. sub-v5 discarded
        # Metang 8 times in 10 Crustle games, because v5 kept it only with no Deoxys around.
        if card_id == DEOXYS and hand.count(DEOXYS) <= 1:
            return 120
        if card_id == METANG and hand.count(METANG) <= 1:
            return 115
    elif "crustle_keep" not in OFF and crustle_wall(board):
        # v5 Fix 4: Crustle takes no damage from our ex, so Ultra Ball must not discard our
        # non-ex attackers: Deoxys, else the last Metang.
        if card_id == DEOXYS and not board.has(DEOXYS):
            return 120
        if card_id == METANG and not board.has(DEOXYS) and DEOXYS not in hand \
                and board.count(METANG) == 0 and hand.count(METANG) <= 1:
            return 115
    if "keep" in OFF:
        return need_value(card_id, board)
    if card_id == BOSS:
        return 60 if hand.count(BOSS) <= 1 else 30
    if card_id == PETREL:
        return 55 if hand.count(PETREL) <= 1 else 30
    if card_id == ENERGY_RECYCLER:
        low = board.in_deck(E_METAL) + board.in_deck(E_PSYCHIC) <= 4 or recycler_needed(board)
        return 55 if low and hand.count(ENERGY_RECYCLER) <= 1 else 15
    if card_id == FEZANDIPITI:
        return 55 if not board.has(FEZANDIPITI) else 10
    if card_id == CLEFAIRY and dragon_seen(board):
        return 90
    return need_value(card_id, board)


# ---------------------------------------------------------------- main phase
def score_main(o: dict, board: Board) -> tuple[int, str]:
    t = o.get("type")
    hand = board.hand
    if t == T_END:
        return 0, "end"
    if t == T_ATTACK:
        return score_attack(o, board)
    if t == T_PLAY:
        cid = hand[o["index"]] if o.get("index") is not None and o["index"] < len(hand) else None
        return score_play(cid, board)
    if t == T_ATTACH:
        return score_attach(o, board)
    if t == T_EVOLVE:
        cid = hand[o["index"]] if o.get("index") is not None and o["index"] < len(hand) else None
        target = board.card_at(o.get("inPlayArea"), o.get("inPlayIndex", 0))
        if cid == METAGROSS:
            if crustle_wall(board) and target is not None and target["id"] == METANG and board.count(METANG) <= 1 \
                    and board.has(METAGROSS):
                return 0, "keep Metang: Crustle blocks Pokémon ex"
            return 93, "evolve Metagross ex"
        if cid == EXCADRILL:
            # Bench-evolve: an Active Mega Excadrill ex that can't attack is a 3-prize target
            # stuck behind a 4-energy retreat (Skyliner only frees Basics).
            if "excadrill" not in OFF and o.get("inPlayArea") == A_ACTIVE and target is not None \
                    and missing_cost({"id": EXCADRILL, "energies": energies(target)}) > 0:
                return 0, "evolve Mega Excadrill ex on the bench, not in the Active spot"
            return (93 if "priority_fix" not in OFF else 90), "evolve Mega Excadrill ex"
        if cid == METANG and target is not None:
            combo = RARE_CANDY in hand and METAGROSS in hand
            return (20 if combo else 86), "evolve Metang"
        return 50, "evolve"
    if t == T_ABILITY:
        return score_ability(o, board)
    if t == T_RETREAT:
        return score_retreat(board)
    return 1, "other"


def score_play(cid, board: Board) -> tuple[int, str]:
    hand, room = board.hand, board.bench_room
    if cid in POKEMON and POKEMON[cid][2] == 0:
        v = bench_value(cid, board, [p["id"] for p in board.bench], room)
        return (v, "bench basic") if room > 0 else (0, "bench full")
    if cid == TROLLEY:
        basics = sum(board.in_deck(c) for c in (BELDUM, LATIAS, KANGASKHAN, GENESECT, SKARMORY, DRILBUR, DEOXYS))
        return (96, "Trolley: fill bench") if room >= 2 and basics >= 2 else (0, "Trolley later")
    if cid == POFFIN:
        drill = board.in_deck(DRILBUR) > 0 and not (board.has(DRILBUR) or board.has(EXCADRILL)) and engine_ready(board)
        ok = room >= 1 and ((board.in_deck(BELDUM) > 0 and board.beldum_lines() < 3) or drill)
        return (91, "Poffin: Beldum / Drilbur") if ok else (0, "Poffin later")
    if cid == RARE_CANDY:
        ok = METAGROSS in hand and board.my_turn_no >= 2 and any(
            p["id"] == BELDUM and not p.get("appearThisTurn") for p in board.in_play)
        return (94, "Rare Candy -> Metagross ex") if ok else (0, "Rare Candy later")
    if cid in (ULTRA_BALL, POKE_PAD) and deck_low(board):
        return 0, "deck low: don't thin it"
    if cid == ULTRA_BALL:
        others = len(hand) - 1
        targets = (METAGROSS, BELDUM, LATIAS, KANGASKHAN, GENESECT, SKARMORY, EXCADRILL, DRILBUR, DEOXYS)
        want = max((need_value(c, board) for c in targets if board.in_deck(c)), default=0)
        junk = sorted(keep_value(c, board) for i, c in enumerate(hand) if c != ULTRA_BALL)[:2]
        ok = others >= 2 and want >= 70 and sum(junk) <= 2 * 45
        return (80, "Ultra Ball") if ok else (0, "Ultra Ball later")
    if cid == POKE_PAD:
        want = max(need_value(BELDUM, board) if board.in_deck(BELDUM) else 0,
                   need_value(METANG, board) if board.in_deck(METANG) else 0)
        return (82, "Poké Pad") if want >= 70 else (5, "Poké Pad (thin)")
    if cid == PETREL or cid == LILLIE or cid == JUDGE or cid == BOSS:
        return score_supporter(cid, board)
    if cid == FULL_METAL_LAB:
        ours = any(p["id"] in (METAGROSS, SKARMORY, GENESECT, BELDUM, METANG, EXCADRILL) for p in board.in_play)
        return (60, "Full Metal Lab") if ours and not board.metal_lab_up() else (0, "Lab later")
    if cid == ENERGY_RECYCLER and recycler_needed(board):
        return 93, "Energy Recycler: out of one energy type, before X-Boot"
    if cid == ENERGY_RECYCLER:
        in_discard = sum(1 for c in board.discard if c in (E_METAL, E_PSYCHIC))
        in_deck = board.in_deck(E_METAL) + board.in_deck(E_PSYCHIC)
        return (55, "Energy Recycler") if in_discard >= 3 and in_deck <= 3 else (0, "Recycler later")
    if cid == NIGHT_STRETCHER:
        useful = any(recover_value(c, board) >= 50 for c in board.discard) if "stretcher" not in OFF \
            else any(c in (METAGROSS, LATIAS, KANGASKHAN, BELDUM, SKARMORY, EXCADRILL) for c in board.discard)
        key = "priority_fix" not in OFF and any(
            c in (METAGROSS, EXCADRILL) or (c == DEOXYS and deoxys_matchup(board))
            or (c == METANG and "keep_nonex" not in OFF and crustle_wall(board))
            or (c == CLEFAIRY and dragon_seen(board)) for c in board.discard if recover_value(c, board) >= 75)
        if key:
            return 95, "Night Stretcher: a key Pokémon, before the attack"
        return (45, "Night Stretcher") if useful else (0, "Stretcher later")
    return 10, "play"


def score_supporter(cid, board: Board) -> tuple[int, str]:
    hand = board.hand
    if cid == BOSS:
        ko = boss_target(board)
        if ko is not None:
            win = opp_prize_value(ko) >= board.my_prizes
            return (95 if win else 85), "Boss's Orders for a knockout" + (" (wins)" if win else "")
        if wall_target(board) is not None:
            return (84 if "seen_wall" in OFF else 86), "Boss's Orders around a wall"
        return 0, "Boss later"
    if cid == JUDGE:
        opp_hand = board.opp.get("handCount", 0)
        if "judge" in OFF:
            return (35, "Judge") if opp_hand >= 7 and len(hand) <= 3 else (0, "Judge later")
        if RARE_CANDY in hand and METAGROSS in hand and board.combo_live():
            return 0, "Judge later: would shuffle away Rare Candy / Metagross ex"
        if board.opp_prizes <= 2:
            return 72, "Judge: opponent is 2 prizes from winning"
        if opp_hand >= 7:
            return 72, "Judge: opponent's hand is big"
        return 0, "Judge later"
    others = [c for c in hand if c != cid]
    if cid == PETREL:
        key_missing = (need_value(RARE_CANDY, board) >= 90 or need_value(TROLLEY, board) >= 90)
        if key_missing:
            return 79, "Petrel for a key Trainer"
        return (60 if len(others) >= 4 else 50), "Petrel"
    if cid == LILLIE and deck_low(board):
        return 0, "Lillie: deck low"
    if cid == LILLIE:
        holding = all(c in others for c in (RARE_CANDY, METAGROSS))
        if "lock" not in OFF and item_locked(board) and not (board.active and ready(board.active)):
            return 78, "Lillie: Item-locked, dig for energy and Metang"
        if holding and board.combo_live() and not item_locked(board):
            return 0, "Lillie later: would shuffle away Rare Candy / Metagross ex"
        if len(others) <= 3:
            return 78, "Lillie: small hand"
        return (58 if board.my_prizes == 6 else 45), "Lillie"
    return 10, "supporter"


def wall_target(board: Board) -> dict | None:
    """Our ready Active can't hurt their Active (Crustle): a benched Pokémon it can hurt."""
    a, opp_a = board.active, board.opp_active
    if a is None or opp_a is None or not ready(a) or a["id"] == SKARMORY:
        return None
    if damage(a["id"], opp_a, board) > 0:
        return None
    hurt = [p for p in board.opp_bench if damage(a["id"], p, board) > 0]
    if not hurt:
        return None
    return max(hurt, key=lambda p: (p["hp"] <= damage(a["id"], p, board), opp_prize_value(p), -p["hp"]))


def boss_target(board: Board) -> dict | None:
    """An opponent's benched Pokémon our ready Active can knock out, worth more than their Active."""
    a = board.active
    if a is None or not ready(a) or a["id"] == SKARMORY:
        return None
    best = None
    for p in board.opp_bench:
        knockout = p["hp"] <= damage(a["id"], p, board)
        if knockout and (best is None or opp_prize_value(p) > opp_prize_value(best)):
            best = p
    if best is None:
        return None
    opp_a = board.opp_active
    if opp_a is not None and opp_a["hp"] <= damage(a["id"], opp_a, board) and opp_prize_value(opp_a) >= opp_prize_value(best):
        return None
    return best


def score_attach(o: dict, board: Board) -> tuple[int, str]:
    hand = board.hand
    cid = hand[o["index"]] if o.get("index") is not None and o["index"] < len(hand) else None
    etype = {E_METAL: M, E_PSYCHIC: P}.get(cid, C)
    target = board.card_at(o.get("inPlayArea"), o.get("inPlayIndex", 0))
    if target is None:
        return 30, "attach"
    # Scores sit just above the attack (50) and below draws, searches and evolution, so
    # the attachment is made last, once the board for this turn is known.
    prim = primary_attacker(board)
    tid = target["id"]
    pko = psychic_ko_attacker(board)
    if pko is not None and target is pko and needs_type(target, etype):
        return 59, "attach to the Psychic attacker: knockout on a Psychic Weakness"
    if not wants_energy(target):
        return 3, "attach (already ready)"
    if ready(target):  # Mega Excadrill ex can attack; 2 extra Energy make it 330
        return (56 if target is not board.active or board.opp_active is None
                or hits(target, board.opp_active, board) < board.opp_active["hp"] else 4), "charge Mega Excadrill ex to 330"
    if target is board.active and needs_type(target, etype) and missing_cost(target) == 1:
        return 58, "attach to Active: attacks now"
    if prim is not None and target is prim and needs_type(target, etype):
        return 57, "attach to main attacker"
    if target is board.active and needs_type(target, etype) and tid != KANGASKHAN:
        return 55, "attach to Active"
    if needs_type(target, etype):
        return 53 + ATTACKER_RANK.get(tid, 0) // 50, "attach to attacker"
    if tid == BELDUM and board.combo_live():
        return 52, "attach to Beldum (Metagross soon)"
    return 20 + ATTACKER_RANK.get(tid, 0) // 10, "attach"


def score_ability(o: dict, board: Board) -> tuple[int, str]:
    card = board.card_at(o.get("area"), o.get("index", 0))
    cid = card["id"] if card else None
    if cid == METAGROSS:
        return (92, "X-Boot") if board.in_deck(E_METAL) + board.in_deck(E_PSYCHIC) > 0 else (30, "X-Boot (no energy)")
    if cid == GENESECT:
        want = (board.in_deck(METAGROSS) + board.in_deck(METANG) > 0 and (board.has(BELDUM) or board.has(METANG))) \
            or (board.in_deck(EXCADRILL) > 0 and board.has(DRILBUR))
        return (91, "Metallic Signal") if want else (0, "Metallic Signal later")
    if cid == KANGASKHAN:
        return (89, "Run Errand") if board.my.get("deckCount", 0) >= 5 else (0, "Run Errand: deck low")
    if cid == FEZANDIPITI:
        low = deck_low(board) or board.my.get("deckCount", 0) < 6
        return (0, "Flip the Script: deck low") if low else (88, "Flip the Script")
    return 25, "ability"


def best_bench_attacker(board: Board) -> dict | None:
    best = None
    opp_a = board.opp_active
    for p in board.bench:
        if ready(p) and p["id"] in ATTACKER_RANK:
            key = hits(p, opp_a, board) + ATTACKER_RANK[p["id"]]
            if best is None or key > best[0]:
                best = (key, p)
    return best[1] if best else None


def retreat_cost(board: Board) -> int:
    a = board.active
    if a is None:
        return 9
    info = POKEMON.get(a["id"])
    if info is not None and info[2] == 0 and board.has(LATIAS):
        return 0  # Skyliner: our Basics have no retreat cost
    return info[3] if info else 9


def score_retreat(board: Board) -> tuple[int, str]:
    a = board.active
    if a is None or board.cur.get("retreated"):
        return 0, "no retreat"
    cost = retreat_cost(board)
    if cost > len(energies(a)):
        return 0, "can't pay retreat"
    target = best_bench_attacker(board)
    opp_a = board.opp_active
    if "kanga_pivot" in OFF:
        if target is not None and a["id"] == KANGASKHAN and a["hp"] <= 200 and cost == 0:
            return 66, "pivot: protect Mega Kangaskhan ex (3 prizes)"
    elif a["id"] == KANGASKHAN and cost == 0 and (not ready(a) or a["hp"] <= 200):
        shield = max((p for p in board.bench if p["id"] not in (BELDUM, KANGASKHAN)),
                     key=lambda p: promote_value(p, board), default=None)
        if target is not None or shield is not None:
            return 66, "pivot: protect Mega Kangaskhan ex (3 prizes)"
    # Any 3-prize Pokémon that can't attack this turn retreats when retreat is free (Skyliner),
    # into a ready attacker or a shield. In sub-v2's ladder losses an unready Skarmory ex was
    # Active on our turn 21 times, retreat was offered every time, and we never took it.
    if "mega_pivot" not in OFF and cost == 0 and not ready(a) and POKEMON.get(a["id"], (0,) * 7)[6] >= 3:
        powered_now = missing_cost(a) <= 1 and any(c in (E_METAL, E_PSYCHIC) for c in board.hand)
        shield = max((p for p in board.bench if p["id"] != BELDUM and POKEMON.get(p["id"], (0,) * 7)[6] < 3),
                     key=lambda p: promote_value(p, board), default=None)
        if not powered_now and (target is not None or shield is not None):
            return 66, "pivot: protect an unready 3-prize Pokémon"
    if "excadrill" not in OFF and a["id"] == DRILBUR and cost == 0 and EXCADRILL in board.hand \
            and any(p["id"] != BELDUM for p in board.bench):
        return 63, "retreat Drilbur to evolve it on the bench"
    if target is None:
        return 0, "no ready attacker on bench"
    # v5 Fix 2: our Active can't hurt theirs at all (Crustle vs our ex): pay the retreat into a
    # bench attacker that can. sub-v4 hit Crustle for 0 on 8 turns with a powered Deoxys
    # benched, because a "ready" Active never paid a retreat cost (ep130599991_g0).
    if "paid_retreat" not in OFF and opp_a is not None and a["id"] in POKEMON and a["id"] != SKARMORY and cost > 0 \
            and damage(a["id"], opp_a, board) == 0 and hits(target, opp_a, board) > 0:
        return 66, "retreat (paid): our Active does no damage to theirs"
    can_attack = ready(a) and not attack_locked(board)
    my_dmg = hits(a, opp_a, board) if can_attack else 0
    their_dmg = hits(target, opp_a, board)
    if "retreat_ko" not in OFF and opp_a is not None and their_dmg >= opp_a["hp"] > my_dmg:
        return 65, "pivot for the knockout"
    if their_dmg > my_dmg and (cost == 0 or not can_attack):
        return 64, "pivot to a stronger attacker"
    return 0, "stay"


def attack_locked(board: Board) -> bool:
    """v6 Fix 3: our Active has the energy for its attack, but the engine offers no attack
    (Latias ex after Eon Blade, Metang after its attack: "can't attack during your next
    turn"). Read from the options rather than tracked, so any such lock counts. Not on the
    game's first turn, when the player going first can't attack at all."""
    a = board.active
    if "attack_lock" in OFF or a is None or not ready(a) or board.turn < 2:
        return False
    if board.sel.get("context") != X_MAIN:
        return False
    return not any(o.get("type") == T_ATTACK for o in board.sel["option"])


def recycler_needed(board: Board) -> bool:
    """v6 Fix 2: one energy type is (nearly) gone from the deck and two or more are in the
    discard: Energy Recycler refills it before X-Boot looks for it."""
    if "recycler_type" in OFF:
        return False
    return any(board.in_deck(e) <= 1 and board.discard.count(e) >= 2 for e in (E_METAL, E_PSYCHIC))


def score_attack(o: dict, board: Board) -> tuple[int, str]:
    a = board.active
    if a is None:
        return 50, "attack"
    if a["id"] == MEOWTH and not board.bench:
        return 0, "no Tuck Tail: Meowth ex is our only Pokémon"
    if "drilling" not in OFF and a["id"] == EXCADRILL and o.get("attackId") == UNDERMINE:
        # Every attack used to score the same, so the first listed (Undermine, 90) always won
        # over Maximum Drilling (200/330): 462 of 462 Excadrill attacks in v4.1's lost games.
        return 40, "Undermine: only when Maximum Drilling isn't offered"
    dmg = hits(a, board.opp_active, board)
    opp_a = board.opp_active
    if opp_a is not None and dmg >= opp_a["hp"]:
        return 52, "attack: knockout"
    return 50, "attack"


# ---------------------------------------------------------------- other decisions
def pick(scores: list[float], select: dict, take_all_positive: bool = True) -> list[int]:
    """Indices of the best options: as many as are worth taking, within min/max."""
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    k = select["maxCount"]
    if take_all_positive:
        k = min(k, max(select["minCount"], sum(1 for s in scores if s > 0)))
    else:
        k = select["minCount"]
    return order[:max(k, select["minCount"])]


def option_card(o: dict, board: Board) -> dict | None:
    if o.get("area") is None:
        return None
    return board.card_at(o["area"], o.get("index", 0), o.get("playerIndex"))


def choose_other(board: Board) -> tuple[list[int], str]:
    sel = board.sel
    ctx, opts = sel.get("context"), sel["option"]
    if ctx == X_GO_FIRST:
        want = T_YES if GO_FIRST else T_NO
        pick_ = [i for i, o in enumerate(opts) if o.get("type") == want]
        return (pick_[:1] or [0]), "go first" if GO_FIRST else "go second"
    if ctx == X_COUNT:
        best = max(range(len(opts)), key=lambda i: opts[i].get("number", 0))
        return [best], "take the most"
    cards = [option_card(o, board) for o in opts]
    ids = [c["id"] if c else None for c in cards]

    if ctx == X_SETUP_ACTIVE:
        return pick([active_value(c) for c in ids], sel), "setup Active"
    if ctx in (X_SETUP_BENCH, X_TO_BENCH):
        chosen, bench_ids = [], [p["id"] for p in board.bench]
        room = board.bench_room
        for _ in range(sel["maxCount"]):
            vals = [bench_value(c, board, bench_ids, room) if i not in chosen and c is not None else -1
                    for i, c in enumerate(ids)]
            if not vals:
                break
            i = max(range(len(vals)), key=lambda j: vals[j])
            if vals[i] <= 0 and len(chosen) >= sel["minCount"]:
                break
            chosen.append(i)
            bench_ids.append(ids[i])
            room -= 1
        return chosen, "bench Basics"
    if ctx in (X_TO_ACTIVE, X_SWITCH):
        mine = all(o.get("playerIndex", board.me) == board.me for o in opts)
        if mine:
            return pick([promote_value(c, board) for c in cards], sel), "promote"
        return pick([gust_value(c, board) for c in cards], sel), "gust"
    if ctx == X_TO_HAND:
        return pick([need_value(c, board) if c is not None else 0 for c in ids], sel), "search"
    if ctx == X_DISCARD:
        vals = [-keep_value(c, board) if c is not None else 0 for c in ids]
        return pick(vals, sel, take_all_positive=False), "discard least useful"
    if ctx == X_FROM_DISCARD:
        if "stretcher" in OFF:
            return pick([1] * len(opts), sel), "recover"
        return pick([recover_value(c, board) for c in ids], sel), "recover"
    if ctx == X_TARGET:
        return pick([target_value(c, board, o) for c, o in zip(cards, opts, strict=False)], sel), "target"
    if ctx == X_ATTACH_TARGET:
        prim = primary_attacker(board)
        pko = psychic_ko_attacker(board)
        # The energy being placed: the engine names it in contextCard (probe run
        # 20261214-204838_06159757-a342-4f). sub-v4 put Metal on Deoxys and Psychic on
        # Mega Excadrill ex, so neither attacked in a lost leaderboard game.
        ecard = sel.get("contextCard") or {}
        etype = {E_METAL: M, E_PSYCHIC: P}.get(ecard.get("id")) if "xboot_type" not in OFF else None
        vals = []
        for c in cards:
            if c is None:
                vals.append(0)
                continue
            v = attacker_rank(c["id"], board)
            # Never an energy it can't use. A +200 for filling a typed slot (the strategy
            # doc's "typed slots first") pulled energy off the main attacker onto any Pokémon
            # with an open typed slot: 30.3% vs v2 with it, 41.6% without (run
            # 20261214-211156_00683042-c004-44), so only the penalty stays.
            if etype is not None and wants_energy(c) and energy_fit(c, etype) == 0:
                v -= 1500
            if not wants_energy(c):
                v -= 300  # already ready: stacking more is waste
            else:
                if pko is not None and c.get("serial") == pko.get("serial"):
                    v += 500  # a knockout on a Psychic Weakness
                if c["id"] == EXCADRILL and "excadrill" not in OFF and not active_can_attack_soon(board):
                    v += 150  # charge it to 330 on the bench, once the Active is taken care of
                if active_can_attack_soon(board) and board.active is not None \
                        and c.get("serial") == board.active.get("serial"):
                    v += 700  # the Active attacks this turn
                if prim is not None and c.get("serial") == prim.get("serial"):
                    v += 100
                if board.active is not None and c.get("serial") == board.active.get("serial"):
                    v += 120  # the Active can use it now
            vals.append(v)
        return pick(vals, sel), "X-Boot target"
    if ctx == X_PICK_FROM_DECK:
        prim = primary_attacker(board)
        want_p = prim is not None and needs_type(prim, P) and not needs_type(prim, M)
        vals = [(2 if c == E_PSYCHIC else 1) if want_p else (2 if c == E_METAL else 1) for c in ids]
        return pick(vals, sel), "energy from deck"
    if ctx == X_PAY_ENERGY:
        return pick([1] * len(opts), sel, take_all_positive=False), "pay energy"
    if ctx == X_EVOLVE_TARGET:
        vals = []
        for o in opts:
            t = board.card_at(o.get("inPlayArea"), o.get("inPlayIndex", 0))
            vals.append((50 if o.get("inPlayArea") == A_ACTIVE else 0) + (len(energies(t)) if t else 0))
        return pick(vals, sel), "Rare Candy target"
    # Yes/no and anything else: say yes, take what is offered.
    yes = [i for i, o in enumerate(opts) if o.get("type") == T_YES]
    if yes:
        return yes[:1], "yes"
    vals = [need_value(c, board) if c is not None else 1 for c in ids]
    return pick(vals, sel), f"context {ctx}"


def promote_value(card: dict | None, board: Board) -> float:
    if card is None:
        return 0
    cid = card["id"]
    v = (200 + hits(card, board.opp_active, board)) if ready(card) else 0
    latias = 8 if board.beldum_lines() <= 2 else 3  # keep the free-retreat engine benched
    kanga = 60 if ready(card) or "kanga_promote" in OFF else (12 if board.opp_prizes > 3 else 4)  # 3 prizes if knocked out
    gross = 55 if ready(card) or "gross_promote" in OFF else 8  # 3 retreat: stuck if it can't attack
    v += {KANGASKHAN: kanga, METAGROSS: gross, SKARMORY: 45, GENESECT: 40, FEZANDIPITI: 30,
          CLEFAIRY: 25, METANG: 15, BELDUM: 5, LATIAS: latias, DEOXYS: 22, DRILBUR: 12, MEOWTH: 6,
          EXCADRILL: 50 if ready(card) or "excadrill" in OFF else -10}.get(cid, 10)
    return v + card.get("hp", 0) / 100


def gust_value(card: dict | None, board: Board) -> float:
    if card is None:
        return 0
    a = board.active
    dmg = damage(a["id"], card, board) if a else 0
    return (100 * opp_prize_value(card) if card["hp"] <= dmg else 0) + (400 - card["hp"]) / 10


def target_value(card: dict | None, board: Board, o: dict) -> float:
    """Where to put damage from an attack or effect: a knockout worth the most prizes."""
    if card is None:
        return 0
    if o.get("playerIndex", 1 - board.me) == board.me:
        return -card.get("hp", 0)  # an effect hurting our own: pick the least harmful... unknown
    a = board.active
    dmg = POKEMON[a["id"]][5] if a and a["id"] in POKEMON else 100
    if card["id"] in TERA_BENCH and o.get("area") == A_BENCH:
        return -1  # Tera: no damage while benched
    if a is not None and damage(a["id"], card, board) == 0 and a["id"] in POKEMON:
        return -1  # Crustle
    return (100 * opp_prize_value(card) if card["hp"] <= dmg else 0) + (400 - card["hp"]) / 10


# ---------------------------------------------------------------- entry
def choose(obs: dict) -> tuple[list[int], str]:
    """Pick options for the current selection. Returns (choice, reason)."""
    select = obs["select"]
    new_game(obs)
    board = Board(obs)
    remember(board)
    if select.get("context") == X_MAIN:
        scored = [score_main(o, board) for o in select["option"]]
        best = max(range(len(scored)), key=lambda i: scored[i][0])
        if scored[best][0] <= 0:
            end = [i for i, o in enumerate(select["option"]) if o.get("type") == T_END]
            if end:
                return [end[0]], "end turn"
        if select["option"][best].get("type") == T_ATTACK:
            note_hit(board)
        return [best], scored[best][1]
    return choose_other(board)


def new_game(obs: dict) -> None:
    """v7 `round_reset`: forget last game's per-game facts when a new game of the match starts:
    a new `current.round`, or the turn counter going back (it only does at a new game; this
    also covers a runner whose `round` is missing or never changes)."""
    if "round_reset" in OFF:
        return
    cur = obs.get("current") or {}
    rnd, turn = cur.get("round"), cur.get("turn")
    new_round = rnd is not None and _memory.get("round") is not None and rnd != _memory["round"]
    turn_back = _memory.get("turn") is not None and turn is not None and turn < _memory["turn"]
    _memory["round"] = rnd
    changed = new_round or turn_back
    if changed:
        _memory.update(PER_GAME)


def memory_copy(memory: dict | None = None) -> dict:
    """A copy of the agent's memory that a search can change freely."""
    m = _memory if memory is None else memory
    return {**m, "walls": set(m.get("walls", ())), "hit": dict(m["hit"]) if m.get("hit") else None,
            "xboot": copy.deepcopy(m.get("xboot"))}


def decide(obs: dict, memory: dict) -> tuple[list[int], str]:
    """v6's choice from `obs` with `memory` in place of the live memory (which is left alone):
    the rules as a policy that searches can call from any position."""
    global _memory
    saved = _memory
    _memory = memory
    try:
        return choose(obs)
    finally:
        _memory = saved


def rules_policy(memory: dict):
    """These rules as a search policy (observation dict -> choice) that owns `memory`.
    v9: with a policy prior (and not AGENT_OFF=policy_rollout), the policy's top option plays
    our single picks; v6 plays the rest (multi-card picks, setup) and keeps its memory current."""
    if policy() is None or "policy_rollout" in OFF:
        return lambda obs: decide(obs, memory)[0]

    def play(obs):
        ranked = policy_rank(obs)
        return [ranked[0]] if ranked else decide(obs, memory)[0]
    return play


def note_hit(board: Board) -> None:
    """v6 Fix 1: we are attacking their Active; remember its HP to see whether it took damage."""
    a, t = board.active, board.opp_active
    if a is None or t is None or a["id"] not in POKEMON:
        return
    if hits(a, t, board) >= WALL_MIN_HIT:
        _memory["hit"] = {"turn": board.turn, "serial": t.get("serial"), "id": t["id"],
                          "hp": t.get("hp"), "ex": a["id"] not in NON_EX}


def check_hit(board: Board) -> None:
    """On a later turn: if the Pokémon we hit is still in play, same card, same HP, the hit
    did nothing. Its card is a wall against our ex (or non-ex) attackers for the rest of the game."""
    hit = _memory.get("hit")
    if not hit or hit["turn"] == board.turn:
        return
    _memory["hit"] = None
    for p in [board.opp_active, *board.opp_bench]:
        if p is not None and p.get("serial") == hit["serial"] and p["id"] == hit["id"] and p.get("hp") == hit["hp"]:
            _memory.setdefault("walls", set()).add((hit["id"], hit["ex"]))


def remember(board: Board) -> None:
    """Track, per game: was one of our Pokémon knocked out last turn, are we Item-locked,
    which of their Pokémon took no damage from our attack."""
    check_hit(board)
    if _memory["turn"] != board.turn:
        prev = _memory["opp_prizes"]
        _memory["ko_last_turn"] = prev is not None and board.opp_prizes < prev
        _memory["opp_prizes"] = board.opp_prizes
        _memory["turn"] = board.turn
    if board.sel.get("context") == X_MAIN and items_blocked(board):
        _memory["item_lock_turn"] = board.turn


def items_blocked(board: Board) -> bool:
    """Rare Candy could be played now (Beldum ready, Metagross ex in hand) but isn't offered."""
    hand = board.hand
    if RARE_CANDY not in hand or METAGROSS not in hand or board.my_turn_no < 2:
        return False
    if not any(p["id"] == BELDUM and not p.get("appearThisTurn") for p in board.in_play):
        return False
    offered = {hand[o["index"]] for o in board.sel["option"]
               if o.get("type") == T_PLAY and o.get("index") is not None and o["index"] < len(hand)}
    return RARE_CANDY not in offered


def random_choice(select: dict) -> list[int]:
    n = len(select["option"])
    k = random.randint(select["minCount"], min(select["maxCount"], n))
    return random.sample(range(n), k)


# ---------------------------------------------------------------- v7 step 3: search
# docs/strategy/v7.md, "Step 3 design". At high-leverage single picks, search_core.search()
# compares v6's move with v6's next-best options by 2-ply search over sampled worlds and keeps
# v6's move unless another is clearly better. Any failure plays v6's move.
SEARCH_CONTEXTS = {X_MAIN, X_SWITCH, X_TO_ACTIVE, X_TARGET, X_ATTACH_TARGET}
SEARCH_K = 6  # step 4: more candidates with the recalibrated budget (2-ply depth unchanged)
# Per match (reset on the deck request): the most of each opponent card seen at once, so games
# 2-3 draw the opponent's hidden cards from decks matching everything seen in the match.
_MATCH = {"opp_seen": {}, "instance": f"{random.getrandbits(32):08x}", "decks": 0, "resets": 0}


def note_seen(obs: dict) -> None:
    cur = obs.get("current") or {}
    if search_core is None or not cur.get("players"):
        return
    me = cur["yourIndex"]
    seen = _MATCH["opp_seen"]
    for c, n in search_core.seen_counts(cur, 1 - me, me).items():
        seen[c] = max(seen.get(c, 0), n)


def searchable(obs: dict) -> bool:
    sel, cur = obs["select"], obs.get("current") or {}
    return (search_core is not None and search_core.api is not None and "search" not in OFF
            and bool(obs.get("search_begin_input")) and cur.get("turn", 0) >= 1
            and sel.get("context") in SEARCH_CONTEXTS and sel["maxCount"] == 1
            and sel["minCount"] <= 1 and len(sel["option"]) >= 2)


def policy():
    """v9's policy prior, or None (no weights or card table, or AGENT_OFF=policy_model)."""
    if policy_model is None or "policy_model" in OFF:
        return None
    return policy_model.get()


def policy_rank(obs: dict) -> list[int] | None:
    """The policy's option order at a single pick, most likely first; None without a policy
    or if it fails."""
    model = policy()
    if model is None or not policy_features.learnable(obs):
        return None
    try:
        order = model.ranking(obs)
    except Exception:  # noqa: BLE001 - a policy failure falls back to v6
        return None
    return order if sorted(order) == list(range(len(obs["select"]["option"]))) else None


def search_candidates(obs: dict, first: int, memory: dict) -> list[int]:
    """v6's move, then the policy's ranking (v9) or v6's next best (main phase, by its own
    scores) or the other options in order; at most SEARCH_K."""
    global _memory
    sel = obs["select"]
    n = len(sel["option"])
    order = list(range(n))
    ranked = policy_rank(obs)
    if ranked is not None:
        order = ranked
    elif sel.get("context") == X_MAIN:
        saved, _memory = _memory, memory
        try:
            board = Board(obs)
            scores = [score_main(o, board)[0] for o in sel["option"]]
        finally:
            _memory = saved
        order.sort(key=lambda i: -scores[i])
    return ([first] + [i for i in order if i != first])[:SEARCH_K]


def adopt(obs: dict, idx: int, before: dict) -> None:
    """Make the live memory what it would be had v6 chosen `idx`: only note_hit depends on
    the move, so rebuild from the memory before the move without v6's note_hit."""
    global _memory
    m = memory_copy(before)
    saved, _memory = _memory, m
    try:
        new_game(obs)
        board = Board(obs)
        remember(board)
        if obs["select"].get("context") == X_MAIN and obs["select"]["option"][idx].get("type") == T_ATTACK:
            note_hit(board)
    except Exception:  # noqa: BLE001 - keep the memory as it was
        m = saved
    _memory = m


def maybe_search(obs: dict, configuration, choice: list[int], reason: str, before: dict):
    """Search this decision if it is a high-leverage single pick; returns (choice, reason)."""
    if not searchable(obs):
        return choice, reason
    cur = obs["current"]
    clock = _memory.get("clock", 0.0)
    budget = search_core.decision_budget(clock, _memory.get("searches", 0))
    _memory["searches"] = _memory.get("searches", 0) + 1
    deck = read_deck(configuration)
    after = memory_copy()
    cands = search_candidates(obs, choice[0], memory_copy())
    seen = dict(_MATCH["opp_seen"])
    prior = search_core.load_prior()
    rng = search_core._rng
    idx, info = search_core.search(
        obs, deck, cands, choice[0], lambda: rules_policy(memory_copy(after)), budget,
        lambda: search_core.opponent_deck(seen, deck, prior, rng))
    global LAST_SEARCH
    if info.get("means"):
        LAST_SEARCH = {"cands": list(cands), "means": info["means"], "v6": choice[0], "chosen": idx,
                       "worlds": info.get("worlds", 0), "policy": policy() is not None}
    search_core.log_search({"ctx": {"instance": _MATCH["instance"], "decks": _MATCH["decks"],
                                    "resets": _MATCH["resets"], "walls": len(_memory.get("walls") or ())},
                            "turn": cur.get("turn"), "round": cur.get("round"),
                            "context": obs["select"].get("context"), "options": len(obs["select"]["option"]),
                            "clock_s": round(clock, 3), "changed": idx != choice[0],
                            "opts": {str(i): obs["select"]["option"][i] for i in cands}, **info})
    if idx == choice[0]:
        return choice, reason
    adopt(obs, idx, before)
    return [idx], f"search: option {idx} over v6's {choice[0]} ({reason})"


def policy_play(obs: dict, choice: list[int], reason: str, before: dict) -> tuple[list[int], str]:
    """Test-only (POLICY_PLAY=1, never set on Kaggle): the policy's top option replaces v6's move
    at every single pick, for the A/B that decides whether the policy can play alone."""
    ranked = policy_rank(obs) if POLICY_PLAY else None
    if not ranked or ranked[0] == choice[0]:
        return choice, reason
    adopt(obs, ranked[0], before)
    return [ranked[0]], f"policy: option {ranked[0]} over v6's {choice[0]} ({reason})"


POLICY_PLAY = os.environ.get("POLICY_PLAY") == "1"


def agent(obs: dict, configuration=None) -> list[int]:
    global LAST_REASON, LAST_SEARCH
    LAST_SEARCH = None
    if obs.get("select") is None:
        _MATCH.update(opp_seen={}, decks=_MATCH["decks"] + 1, resets=0)
        _memory.update(PER_GAME, walls=set(), round=None)
        LAST_REASON = "deck"
        return read_deck(configuration)

    t0 = time.perf_counter()
    select = obs["select"]
    try:
        before = memory_copy()
        choice, reason = choose(obs)
        if POLICY_PLAY and is_valid(choice, select):
            try:
                choice, reason = policy_play(obs, choice, reason, before)
            except Exception:  # noqa: BLE001 - test-only switch: v6's move on failure
                reason = f"{reason} (policy failed)"
        if before.get("clock", 0.0) > 0 and _memory.get("clock") == 0.0:
            _MATCH["resets"] += 1  # round_reset started a new game (it zeroes the clock)
        if is_valid(choice, select):
            LAST_REASON = reason
            try:
                note_seen(obs)
                found, why = maybe_search(obs, configuration, choice, reason, before)
                if is_valid(found, select):
                    choice, LAST_REASON = found, why
            except Exception as e:  # noqa: BLE001 - search must never cost a match: v6's move
                LAST_REASON = f"{reason} (search failed: {type(e).__name__})"
            return choice
        LAST_REASON = f"fallback: invalid choice {choice!r} from '{reason}'"
    except Exception as e:  # noqa: BLE001 - never lose a match to a bug
        LAST_REASON = f"fallback: {type(e).__name__}: {e}"
    finally:
        _memory["clock"] = _memory.get("clock", 0.0) + time.perf_counter() - t0
    return safe_default(select)
