# Error analysis: v0 (random) vs `first`, Railway run

- **Date:** 2026-12-14
- **Agent:** v0, random legal choices (unchanged since commit bcd352e)
- **Opponent:** Kaggle starter bot `first` (always picks the first option offered)
- **Data:** Railway run `20261214-035522_db9c1a9b-1386-49` on commit d6f63d7,
  `run_matches.py agent first -n 100 --workers 0 --replays all`: 11–89 in matches,
  236 games, **186 lost** (179 with no Pokémon left, 6 on prizes, 1 deck out)
- **Method:** read 55 lost games turn by turn (short, mid-length and long games) from
  the run's replay viewer, tagged each loss in free text, then counted the tags over all
  186 losses and compared with the 50 wins. Card names are left out because they're
  licensed. "Mega ex" below is the Stage 1 ex attacker in both decks; "its Basic" is the
  90-HP Basic it evolves from; "the other Basic" is the 150-HP Basic that can't evolve.

This repeats the 2026-12-11 analysis on new games. The agent is still random, so the
point is less "what did v0 do wrong" than "what decides games in this matchup", which
is what v1's rules must get right.

## What decides the game

**Who gets a Mega ex attacking first.** The Mega ex's big attack one-shots any Basic and
takes most of a Mega ex's HP. **178 of 186 losses (96%) ended with that attack knocking
out our last Pokémon.**

| | Lost games (186) | Won games (50) |
|---|---|---|
| Opponent had a Mega ex in play before us | 161 (87%) | 12 (24%) |
| We never had a Mega ex in play | 125 (67%) | 4 (8%) |
| Opponent never had a Mega ex in play | 2 (1%) | 26 (52%) |
| Our Mega ex's Basic never reached play | 42 (23%) | 2 (4%) |
| Game over by turn 5 | 67 (36%) | 4 (8%) |
| Prizes we took (average) | 0.6 | 3.4 |

`first` evolves and attacks with the Mega ex as early as its second turn: Basic out on
turn 1, energy on it each turn, evolve, big attack. Our turns rarely do that.

## Failure taxonomy

Free-text tags from reading, grouped. Counts are over all 186 losses (a game can have
several).

| # | Failure | Lost games | Notes |
|---|---|---|---|
| 1 | **Lone Active knocked out, nothing on the bench** | 179 (96%) | The end state of almost every loss. 61% of our turns started with one non-Mega Pokémon and an empty bench |
| 2 | **Ended a turn with an attack available** | 136 (73%) | 350 turns. Includes 51 games where our *Mega ex* was Active with its big attack ready and we ended the turn |
| 3 | **Unused search or draw** (Supporter or Item that finds cards) | 135 (73%) | 387 turns. These are how we'd find the Mega ex or its Basic |
| 4 | **Basic Pokémon left in hand with bench room** | 81 (44%) | 174 turns. Seen repeatedly: the opponent knocks out our lone Active while a Basic sits in our hand |
| 5 | **Skipped an available evolution into the Mega ex** | 63 (34%) | 142 turns. In 46 losses we could have evolved *before* the opponent had a Mega ex |
| 6 | **Never had the Basic the Mega ex evolves from** | 42 (23%) | Started with the other Basic (62 losses) and never drew or searched one. Deck and search issue as much as play |
| 7 | **Energy wasted** (found by reading) | — | Retreats that discard 3–4 energy for no reason; energy on a bench Pokémon that never attacks; the other Basic's 2-energy-discard attack used early |
| 8 | **Chip damage spread by switching** (found by reading) | — | `first`'s deck has a Stadium that lets it switch every turn, so our 10–30 damage attacks get spread over several Pokémon and rarely knock anything out |
| 9 | **Hands full of energy** (found by reading) | — | Hands of 5–9 basic energy and nothing else are common: our deck is 35 energy out of 60 |
| 10 | **Went second** | 135 (73%) | `first` always chooses to go first; v0 says no 43% of the time. We won 26% of the games we went first vs 19% going second |

## Deck matchup (not the main cause, but not equal)

Both decks have the same 6 Basics and 4 Mega ex. `first`'s deck has 33 energy (ours
35), more search (a Supporter that finds Trainers, a search Item for any Pokémon, a
search box), two Tools and a switching Stadium. Ours has energy-acceleration and
Pokémon-search Supporters, the Mega search Item and one Tool. With random play we can't
separate deck strength from play, so the deck question waits until v1 plays sensibly.

## What to fix first (v1 rules)

All are cheap turn-order rules, aimed at "first Mega ex attacking wins":

1. **Go first** when asked (failure 10).
2. **Bench every Basic** while there's room (failures 1 and 4).
3. **Search and draw early**: play search/draw Items, and one Supporter per turn, before
   anything else, preferring cards that find the Mega ex or its Basic (failures 3 and 6).
4. **Build the Mega ex**: attach the turn's energy to the Basic that will evolve (Active
   first), evolve as soon as possible (failure 5).
5. **Always attack when an attack is available**, picking the strongest; never END
   instead (failure 2).
6. **Don't retreat or discard energy** unless it makes a knockout possible or saves the
   Active from one (failure 7).

**Success check:** v1 vs `first` match win rate clearly above 50% (Railway, 2000+ matches,
95% margin), zero errors and fallbacks, and the share of losses where we never had a
Mega ex in play falls well below 67%.

## Saved-position tests to add with v1

Taken from games read here: (a) our Mega ex Active with its big attack available → must
attack, not END; (b) evolution onto the Active available → evolve before attacking;
(c) Basic in hand and bench room → bench it before the turn ends; (d) asked whether to
go first → yes; (e) energy not attached yet and the Mega ex's Basic is Active → attach
to it.

## Not measured yet

Which attack to pick when several are available, when retreating is right, and the deck
itself (35 energy, only 4 Basics that can become the attacker). Deck building is a
separate step once play is sensible.
