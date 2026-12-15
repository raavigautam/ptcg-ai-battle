# PTCG AI Battle: game rules

As of 2026-12-11. This file is the main copy; it was exported from a Claude Docs draft.
Card names and card text are licensed to the competition and are left out.

## How a Kaggle match works

A Kaggle match is best of 3 games of the Pokémon Trading Card Game, played on the competition's cabt engine. The first agent to win 2 games wins the match.

| Rule | Detail |
| --- | --- |
| Format | Best of 3. A match ends early once one side has 2 wins. |
| Deck | The agent returns its 60-card deck on the first call of every game. The same deck is used all match. |
| Who goes first | Seat 0 chooses in games 1 and 3; seat 1 chooses in game 2. The choosing agent answers a yes/no "go first?" selection. |
| Decisions | The agent returns a list of option indices for each selection the engine offers. |
| Invalid answer | An invalid list, a crash or an exception loses the whole match immediately, not just the game. |
| Time | 600 seconds per agent per game, reset each game. There is no separate per-move limit. |
| Result | Win = +1, loss = −1, draw = 0. The leaderboard rates agents against each other's submissions. |
| Starter bots | `random` (random legal choices) and `first` (always the first option or options offered). |

## Deck building

A deck is exactly 60 card IDs from the competition's card list. The engine rejects a deck before the game starts if it breaks any rule below, and a rejected deck loses the match.

| Rule | Limit | Engine error code |
| --- | --- | --- |
| Deck size | Exactly 60 cards | Checked by Kaggle before the engine |
| Card IDs | Every ID must exist in the card list | 1 |
| Copies | At most 4 cards with the same name. Basic Energy is unlimited. | 2 |
| Basic Pokémon | At least 1 Basic Pokémon | 3 |
| ACE SPEC | At most 1 ACE SPEC card | 4 |

Card types: Pokémon (Basic, Stage 1, Stage 2), Trainers (Item, Supporter, Pokémon Tool, Stadium) and Energy (Basic, Special). The card list has 2,273 entries: 1,073 Basic Pokémon, 699 Stage 1, 258 Stage 2, 90 Items, 69 Supporters, 30 Tools, 29 Stadiums, 17 Special Energy and 8 Basic Energy.

In practice a deck needs enough Basic Pokémon. The sample deck has only 6, and 94% of our baseline's losses ended with no Pokémon left in play.

## Game setup

Each player draws 7 cards, puts down a Basic Pokémon as their Active, may bench more Basics, then sets aside 6 prize cards.

1. **Go first?** The choosing seat (see the match table) answers yes or no.
2. **Shuffle and draw 7.** Both decks are shuffled and each player draws 7 cards.
3. **Mulligan if needed.** A player with no Basic Pokémon in hand reveals it, shuffles it back and draws 7 again, as often as needed.
4. **Active Pokémon.** Each player puts 1 Basic Pokémon from hand face down as their Active.
5. **Bench.** Each player may put up to 5 more Basic Pokémon onto the Bench (0 is allowed).
6. **Mulligan bonus.** For each mulligan the opponent took, a player may draw 0 up to that many extra cards. The agent picks the number.
7. **Prizes.** Each player places the top 6 cards of their deck face down as prize cards.
8. **Reveal.** Active and Bench Pokémon are turned face up and the first turn begins.

The Bench holds 5 Pokémon by default. Some card effects raise it, to at most 8.

## Turn structure

A turn is: draw 1 card, take any number of main-phase actions in any order, then attack or end the turn. Attacking always ends the turn.

1. **Draw.** The player draws 1 card. A player who must draw from an empty deck loses.
2. **Main phase.** Take any of these actions, in any order:

| Action | Limit per turn |
| --- | --- |
| Put a Basic Pokémon from hand onto the Bench | Any number, while the Bench has room |
| Evolve a Pokémon (put the Stage 1 or Stage 2 card on top of the one it evolves from) | Once per Pokémon. Not on either player's first turn, and not on a Pokémon put into play this turn |
| Attach an Energy card from hand to one of your Pokémon | Once |
| Play an Item | Any number |
| Play a Supporter | Once. Not on the very first turn of the game |
| Play a Stadium | Once |
| Attach a Pokémon Tool | Any number, 1 Tool per Pokémon |
| Use an Ability | As each Ability's text allows |
| Retreat the Active Pokémon (discard Energy equal to its Retreat Cost, swap in a Benched Pokémon) | Once |

3. **Attack or end.** The Active Pokémon may use 1 attack whose Energy cost it meets, or the player ends the turn. Either way the turn passes.

**First-turn rules (engine-checked):** the player going first can't attack or play a Supporter on turn 1. Neither player can evolve on their own first turn (game turns 1 and 2). A few cards are exceptions.

**Turn numbering:** turn 1 is the first player's first turn, turn 2 the second player's first turn, and so on. Turn 0 means setup.

## Attacks, damage and prizes

An attack deals its damage to the opponent's Active Pokémon. A Pokémon whose damage reaches its HP is Knocked Out, and the attacker's owner takes prize cards.

- **Energy cost.** Each attack lists the Energy it needs. A colorless symbol can be paid with any Energy type. The engine only offers attacks whose cost is met.
- **Weakness and resistance.** Standard rules: damage is doubled against a Pokémon weak to the attacker's type, and reduced (usually by 30) against one resistant to it. Card effects can change this.
- **Knockout.** The Knocked Out Pokémon and every card attached to it go to the discard pile. Its owner must promote a Benched Pokémon to the Active Spot.
- **Bench damage.** Some attacks also hit Benched Pokémon. Tera Pokémon take no attack damage while on the Bench.

**Prize cards taken per knockout (engine-checked):**

| Knocked Out Pokémon | Prizes taken |
| --- | --- |
| Regular Pokémon | 1 |
| Pokémon ex | 2 |
| Mega Evolution Pokémon ex | 3 |

Some card effects change these counts.

## Special conditions

Special conditions affect only the Active Pokémon. They are resolved in a checkup between turns, and all of them end when the Pokémon moves to the Bench or evolves.

| Condition | Effect | How it ends |
| --- | --- | --- |
| Asleep | Can't attack or retreat | Coin flip at each checkup; heads wakes it |
| Paralyzed | Can't attack or retreat | At the checkup after its owner's next turn |
| Confused | When attacking, flip a coin; tails = attack fails and it takes 30 damage | Bench or evolve |
| Poisoned | 10 damage at each checkup | Bench or evolve |
| Burned | 20 damage at each checkup, then flip; heads cures it | Coin flip, bench or evolve |

Asleep, Paralyzed and Confused replace each other; Poisoned and Burned can stack with them. The engine-checked part: an Asleep or Paralyzed Active is never offered an attack. The other numbers follow the standard rules and some cards change them.

## How a game is won

A player wins a game the moment any of these happens to the opponent. The engine reports the reason in a result log (codes below).

| Code | Win condition | Share of our baseline's 188 losses vs `first` |
| --- | --- | --- |
| 1 | Take all 6 of your prize cards | 6% |
| 3 | Opponent has no Pokémon to put in the Active Spot (after a knockout, with an empty Bench) | 94% |
| 2 | Opponent must draw at the start of their turn but their deck is empty | 0% |
| 4 | A card effect says so | 0% |

The engine can also end a game as a draw, which counts as neither side's win in the best of 3. Running out of Pokémon is the usual way games end with the sample deck, because it has only 6 Basic Pokémon.

## How the rules reach the agent

The agent never applies rules itself: at each decision the engine sends the legal options, and the agent picks indices from that list.

**What the agent receives (`obs`):**

| Field | Contents |
| --- | --- |
| `select` | The current decision: its type, its context (what is being chosen), `minCount`, `maxCount` and the list of `option`s. `None` on the deck-request call. |
| `current` | The board: turn number, whose decision it is (`yourIndex`), who went first, this turn's flags (`supporterPlayed`, `energyAttached`, `retreated`, `stadiumPlayed`), the Stadium, and both players' Active, Bench, prizes, discard pile, deck and hand counts, and special conditions. The opponent's hand is hidden. |
| `logs` | Events since the agent's last decision: draws, plays, attacks, damage, knockouts, coin flips, the game result. |

**What the agent returns:** a list of distinct option indices, with length between `minCount` and `maxCount`.

**Main kinds of decision:**

| Decision | Typical options |
| --- | --- |
| Main phase | Play a card, attach, evolve, use an Ability, retreat, attack, end turn |
| Choose cards | Active or Bench Pokémon at setup, a Pokémon to promote after a knockout, cards to search for, discard, or attach to |
| Choose energy | Which attached Energy to discard or move |
| Choose attack | Which attack to use |
| Count | How many cards to draw (e.g. the mulligan bonus) |
| Yes / No | Go first, mulligan, activate an optional effect, choose heads |

**Option order matters for the starter bots:** main-phase options come roughly as evolve, attach, play, then Ability, attack, retreat and end turn. That is why `first` plays everything and then attacks.

**Lookahead (forward model):** the submitted `cg` package's `cg.api` lets an agent simulate moves from the current position. Read from the package on Railway (`tools/search_probe.py`, 2026-12-14):

- `search_begin(observation, your_deck, your_prize, opponent_deck, opponent_prize, opponent_hand, opponent_active, manual_coin=False)` starts a simulation and returns a state with a new `observation` and a `searchId`.
  - `observation` must be the `Observation` dataclass of the exact observation the agent got (`cg.api.to_observation_class(obs)` turns the dict into one). Only an agent's observation carries `search_begin_input`, a compact string of the position; a search state's observation has none, so a search can't be started from inside another one.
  - The other lists are **guesses for the hidden cards**, as card IDs: our deck (ignored when the observation already shows our deck) and face-down prizes, and the opponent's deck, prizes and hand. Each must have at least as many cards as that zone holds. `opponent_active` is only needed when the opponent's Active is face down (setup); otherwise pass `[]`.
  - `manual_coin=True` lets the search choose coin flips instead of flipping them.
- `search_step(search_id, select)` answers the state's `select` with option indices (same rules as a real answer: count between `minCount` and `maxCount`, no duplicates, in range) and returns the next state. A state can be stepped more than once with different answers, so one root can branch into every option.
- `search_release(search_id)` frees one state; `search_end()` frees them all.
- A search runs both players: after our turn ends, the state asks the opponent's decisions.
- Errors raise `ValueError` (wrong counts, bad card IDs, a finished game).

Speed, determinism and whether a search can change the live game are measured by the probe; results are in [the search pilot record](../evals/2026-12-14_search-pilot.md).

**Randomness** (engine source, checked 2026-12-15): each game has a seeded `std::mt19937`, but
the battle start the Python API exposes (`BattleStart`) sets a random seed and `deviceRand`,
so a real game's shuffles and coin flips come straight from `std::random_device`; nothing in
the API sets a seed. Searches run on the agent's own engine state, with its own generator,
so they never draw from the live game's randomness. Kaggle's environment loads the agent's
`cg/libcg.so` as a separate copy from its own. Local evals seed games with
`run_matches.py --engine-seed` ([record](../evals/2026-12-15_seeded-engine.md)).

## Sources

Rules marked engine-checked were read from the competition's engine source (`ptcgProgram`, downloaded 2026-12-11). Weakness, resistance and special-condition numbers follow the standard Pokémon TCG rules and weren't traced in the engine code. Card effects can override any rule here.

| Source | What it covers |
| --- | --- |
| Engine source: deck check in `ApiBattleStart` | Deck rules and error codes 1–4 |
| Engine source: constants and setup procedure | Deck size 60, hand 7, 6 prizes, Bench 5 (max 8), mulligan and bonus draws |
| Engine source: main-phase and attack checks | Supporter not on turn 1, no evolving before turn 3, no attack on turn 1, Asleep and Paralyzed can't attack |
| Engine source: prize count | 1 / 2 / 3 prizes for regular / ex / Mega ex |
| Engine Python API (`cg/api.py`) | Observation fields, decision types, result-log reason codes |
| Kaggle `cabt` environment (`kaggle-environments` 1.33.3) | Best of 3, who chooses to go first, invalid answer = match loss, 600-second budget |
| [Competition rules](https://www.kaggle.com/competitions/the-pokemon-company-ptcg-ai-battle-challenge-playground/rules) | Binding terms of the competition |
