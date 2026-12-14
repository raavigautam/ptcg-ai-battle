# Deck

The place to record which 60 cards the agent starts with, the deck we want to move to,
and how it's meant to play. **Update this file in the same commit as any change to
`agent/deck.csv`**, and add a line to the change log at the end.

Deck rules (60 cards, IDs from the competition card list, at most 4 of a name, at least
one Basic) are in [game-rules.md](game-rules.md#deck-building). A deck the engine rejects
loses the match.

## Current deck (`agent/deck.csv`)

The competition's sample deck, unchanged since the baseline (commit bcd352e). Card names
are left out here because the sample's card data is licensed; the replay viewer shows
the full list. Shape: 6 Basic Pokémon, 4 Stage 1 Mega ex, 10 Supporters, 4 Items,
1 Tool, 35 Basic Water Energy.

Known weaknesses ([analysis](../evals/error_analysis/2026-12-14_v0-vs-first-railway.md)):
only 4 Basics can become the attacker; 35 energy floods the hand; less search than
`first`'s deck.

## Candidate deck: Metal pivot-and-accelerate toolbox (owner's pick, 2026-12-14)

**Status: proposed. Not yet checked against the competition card list or the engine,
not in `deck.csv`.**

### List

| Count | Card | Set | Role |
|---|---|---|---|
| **Pokémon (16)** | | | |
| 3 | Steven's Beldum | DRI 143 | Basic, evolves to Metang |
| 2 | Steven's Metang | DRI 144 | Stage 1 |
| 3 | Steven's Metagross ex | DRI 145 | Stage 2; X-Boot energy acceleration, bench battery |
| 2 | Mega Kangaskhan ex | MEG 182 | 300 HP Basic; Run Errand draw engine and heavy finisher (any Energy) |
| 1 | Mega Skarmory ex | POR 55 | Main Metal attacker |
| 1 | Mega Mawile ex | MEG 94 | Secondary Basic Metal attacker |
| 1 | Genesect ex | BLK 67 | Searches out Metang / Metagross ex |
| 2 | Latias ex | SSP 239 | Skyliner: free retreat for the Active. 2 copies so it's rarely prized |
| 1 | Fezandipiti ex | SFA 38 | Flip the Script: draw 3 after an opponent's knockout |
| **Trainers (32)** | | | |
| 4 | Lillie's Determination | MEG 119 | Supporter, draw |
| 4 | Team Rocket's Petrel | DRI 176 | Supporter, search a Trainer |
| 2 | Boss's Orders | MEG 114 | Supporter, gust a benched Pokémon |
| 1 | Judge | POR 76 | Supporter, hand disruption |
| 4 | Ultra Ball | MEG 131 | Item, search a Pokémon |
| 4 | Rare Candy | MEG 125 | Item, Basic to Stage 2 |
| 3 | Poké Pad | POR 81 | Item, search |
| 2 | Buddy-Buddy Poffin | TEF 144 | Item, bench small Basics |
| 2 | Energy Recycler | DRI 164 | Item, energy back to deck |
| 2 | Night Stretcher | SFA 61 | Item, recover a Pokémon or energy |
| 1 | Precious Trolley | SSP 185 | Item, ACE SPEC (1 allowed) |
| 3 | Full Metal Lab | TEF 148 | Stadium, Metal Pokémon take 30 less damage |
| **Energy (12)** | | | |
| 6 | Basic Metal Energy | | |
| 6 | Basic Psychic Energy | | |

Totals: 16 + 32 + 12 = 60. At most 4 of any name, 1 ACE SPEC.

### Strategy (owner's plan)

The deck plays as a **pivot-and-accelerate toolbox**. Metagross ex tops out at 200 damage
alone, so the win condition is not attacking with Metagross every turn. It is keeping
one or two Metagross ex on the bench as energy batteries while free-retreat draw engines
and counter-attackers cycle through the Active spot.

**Turn by turn**

1. **First turn: flood the bench and set up the free-retreat loop.**
   - Top priority: find Team Rocket's Petrel (or Precious Trolley directly) to fill
     the bench.
   - Get 2 Beldum, 1 Genesect ex, 1 Latias ex and 1 Mega Kangaskhan ex.
   - Make Mega Kangaskhan ex the Active if possible: 300 HP absorbs early hits, and
     Run Errand draws 2 before passing.
2. **Second turn: evolve Metagross ex and start the energy engine.**
   - Use Genesect ex and Rare Candy (found with Petrel or Ultra Ball) to get at least
     one Metagross ex.
   - Use X-Boot at once to put 1 Psychic and 1 Metal Energy from the deck onto bench
     attackers.
   - To dig deeper before attacking: keep Kangaskhan Active, use Run Errand (draw 2),
     then Latias ex's Skyliner to retreat it for free into the ready attacker.
3. **Mid to late game: sweep and recycle energy.**
   - Use X-Boot every turn so a backup attacker is always charged on the bench before
     the Active goes down.
   - Once 4–6 energy are in the discard pile, play Energy Recycler so X-Boot always
     has targets in the deck.

**Which attacker to power up**

| Opponent's board | Attacker | Why |
|---|---|---|
| 300+ HP tanks and Mega ex | Mega Kangaskhan ex | X-Boot loads any energy onto it; 200 base plus 50 per heads clears big HP |
| Standard 2-prize ex, Basic rush | Mega Skarmory ex or Metagross ex | Bulky Metal attackers with Full Metal Lab (-30 damage) force 2-hit trades |
| Dragon decks | (Lillie's Clefairy ex: not in the list, see open questions) | Fairy Zone gives Dragons Psychic weakness |
| Spread / effect-heavy decks | (Jellicent ex: not in the list, see open questions) | Item lock while Metagross powers up |

**Three rules to avoid losing**

1. **Protect 3-prize Mega Pokémon.** A knocked-out Mega ex gives 3 prizes. Never end a
   turn with a damaged Mega Kangaskhan ex Active if the opponent can finish it: retreat
   it for free with Latias ex.
2. **Don't over-bench.** Mid-game, keep a bench slot open to drop Fezandipiti ex right
   after an opponent's knockout (draw 3).
3. **Save Boss's Orders and Judge for the last 2 prizes.** Use Boss's Orders on a
   benched 2-prize support Pokémon (Latias ex, Fezandipiti ex, Genesect ex) for the
   winning knockout.

### Open questions before adopting it

1. **Is every card in the competition's card list, and does the engine implement it?**
   The deck can only use IDs from the competition's card data. The current sample is
   from a different card pool, so some of these sets may be missing. Check on Railway
   (only it has the data), map each card to its ID, and list anything missing with
   substitutes.
2. **Two cards in the strategy aren't in the list:** Lillie's Clefairy ex and
   Jellicent ex. Add them (and cut what?), or drop those rows from the plan.
3. **Rare Candy:** the note says "add your 4th copy", but the list already has 4.
4. **Engine timing:** no Supporter on the very first turn of the game and no evolving
   (or Rare Candy) before turn 3. Going first, "Petrel on turn 1" isn't possible, so the
   first turn has to lean on Ultra Ball, Poffin, Poké Pad and Precious Trolley. Going
   second, Petrel works. This affects whether to choose to go first with this deck.
5. **The agent has to play it.** v0 picks moves at random and would waste this deck.
   The plan above becomes rules for the agent: bench order, Active choice, when to use
   Run Errand, X-Boot and Skyliner, which attacker to charge, and when to play Boss's
   Orders. The deck change and the play rules should be built and tested together.

### How it gets adopted

1. Resolve the open questions; write the 60 IDs to a candidate deck file.
2. Saved-position tests for its key plays (X-Boot targets, free retreat out of a
   knockout, Boss's Orders for the last prizes).
3. Eval stage 2 on Railway: the same agent with the current deck vs with the candidate,
   each against `first` and head to head, 2000+ matches, 95% margins.
4. If it wins, replace `agent/deck.csv`, update "Current deck" above and the change log.

## Change log

- 2026-12-14: File created. Current deck = the sample. Owner's Metal toolbox deck and
  strategy recorded as the candidate; not yet checked against the card list.
