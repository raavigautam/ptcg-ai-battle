# Error analysis: v0 (random) vs the `first` starter bot

- **Date:** 2026-12-11
- **Agent:** v0, random legal choices (commit c87cee7)
- **Opponent:** Kaggle starter bot `first`, which always picks the first option(s) offered
- **Data:** 100 best-of-3 matches (`run_matches.py agent first -n 100 --seed 1 --replays all`):
  7–93 in matches, 230 games, **188 lost**
- **Method:** automated tags from `tools/analyze_losses.py` over all 188 losses, checked by
  reading narrated games (`tools/narrate.py`). Card names are left out of this file
  because they're licensed.

## How the losses ended

| Ending | Lost games |
|---|---|
| No Pokémon left in play | 177 (94%) |
| All prizes taken | 11 (6%) |

We almost never lose on prizes. We lose by running out of Pokémon: our average bench at
the start of our turns was **0.55 Pokémon**, so one knockout of the Active usually ends the
game. Both decks are thin on Pokémon. Ours has 6 Basics, a Stage 1 ex attacker that
evolves from one of them, and 35 basic energy.

## Failure taxonomy (at the decision that ends our turn)

| # | Failure | Lost games with it | Turns |
|---|---|---|---|
| 1 | **Ended turn with an attack available** | 136 (72%) | 385 |
| 2 | **Turn ended without the manual energy attachment** (by END or attack) | 103 + 70 games | 150 + 106 |
| 3 | **Basic Pokémon left in hand with bench room** (by END or attack) | 62 + 56 games | 104 + 97 |
| 4 | Turn ended without playing an available Supporter | 102 + 79 games | 187 + 161 |
| 5 | Turn ended without an available evolution | 37 + 40 games | 57 + 64 |
| 6 | **Energy put on the bench while the Active can't attack** (found by reading) | — | 182 of 607 attachments while the Active had <2 energy |

Other facts: we attacked on 43% of our turns. `first` attaches every energy to its
Active (1,456 of 1,456). We attached 1,025 energy in total, against its 1,456.

## Why `first` wins

The engine lists main-phase options roughly as evolve / attach / play first, then
ability, attack, retreat, end. Always taking option 0 therefore means: evolve, attach
energy to the Active, play every card, then attack. It never ends a turn early, never
skips an attack, and stacks energy on one attacker. That simple greedy order beats
random play about 93% of the time.

## What to fix first

Failures 1, 2, 3 and 6 are the most common, and all are cheap to fix with turn-order rules:

1. Put Basic Pokémon onto the bench while there's room (fixes the "no Pokémon left" losses).
2. Evolve when possible.
3. Attach the turn's energy to the Pokémon closest to being able to attack, usually
   the Active.
4. Play draw/search Supporters and Items before attacking.
5. Attack whenever an attack is available; only END when no attack is possible.

Expected effect: it should at least match `first`, since it covers the same greedy order
plus bench-building and smarter energy. **Success check:** match win rate vs `first`
clearly above 50%, zero errors or fallbacks, and the "no Pokémon left" share of losses
going down.

## Saved-position tests to add

From these losses: (a) attack available → must not END; (b) Basic in hand + bench room →
must bench it before the turn ends; (c) energy not yet attached + Active needs energy →
attach to the Active.

## Not measured yet

Attack choice when several attacks are available, retreat decisions, and whether the
deck itself should change (6 Basics is very thin). Deck building is a separate step to
take once play is sensible.
