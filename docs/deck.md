# Deck

The place to record which 60 cards the agent starts with, the deck we want to move to,
and how it's meant to play. **Update this file in the same commit as any change to
`agent/deck.csv`**, and add a line to the change log at the end.

Deck rules (60 cards, IDs from the competition card list, at most 4 of a name, at least
one Basic) are in [game-rules.md](game-rules.md#deck-building). A deck the engine rejects
loses the match.

## Current deck (`agent/deck.csv`)

**Mega Lopunny ex** (`decks/mega_lopunny.csv`), since 2026-12-17, for agent v11 (strategy:
[docs/strategy/v11.md](strategy/v11.md) sections 11.2 and 14, owner's decision). It is the meta report's
meta-849 list, card ids straight from the replays: one exact list in 578 of the archetype's 619 seats,
18 teams, 56.2% ± 3.9% Bo3 match wins over 2026-12-09..15 and 57.4% ± 4.0% in the top half of episodes
([meta report](../evals/2026-12-16_meta-report.md)). The owner picked it as the cleaner signal than
meta-756 (many teams play one list, and its rate holds in the top half). Step 3a's move models were
trained on index.json's `modal` list for attacker 849, which must match this file (checked when the
agent-half run's `move_models/index.json` is vendored into `agent/move_models/`).

| Count | Card id |
|---|---|
| 3 | 849 (Mega Lopunny ex, main attacker) |
| 3 | 848 |
| 2 | 3 |
| 4 | 11 |
| 1 | 13 |
| 4 | 66 |
| 2 | 174 |
| 4 | 305 |
| 1 | 860 |
| 1 | 861 |
| 4 | 1086 |
| 4 | 1121 |
| 3 | 1124 |
| 4 | 1152 |
| 3 | 1174 |
| 2 | 1182 |
| 4 | 1225 |
| 4 | 1227 |
| 4 | 1229 |
| 3 | 1264 |

Card names come from the card data, which only Railway has: the build run prints them with
`tools/deck_check.py` and this table gets them then (the ids are what the engine plays).

**How it plays (v11.2):** no card-specific rules (v11 principle 1). Our policy is the v11 move model for this
deck on the v11 encoder, fine-tuned on top players' leaderboard games (`ft-849`, shipped as
`agent/policy_weights.npz`; [v11.2](strategy/v11.2.md)); the whole-turn search may replace its move (no v9 2-ply fallback),
playing the opponent's replies with their deck's move model and scoring with the chain (step 3b);
the first legal answer is the last resort on any failure. Assembly: `agent/main.py`'s docstring.

## Previous deck: the Ogerpon / Kangaskhan toolbox (v9, v10; sub-v9 to sub-v9.2; kept in `agents/v9`, `agents/v9_1`, `agents/v9_2`)

**The Teal Mask Ogerpon ex / Mega Kangaskhan ex toolbox** (`decks/ogerpon_kangaskhan.csv`, names
in [`decks/ogerpon_kangaskhan.txt`](../decks/ogerpon_kangaskhan.txt)), since 2026-12-16, for agent
v9 (strategy: [docs/strategy/v9.md](strategy/v9.md), owner's decision). 17 Pokémon / 28 Trainers /
15 Energy. It is the most common exact list of the ladder's best archetype: 3,728 of 6,370 seats,
57.3% ± 1.2% Bo3 match wins over 2026-12-09..15, 54.5% in the top half of episodes, 15 teams
([meta report](../evals/2026-12-16_meta-report.md); win rate mixes deck and pilot strength). The
card ids come straight from those replays (meta-756), so the engine has played the list thousands
of times. Mega Lopunny ex (meta-849) is the second candidate.

| Count | Card |
|---|---|
| **Pokémon (17)** |  |
| 4 | Teal Mask Ogerpon ex |
| 2 | Mega Kangaskhan ex |
| 2 | Latias ex |
| 2 | Lillie's Clefairy ex |
| 2 | Meowth ex |
| 1 | Wellspring Mask Ogerpon ex |
| 1 | Chi-Yu |
| 1 | Munkidori |
| 1 | Fezandipiti ex |
| 1 | Pecharunt |
| **Trainers (28)** |  |
| 4 | Lillie's Determination |
| 3 | Boss's Orders |
| 1 | Ciphermaniac's Codebreaking |
| 1 | N's Plan |
| 4 | Energy Switch |
| 4 | Ultra Ball |
| 3 | Bug Catching Set |
| 2 | Night Stretcher |
| 2 | Tera Orb |
| 1 | Unfair Stamp |
| 3 | Area Zero Underdepths |
| **Energy (15)** |  |
| 11 | Basic {G} Energy |
| 4 | Prism Energy |

**How it plays (v9):** no card-specific rules. The policy prior learns this deck's play from the
top-half Kaggle players who piloted it (Mode A, anchors Teal Mask Ogerpon ex + Mega Kangaskhan ex),
the v8 2-ply search may override it at high-leverage picks, and a generic fallback plays
multi-card picks (bench and search picks take all allowed). The cards' text has not been read
against the card data yet (no rules depend on it).

## Previous deck: the v6 Metal toolbox (v6, v7, v8; sub-v6 to sub-v8; kept in `agents/v6`..`agents/v8`)

**The v6 Metal toolbox** (`decks/metal_toolbox_v6.csv`, list in
[`decks/metal_toolbox_v6.txt`](../decks/metal_toolbox_v6.txt)), since 2026-12-15, for agent v6
(strategy: [docs/strategy/v6.md](strategy/v6.md)). 18 Pokémon / 28 Trainers / 14 Energy. Changes
from the v4.1 deck (used by v4.1, sub-v4 and sub-v5): **+2 Basic Metal Energy (7 → 9)**, **+1
Deoxys (1 → 2)**, −1 Steven's Metang (3 → 2), −1 Poké Pad (3 → 2), −1 Full Metal Lab (1 → 0).
Why (owner, from the [sub-v5 analysis](../evals/error_analysis/2026-12-15_sub-v5-leaderboard.md)):
101 of 137 turns without an attack in sub-v5's losses had no energy in hand, and against Crustle
one more non-ex hit would have finished a 30-HP Crustle. How it plays: as v4.1, plus v6's rules
(Deoxys and Metang are kept and brought back against any wall; Energy Recycler refills a type
that runs out). Petrel can no longer fetch Full Metal Lab. Under test: deck alone vs sub-v5 and
rules alone are measured apart (stage 2). `agents/v5` keeps sub-v5 (v4.1 deck) as the baseline.

## Previous deck: the v4.1 Metal toolbox (v4.1, sub-v4, sub-v5; kept in `agents/v4` and `agents/v5`)

`decks/metal_toolbox_v4_1.csv`, list in [`decks/metal_toolbox_v4_1.txt`](../decks/metal_toolbox_v4_1.txt):
12 energy (7 Metal, 5 Psychic), 1 Deoxys, 3 Metang, 3 Poké Pad, 1 Full Metal Lab. v4.1 was 36.9%
vs v2 with it. The v4 deck (`decks/metal_toolbox_v4.txt`) failed stage 2: 37.9% vs v2 even with
the old rules. `agents/sub_v3` keeps the agent and deck before it (sub-v3).

## Previous deck: the v3 Metal toolbox (v3, sub-v2 and sub-v3, kept in `agents/v3` and `agents/sub_v3`)

`decks/metal_toolbox_v3.csv`, list in [`decks/metal_toolbox_v3.txt`](../decks/metal_toolbox_v3.txt).
With v3's rules it went 97.7% vs `first` and 47.7% vs v2 (a small regression, ±2.2%); on the
first ladder its average on the 8 hard decks was 52.6% vs v2's 52.0%.

## Previous deck: the Metal toolbox (v1–v2, `decks/metal_toolbox.csv`, kept in `agents/v2/deck.csv`)

The Metal toolbox below, used from v1 (commit 13ee3f5) to sub-v1. v2's rules
(going first) win 98.3% ± 0.8% vs `first` and 84.4% ± 2.2% vs v1 with the same deck
([results](../evals/2026-12-14_v2-first-run.md)). v1 with it: 95.8% ± 1.8% vs `first` (local runner),
97.0% ± 1.5% in Kaggle's environment ([results](../evals/2026-12-14_v1-first-run.md)).
Rules and deck changed together, so how much each one adds is not measured yet.

## Previous deck: the sample (v0, kept in `agents/v0/deck.csv`)

The competition's sample deck, used until v1. Card names
are left out here because the sample's card data is licensed; the replay viewer shows
the full list. Shape: 6 Basic Pokémon, 4 Stage 1 Mega ex, 10 Supporters, 4 Items,
1 Tool, 35 Basic Water Energy.

Known weaknesses ([analysis](../evals/error_analysis/2026-12-14_v0-vs-first-railway.md)):
only 4 Basics can become the attacker; 35 energy floods the hand; less search than
`first`'s deck.

## Metal pivot-and-accelerate toolbox (owner's pick, 2026-12-14; v1–v2 deck)

**Status: in `agent/deck.csv` since v1 (2026-12-14). All 60 cards are in the competition
card list and the engine accepts and plays the deck.** The list is [`decks/metal_toolbox.txt`](../decks/metal_toolbox.txt), its card
IDs [`decks/metal_toolbox.csv`](../decks/metal_toolbox.csv); `tools/deck_check.py` checks it.

**Card-list check** (Railway run `20261214-043651_1be24e35-925b-44`, commit d86d79b): every
card resolved by name to exactly one ID, alternates included (Mega Mawile ex, a 2nd
Genesect ex). The engine accepted the deck (0 errors in 50 matches). With random play it
went 3–47 vs `first` (games average 21 turns), which says nothing about the deck yet. Over
the 112 games every Trainer in the list was offered and played (Rare Candy 33 times),
abilities were used 577 times and evolutions 127 times, so the cards' effects run.
Not yet checked: that each card's text in the engine matches the numbers in the play
rules below.

### List

| Count | Card | Set | Role |
|---|---|---|---|
| **Pokémon (16)** | | | |
| 3 | Steven's Beldum | DRI 143 | Basic, evolves to Metang |
| 2 | Steven's Metang | DRI 144 | Stage 1 |
| 3 | Steven's Metagross ex | DRI 145 | Stage 2; X-Boot energy acceleration, bench battery |
| 2 | Mega Kangaskhan ex | MEG 182 | 300 HP Basic; Run Errand draw engine and heavy finisher (any Energy) |
| 1 | Mega Skarmory ex | POR 55 | Main Metal attacker |
| 1 | Lillie's Clefairy ex | | Dragon counter: Fairy Zone gives opposing Dragons Psychic weakness. Replaces Mega Mawile ex (MEG 94), which stays as the alternate |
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
| 300+ HP tanks and Mega ex | Mega Kangaskhan ex | 200 base plus 50 per heads clears big HP. Its energy comes from the manual attachment: X-Boot only attaches to Psychic and Metal Pokémon, and Kangaskhan is Colorless (card data) |
| Standard 2-prize ex, Basic rush | Mega Skarmory ex or Metagross ex | Bulky Metal attackers with Full Metal Lab (-30 damage) force 2-hit trades |
| Dragon decks | Any charged attacker with Lillie's Clefairy ex on the bench | Fairy Zone gives Dragons Psychic weakness, so 200-damage hits double |
| Spread / effect-heavy decks | Mega Kangaskhan ex (300 HP) behind Full Metal Lab | Jellicent ex was cut (see decisions) |

**Three rules to avoid losing**

1. **Protect 3-prize Mega Pokémon.** A knocked-out Mega ex gives 3 prizes. Never end a
   turn with a damaged Mega Kangaskhan ex Active if the opponent can finish it: retreat
   it for free with Latias ex.
2. **Don't over-bench.** Mid-game, keep a bench slot open to drop Fezandipiti ex right
   after an opponent's knockout (draw 3).
3. **Save Boss's Orders and Judge for the last 2 prizes.** Use Boss's Orders on a
   benched 2-prize support Pokémon (Latias ex, Fezandipiti ex, Genesect ex) for the
   winning knockout.

### Card text checked against the card data (2026-12-14)

Two claims in the plan above don't match the card list; v1 follows the card list:

- **X-Boot** searches a Basic Psychic and/or a Basic Metal Energy and attaches them to
  your **Psychic and Metal** Pokémon only. It can't power Mega Kangaskhan ex (Colorless).
- **Skyliner** (Latias ex) is passive: while Latias ex is in play, **your Basic Pokémon
  have no Retreat Cost**. Metang and Metagross ex (evolved) still pay theirs.
- `first`'s Snover and Mega Abomasnow ex are **weak to Metal**: Metal attacks do double.

### Decisions (owner, 2026-12-14)

| # | Question | Decision | Still to check |
|---|---|---|---|
| 1 | Are the cards in the competition card list, and does the engine run them? | **Yes, all 60** (see the card-list check above). Was: check before anything else: `tools/deck_check.py` on Railway maps each card to its ID, lists missing ones with similar names, and plays the deck vs `first` through the engine. If DRI / MEG / POR are missing, the shell can't be ported 1:1; switch to an engine-supported Metal/Psychic acceleration line rather than playing cards without their effects | Done |
| 2 | Lillie's Clefairy ex and Jellicent ex | **Cut Jellicent ex** (a second evolution line clogs the bench and the rules). **Add 1 Lillie's Clefairy ex for Mega Mawile ex** if the card list has it; otherwise keep Mawile or play a 2nd Genesect ex | Done: Clefairy is in the card list |
| 3 | Rare Candy count | Keep 4 (already 4) | — |
| 4 | Go first or second? | **Go first** since v2 (measured: v2 going first beat v2 going second 57.2% ± 3.1% over 1000 matches, run `20261214-054307_744ca2d0-2c73-4c`). Was **go second** when choosing: Petrel on our first turn, first attachment, and Metagross ex via Rare Candy on our second turn either way. Going first, turn 1 is Items only: Precious Trolley, Buddy-Buddy Poffin (Beldum), Ultra Ball (Latias ex if the Active has a retreat cost, else Beldum), Poké Pad (Beldum), then attach to Kangaskhan if Active, else a benched Beldum | Measure it: v1 choosing first vs second, head to head. With the sample deck and random play, going first won more (26% vs 19%) |
| 5 | The agent has to play it | v1 play rules below, built together with the deck | Saved-position tests, Railway runs |

### Play rules (v1 spec, owner, 2026-12-14)

Ordered each turn, before attacking. Card text (HP, damage, costs, abilities) is the
owner's reading; check it against the competition card data before relying on numbers.

**1. Bench and search targets.** Fill missing roles in this order: Beldum, Beldum,
Latias ex (if none in play), Genesect ex (if none in play and no Metagross ex in hand),
Mega Kangaskhan ex (if none in play), Lillie's Clefairy ex (only if the opponent has a
Dragon in play or discard). Keep one bench slot open in the early and mid game for
Fezandipiti ex or Clefairy. Never bench a second Latias ex, Genesect ex or Fezandipiti ex
unless the first is prized or discarded.

**2. Abilities and evolution, in order.**
1. Fezandipiti ex, Flip the Script: if the opponent knocked out one of ours last turn and
   the deck has 3+ cards.
2. Genesect ex: search Metagross ex (or Metang if no Rare Candy) when a Beldum or Metang
   in play can use it.
3. Evolve: Beldum to Metagross ex with Rare Candy as soon as allowed (turn 3+);
   otherwise Beldum to Metang to Metagross ex.
4. Metagross ex, X-Boot: every Metagross ex, every turn, before the manual attachment:
   1 Psychic + 1 Metal from the deck onto the chosen attacker that still needs energy.
5. Pivot-draw loop (Latias ex in play, Kangaskhan in play, deck 4+): if Kangaskhan is on
   the bench and the Active is a Basic, retreat for free (Skyliner) and promote
   Kangaskhan; use Run Errand (draw 2); after Trainers, if Kangaskhan isn't this turn's
   attacker or is in knockout range, retreat it for free and promote the attacker.

**3. Supporters (one per turn) and Trainers.**
- Petrel: our first turn going second, find Precious Trolley (fewer than 3 core Basics
  benched) or Ultra Ball / Poffin; later, find Rare Candy when Beldum is in play and
  Metagross ex in hand (or vice versa via Genesect ex).
- Boss's Orders: only for a knockout that takes our last prizes, or to one-shot a key
  benched engine or charged attacker when our Active survives the counter-attack. Never
  for chip damage.
- Lillie's Determination: hand of 4 or fewer, or no playable evolution or search left.
- Judge: opponent's hand 6+ and our hand lacks Rare Candy, Metagross ex and a lethal
  Boss's Orders.
- Energy Recycler: 4+ basic energy in the discard and 2 or fewer in the deck, before
  X-Boot.
- Full Metal Lab: when no Stadium is in play (or to replace the opponent's), if our
  Active or chosen attacker is Metal.

**4. Choosing the attacker.**

| Priority | Attacker | When |
|---|---|---|
| 1 | Any charged attacker, with Lillie's Clefairy ex benched | Opponent's Active is a Dragon (Psychic weakness doubles 200 to 400) |
| 2 | Mega Kangaskhan ex (3 Colorless) | Opponent's Active has more than 200 HP, Kangaskhan has 3+ energy and won't be knocked out back for 3 prizes |
| 3 | Mega Skarmory ex or Metagross ex | Opponent's Active has 200 HP or less, or Kangaskhan is in knockout range and must stay benched |

**3-prize guardrail:** before ending a turn with Kangaskhan Active, if its HP is at or below
the most damage the opponent's board can deal and Latias ex is in play, retreat it and
promote a 2-prize attacker.

**What to measure:** win rate (vs `first`, vs the current deck, head to head), how often
Metagross ex is in play by our second turn, Run Errand uses per game.

### How it gets adopted

1. ~~Run `tools/deck_check.py decks/metal_toolbox.txt --games 50` on Railway~~ Done
   2026-12-14: all found, 0 errors.
2. ~~Saved-position tests~~ Done: `tests/test_positions.py` (15 positions: attack vs end,
   bench before attacking, Rare Candy timing, X-Boot before attaching, Metal energy
   target, free pivot, go second, setup, search, discard, promote, damage target).
   v1 is in `agent/main.py` and the deck in `agent/deck.csv` on branch
   `claude/admiring-hawking-q1hfck`; `agents/v0` keeps v0 with the sample deck.
3. Eval stage 2 on Railway: the same agent with the current deck vs with the candidate,
   each against `first` and head to head, 2000+ matches, 95% margins.
4. If it wins, replace `agent/deck.csv`, update "Current deck" above and the change log.

## v3 candidate deck (owner's v3 plan, 2026-12-14)

**Status: current deck since 2026-12-14 (sub-v2).** List in [`decks/metal_toolbox_v3.txt`](../decks/metal_toolbox_v3.txt).
Changes from the current deck: cut Mega Kangaskhan ex ×2 (3 prizes each, the most costly
leaderboard loss cause) and one Latias ex; add a 3rd Steven's Metang (evolve naturally under
Item lock, a non-ex attacker against Crustle), a 2nd Genesect ex and Meowth ex (Last-Ditch
Catch: search a Supporter when benched). Card check (run `20261214-070137_5317b047-0f87-47`):
all 60 resolve, the engine plays it, 50–0 vs `first` with v2's rules. It is tested after
v3's rules, on its own A/B, so each change's effect is known.

Card facts checked for v3 (same run): Crustle (DRI) blocks all damage from Pokémon ex and
its Superb Scissors ignores effects on our Active (Full Metal Lab doesn't reduce it);
Budew's Itchy Pollen stops Items for one turn; Teal Mask Ogerpon ex and Dragapult ex take no
damage on the bench (Tera); Fairy Zone makes {N} Pokémon weak to {P}; Steven's Metang (not
an ex) hits 70 and can't attack next turn; **Latias ex's Eon Blade also can't attack the
next turn**; Full Moon Rondo is 20 + 20 per benched Pokémon (both sides).

**v3 play rules (under test, not shipped).** v3's rule changes for this deck, from the
leaderboard losses, the Gemini reviews and the owner's guardrails (Judge at 2 prizes or a
big opponent hand, never promote an unready Metagross ex, no Fezandipiti ex against spread
with a full hand, Night Stretcher priorities, X-Boot energies on one target) are listed
with their switches and results in [`evals/2026-12-14_v3-run.md`](../evals/2026-12-14_v3-run.md).
They join the play rules above only once they pass the build-up A/B against v2.

**Promotion rule `mega_promote`: tried and dropped.** Promoting an unready 3-prize Pokémon
last lost to v2 in every A/B (about −3 points); the owner kept `mega_pivot` instead
([analysis](../evals/error_analysis/2026-12-14_ladder-losses-hand-read.md)).

**Retreat rule `mega_pivot` (kept, owner 2026-12-14; passed stage 2).** On our turn, a 3-prize Pokémon in the Active spot
that can't attack this turn (more than one energy short, or one short with no energy in
hand) retreats when retreat is free (its own cost or Latias ex's Skyliner), into a ready
attacker or a shield (any non-Beldum Pokémon worth fewer than 3 prizes). In sub-v2's ladder
losses an unready Skarmory ex was Active on our turn 21 times, retreat was offered every
time, and we retreated 0 times. It generalises v3's Kangaskhan pivot (`kanga_pivot`).

## v4 deck (strategy doc, owner's choices, 2026-12-14)

**Status: current deck since 2026-12-14 (agent v4, under test).** List in
[`decks/metal_toolbox_v4.txt`](../decks/metal_toolbox_v4.txt); plan in
[docs/strategy/v4.md](strategy/v4.md). Changes from the v3 deck: out Mega Skarmory ex,
Meowth ex, 3 Poké Pad, 1 Rare Candy, 2 Full Metal Lab; in 2 Drilbur (PBL 46) + 1 Mega
Excadrill ex, 2 Deoxys (CRI 32, the owner's pick of the four), a 2nd Latias ex, a 2nd
Lillie's Clefairy ex, a 2nd Judge; energy 7 Metal / 5 Psychic. All 60 cards resolve and the
engine plays it (run `20261214-180937_940be13c-1c34-4d`).

How it plays (rules in `agent/main.py`, v4):
- **Mega Excadrill ex** (3 prizes, 340 HP, retreat 4; Latias ex doesn't free a Stage 1):
  Drilbur is benched, evolves on the bench only (an Active Drilbur retreats for free first),
  and X-Boot charges Excadrill to 5 Energy: 200 damage at 3 Metal, 330 with 2 more. X-Boot
  can't attach to Drilbur (Fighting). An unready Excadrill is never promoted.
- **Psychic Weakness:** when the opponent's Active is weak to Psychic (Mega Lucario ex, or a
  Dragon under Fairy Zone: Dragapult ex, Raging Bolt ex) and Latias ex (200, doubled),
  Clefairy ex or Deoxys can knock it out, that Pokémon gets X-Boot and the manual energy,
  then the Active pivots into it.
- **Deoxys CRI 32** (1 prize, 120 HP, not an ex): 120 for 3 Psychic, and 120 to a benched
  Pokémon with 2 extra Energy. It damages Crustle; benched first against Crustle.

## v4.1 deck (owner, 2026-12-14)

**Status: current deck since 2026-12-14 (agent v4.1, under test).** The v4 deck with Drilbur,
Deoxys and Clefairy ex cut to 1 each, 3 Poké Pad back, Rare Candy back to 4 and Judge down to
1 (18 Pokémon, 30 Trainers, 12 Energy). Plays like the v4 deck, but the Beldum engine comes
first: Drilbur and Deoxys wait for two Beldum lines (Deoxys earlier against Crustle or Mega
Lucario ex), and Deoxys is the main attacker only against Crustle.

## Opponent pool (`decks/pool/`)

Decks our agent is tested against in the ladder (stage 4), listed in `decks/pool/pool.json`
with their source: `ladder: <player>` (the real deck from leaderboard replays,
`tools/opponent_pool.py`) or `gemini` (a deck the opponent builder proposed and the code
and engine accepted, `tools/opponent_builder.py`). They're played by a pilot, not by their owners' strategies: `agents/pilot` (first
options, too weak) or `agents/search_pilot` (`PILOT=search`, searches through the engine).
`kaggle_v2` records sub-v1's real result against each real deck, for calibrating the ladder. One or two real decks are held out (never studied while
tuning). See `docs/architecture.md` §6.8.

## Change log

- Owner reference — [Big-body battery](../decks/big-body-battery.md), the Steven's Metagross ex / Mega Excadrill ex / Mega Gardevoir ex TCG Live export and playbook. Active deck unchanged.
- 2026-12-17: `agent/deck.csv` is now Mega Lopunny ex (meta-849, `decks/mega_lopunny.csv`; owner's
  decision 11.2 in docs/strategy/v11.md), for v11; the Ogerpon / Kangaskhan toolbox stays in `agents/v9`.
- 2026-12-16: `agent/deck.csv` is now the Teal Mask Ogerpon ex / Mega Kangaskhan ex toolbox (meta-756,
  owner's decision after the meta report), for v9; the v6 Metal toolbox stays in `agents/v8`, and v6's
  rules no longer run in `agent/` (docs/strategy/v9.md).
- 2026-12-14: v4.1 deck is now `agent/deck.csv` (docs/strategy/v4.1.md), replacing the v4 deck,
  which lost stage 2.
- 2026-12-14: v4 deck is now `agent/deck.csv` (docs/strategy/v4.md; Deoxys CRI 32 by the owner's
  choice). The previous agent and deck are frozen in `agents/sub_v3`.
- 2026-12-14: v3 deck is now `agent/deck.csv` (IDs resolved on Railway, deployment
  `fcaff971`), by the owner's decision to submit v3 with it (sub-v2).
- 2026-12-14: Pool committed: 23 real decks (self-play removed) and 6 Gemini decks;
  Trynewthing and the Slowpoke deck held out; `kaggle_v2` results added.
- 2026-12-14: File created. Current deck = the sample. Owner's Metal toolbox deck and
  strategy recorded as the candidate; not yet checked against the card list.
- 2026-12-14: Owner's decisions: Lillie's Clefairy ex in for Mega Mawile ex, Jellicent ex
  cut, go second, v1 play rules recorded. List in `decks/metal_toolbox.txt`, checker
  `tools/deck_check.py` added.
- 2026-12-14: Card-list check passed on Railway (run `20261214-043651_1be24e35-925b-44`):
  all 60 cards found, engine accepts and plays the deck. IDs in `decks/metal_toolbox.csv`.
- 2026-12-14: v1 built for this deck (`agent/main.py`, scoring rules) with 15
  saved-position tests. Card-text corrections: X-Boot only powers Psychic/Metal
  Pokémon; Skyliner is a passive free retreat for Basics.
- 2026-12-14: `agent/deck.csv` is now the Metal toolbox (v1); the sample deck moves to
  `agents/v0/`. Stage 3 (Kaggle's environment) passed: 485–15 vs `first`, 0 errors.
- 2026-12-14: Decision 4 reversed: the agent goes first (v2 A/B, see `evals/2026-12-14_v2-first-run.md`).
- 2026-12-14: v3 rules (same deck) and the v3 candidate deck list; see `evals/2026-12-14_v3-run.md`.
- 2026-12-14: v3 play rules note (owner's guardrails, under test) added to the v3 section.
- 2026-12-14: Opponent pool section: `decks/pool/` for ladder opponents.
- 2026-12-15: `agent/deck.csv` is the v6 deck (9 Metal / 5 Psychic, 2 Deoxys, 2 Metang, 2 Poké Pad,
  no Full Metal Lab), owner's v6 strategy doc; v4.1 deck moves to "Previous" (`agents/v5`).

## Big-body battery reference

The [mapped 60](../decks/big-body-battery.md) passed Railway engine validation. See [episode coverage](../evals/2026-12-19_battery-feasibility.md) before benchmarking. The active deck is unchanged.

2026-12-19 — [Battery V11.4 pilot](../decks/battery_v11_4.csv) uses the
[validated export](../decks/big-body-battery.md) with Switch. The control
in agent/deck.csv stays on V11.3 Mega Lopunny ex.
