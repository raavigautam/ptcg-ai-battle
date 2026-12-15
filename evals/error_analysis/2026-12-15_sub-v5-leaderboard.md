# sub-v5 on the leaderboard: what the four fixes did, and what still loses games (2026-12-15)

The owner asked for an error analysis of sub-v5's real leaderboard games, with the
learnings written down. I read the games myself; there was no Gemini review.

## Data

| | sub-v5 (59888393) | sub-v4 (59885345), for comparison |
|---|---|---|
| Agent | v5: v4.1 deck + `xboot_type`, `paid_retreat`, `low_deck`, `crustle_keep` | v4.1 + `drilling`, same deck |
| Score at 01:28 UTC 2026-12-15 | 417.6 | 426.6 |
| Ladder matches (Bo3) | 30–33 (47.6% ± 12.3%) | 33–41 (44.6% ± 11.3%) |
| Games | 77–80 (49.0% ± 7.8%) | 82–95 (46.3% ± 7.3%) |
| Opponent decks seen | 46 distinct | 55 distinct |
| Errors / timeouts | 0 | 0 |

- **Run:** `20261215-012831_fc94e278-325a-48`, `main` commit `37a19a4`.
  - `RUN_CMD` was `kaggle_episodes.py 59888393`, then `kaggle_episodes.py 59885345`, then
    `analyze_losses.py`.
  - The replay viewer links are private and valid until 2026-12-22. They are in the
    session log, not in git.
- Validation self-play (one episode each) is left out of every count.
- The score gap (417.6 vs 426.6) is well inside the noise. **The leaderboard can't tell
  sub-v5 from sub-v4 yet**, and v5's +4 points against sub-v4 in local A/B tests isn't
  visible at this sample size.

**Method.**
1. I parsed every game of both submissions (157 + 177) from the viewer pages. Each page has
   the boards, hand, legal moves and our choice at every decision.
2. I read about 30 of sub-v5's 80 losses turn by turn, choosing games from every opponent
   deck.
3. Each pattern I found was counted by a script over wins and losses of both submissions.
   A pattern counts as a cause only if it is much more common in losses (lessons learned:
   compare losses with wins).
4. Every loss got one main tag (§2).

The scripts are session scratch. Game ids (`ep<episode>_g<game>`) reopen any game in the
viewer.

## 1. Results by opponent deck

Each deck is named after its main attacker. Any deck with Crustle is counted as "Crustle".

| Opponent deck | sub-v5 games W–L | sub-v4 games W–L |
|---|---|---|
| Mega Abomasnow ex (+ Kyogre) | 20–9 | 22–2 |
| Mega Lucario ex | 11–14 | 12–20 |
| Dragapult ex | 10–10 | 6–16 |
| Alakazam (+ Dudunsparce) | 5–11 | 10–8 |
| Hydrapple ex / Meganium (+ Teal Mask Ogerpon ex) | 4–10 | 4–8 |
| Teal Mask Ogerpon ex | 6–5 | 3–5 |
| Crustle (+ Kangaskhan or Diggersby) | **2–8** | **4–16** |
| Mega Kangaskhan ex (no Crustle) | 4–4 | 2–5 |
| Others (8 decks, 2–6 games each) | 15–9 | 19–15 |

- Dragapult ex and Mega Lucario ex look better than sub-v4's results, and Alakazam and
  Abomasnow look worse. None of these four differences is significant: each covers 16–30
  games.
- **Abomasnow.** The losses came mostly from one stronger build (Powerglass, Petrel,
  Surfing Beach): 5–5, where sub-v4 went 6–0. The Belt/Waitress build was 13–4 (sub-v4
  14–2). Watch this, but it isn't a finding yet.
- **Going first vs second:** 46–38 going first (55%), 31–42 going second (42%). Same
  pattern as before; we already choose to go first.

## 2. Why sub-v5 loses: one tag per loss (80 losses)

| Main cause | Losses | Same pattern in wins | sub-v4 losses (95) |
|---|---|---|---|
| **Stalled:** 2+ of our turns (from our 3rd turn on) where no attack was possible | **31** | 6 of 77 | 38 |
| **Outpaced:** they knocked out one of ours almost every turn while we attacked every turn | 20 | — | 25 |
| **Close race:** we took 4–5 prizes | 14 | — | 10 |
| **Early collapse:** no Pokémon left by turn 10 | 8 | 15 (in wins it's the opponent's collapse) | 9 |
| **Walled:** 3+ of our attacks did 0 damage | 7 | 3 of 77 | 13 |

**How the tags were applied, in this order:**
1. Walled: 3 or more attacks that did 0 damage.
2. Early collapse: no Pokémon left by turn 10.
3. Stalled: 2 or more turns with no attack possible.
4. Close race: we took 4 or more prizes.
5. Everything else is "outpaced".

The walled and stalled losses overlap: most of the Crustle stalls are both. I checked the
tags by reading games in each group.

**The prize trade, all games:**

| | They knocked out ours | We knocked out theirs |
|---|---|---|
| In our losses | 3.4 per game, 1.65 prizes each | 1.5 per game, 1.47 prizes each |
| In our wins | 1.3 per game, 1.70 prizes each | 3.0 per game, 1.77 prizes each |

## 3. Did the four v5 fixes work?

| Fix | What we can see in the games | Verdict |
|---|---|---|
| `xboot_type` (no energy a Pokémon can't use) | **Metal on Deoxys before its three Psychic:** sub-v4 did it in 26 games (18 of them losses); sub-v5 in **0**. **Psychic on Mega Excadrill ex before its three Metal:** sub-v4 in 46 games, sub-v5 in **2**. Excadrill attacked 51 times (34 in wins, 17 in losses); in sub-v4 it attacked 45 times | **Works.** Excadrill now attacks, mostly in wins |
| | Side effect: **Steven's Metagross ex holding 2+ energies and no Metal**. sub-v4: 1.2% of our turns; sub-v5: 8.6% (67 turns in wins, 22 in losses). Psychic energy now fills Metagross ex's Colorless slots first, and Metagross ex can't attack until a Metal arrives. Example: `ep130611794_g0` T8–T10. The Metagross ex had Psychic ×2 and Excadrill had Metal ×2, so neither could attack, and the game was lost with 6 prizes left | Watch: more common in wins, so not a loss cause by itself |
| | Deoxys still rarely attacks. It had its three Psychic in 10 games and attacked 11 times (sub-v4: 19 times). **It never attacked a Mega Lucario ex**, and sat Active vs Mega Lucario ex without attacking on 5 turns in losses. Latias ex did the Psychic-weakness work instead (11 attacks into Mega Lucario ex) | Deoxys is not doing its job |
| `paid_retreat` (pay to retreat when our Active does 0) | Fired as designed: **3 paid retreats into Deoxys**, which hit Crustle from 150 to 30 (`ep130618614_g0` T7, `ep130623613_g0` T8, `ep130623613_g1` T7). Then Deoxys (120 HP) was knocked out, and **nothing finished the 30-HP Crustle**. Our ex then hit it for 0 on 2–10 more turns. Per Crustle game, ex attacks into Crustle went from 3.6 (sub-v4) to 4.5 | **Fires, doesn't win.** Crustle is 20% for both submissions (2–8 vs 4–16) |
| `low_deck` (no deck thinning at ≤ 8 cards) | Lillie's Determination / Ultra Ball / Poké Pad at ≤ 8 cards: sub-v4 made 11 such plays across 7 losses; sub-v5 made **0** | **Works.** But we still lost 3 games by running out of cards. All three were stalls against a wall (2 Crustle, 1 Sylveon), where running out of cards was only the end of a game we could no longer win |
| `crustle_keep` (Ultra Ball keeps Deoxys / last Metang) | Deoxys was never discarded in a Crustle game (sub-v4 once). **Metang was discarded 8 times in 10 Crustle games**: the rule only protects the *last* Metang, and only when Deoxys is gone | Works as written; it protects too little (§4.3) |

## 4. Findings

### 4.1 Stalled: we can't attack because we run out of energy (31 losses; the largest group)

- **Turns with no attack**, from our third turn on:

  | | Losses | Wins |
  |---|---|---|
  | sub-v5 | 36% of our turns | 10% |
  | sub-v4 | 44% | 9% |

- On **every** such turn (137 of 137 in sub-v5's losses), no attack was among the legal
  moves. The agent never declined an attack; it simply had nothing ready.
- What those 137 turns looked like:

  | Situation | Turns |
  |---|---|
  | No energy in hand, and X-Boot found nothing to attach (deck out of energy, or no Metagross ex in play) | 58 |
  | X-Boot attached energy, but the Active was still short | 60 |
  | Energy in hand | 32 |

- Of the 60 "X-Boot attached but still short" turns:
  - In 29, all of X-Boot's energy went to the Active and it was still 1–2 short. Usually
    this was a freshly promoted, empty attacker that needs 3 energies and got 2.
  - In 31, some or all went to the bench while the Active was short. Eight of those were
    Latias ex's locked turn (§4.5).
- **Why the energy runs out:**
  - The deck has 12 energies.
  - Every knockout of a powered attacker sends 2–3 energies to the discard. In losses
    they knock out 3.4 of ours per game.
  - Ultra Ball discards are not the cause: we discarded 0.72 energies per lost game and
    0.88 per won game.
  - Spreading is part of it. When a turn ends, wins have more of our Pokémon carrying
    energy (2.48) than losses (1.91). Yet in 9.2% of turns in losses (3.7% in wins) we
    had 3+ energies on board and no Pokémon able to attack.
- **The promoted attacker is usually empty.** After a knockout, the Pokémon we promote is
  2+ energies short 59% of the time in losses and 52% in wins. Promotion itself is right:
  we never promoted an unready Pokémon while a ready one sat on the bench. The difference
  is that losses have about twice as many knockouts to recover from (175 promotions in 80
  losses, 93 in 77 wins).
- **Examples:**
  - `ep130611794_g0` (vs Mega Abomasnow ex): from T8 to T11, no attack with 6 prizes left.
    Genesect ex had M+P, a Metagross ex had P+P, Excadrill had M+M. X-Boot found nothing
    on T10.
  - `ep130609668_g0` (vs Abomasnow): Beldum Active for 6 turns with one energy.
- This is part deck and part play:
  - With 12 energies and one-hit knockouts against us, energy is the limiting resource.
  - The play side is keeping the *next* attacker one turn from ready before the Active
    falls, and not splitting X-Boot between an attacker and a Pokémon that will never
    attack.

### 4.2 Walls the agent doesn't know: Sylveon and Cornerstone Mask Ogerpon ex (7 losses)

- **Attacks that did 0 damage**, where the target was still Active, with the same HP and
  no prize taken, at the start of the opponent's next turn:

  | | In losses | In wins |
  |---|---|---|
  | sub-v5 | **64**, in 11 games | 20, in 4 games |
  | sub-v4 | 79 | 22 |

  | Target, in sub-v5's losses | Attacks for 0 | Attackers |
  |---|---|---|
  | **Sylveon** | **29** | Metagross ex 20, Clefairy ex 8, Latias ex 1 |
  | Crustle | 27 | |
  | Cornerstone Mask Ogerpon ex | 7 | |

- **`ep130616440_g1` (Eevee / Sylveon / Mega Lucario ex):**
  - Clefairy ex attacked a Sylveon for 0 on T16–T20. Metagross ex then attacked it for 0
    on **19 turns** (T20–T40). Neither side took a prize.
  - A Mega Lucario ex sat on their bench throughout (two from T39).
  - We held Boss's Orders on T18–T20 (then Lillie's Determination shuffled it away), and
    two from T40. We played none.
  - We lost by running out of cards on T43, at 6–6 on prizes.
  - The same opponent's game 1 (`g0`) had 10 attacks for 0.
- **Why (code):** `damage()` returns 0 only for Crustle (`CRUSTLE` id). So `paid_retreat`,
  `wall_target` (Boss's Orders around a wall) and the attack scores all believe Metagross
  ex hits Sylveon for 200.
  - What exactly makes Sylveon and Cornerstone Mask Ogerpon ex immune to our attackers
    should be checked against the card text on Railway.
  - The games only show that our ex do 0 to Sylveon, and that our Pokémon with Abilities
    do 0 to Cornerstone Mask Ogerpon ex.
- **Boss's Orders sits in hand against walls.** In sub-v5's losses there were **25 turns**
  where:
  - the opponent's Active was a wall (Crustle, Sylveon or Cornerstone Mask Ogerpon ex),
  - we held Boss's Orders,
  - and their bench had a target that isn't a wall.

  The same was true on only 2 turns in wins. We played Boss's Orders into a wall situation
  6 times in losses.

### 4.3 Crustle: the retreat works, but nothing finishes the job (2–8)

- Crustle (150 HP, 1 prize) stops all damage from our ex. Our non-ex attackers:

  | Attacker | Damage | Note |
  |---|---|---|
  | Deoxys | 120 | 1 copy |
  | Metang | 70 | Can't attack two turns running |
  | Beldum | 30 | |
  | Drilbur | | No Metal slot for X-Boot |

- **What happens:**
  1. `paid_retreat` brings in Deoxys.
  2. Deoxys hits Crustle to 30.
  3. Deoxys is knocked out the next turn.
  4. A 30-HP Crustle then walls us for the rest of the game.
- **One more non-ex hit would have finished Crustle each time:**
  - `ep130618614_g0` T9–T19: two Beldum on the bench with no energy. Beldum's 30 finishes
    a 30-HP Crustle.
  - `ep130623613_g1` T9–T27: Metang (70) on the bench, never powered. Metagross ex attacked
    Crustle for 0 on 9 turns.
  - `ep130623613_g0` T10: we **evolved Metang into Metagross ex** with Crustle at 30 HP.
- **Metang is thrown away:** discarded 8 times in 10 Crustle games (`crustle_keep` guards
  only the last one).
- **The other way to win is Boss's Orders on a non-Crustle Pokémon.** In
  `ep130617690_g0` it would have won:
  - We needed 2 prizes, and a Mega Kangaskhan ex (3 prizes) sat on their bench from T17.
  - We had no Boss's Orders left, and our Active (Genesect ex, 1 energy) couldn't attack.
  - We ran out of cards after 6 turns of `ABILITY; END`, holding two Energy Recyclers we
    never played.
- The Diggersby/Crustle deck adds a lot of Crustle healing and energy. A full answer
  probably needs a deck change (a second non-ex attacker), which is the owner's call.

### 4.4 200 damage into 210 HP: Teal Mask Ogerpon ex left at 10 HP (23 times)

- **Attacks that left the opponent's Active at 1–30 HP:** 22 in sub-v5's losses and 20 in
  its wins.
- Teal Mask Ogerpon ex (210 HP) is most of it: **13 in losses, 10 in wins**, mostly
  Metagross ex's 200 leaving it at 10. sub-v4 did the same 26 times.
  - It's in both the Hydrapple/Meganium deck (4–10) and the Ogerpon deck (6–5).
- Examples:
  - `ep130609611_g0` T7: Ogerpon at 10, then retreated.
  - `ep130614269_g1` T6: Ogerpon at 10, then healed or switched.
- sub-v1's analysis found the same gap ("hits 10 HP short"). Nothing in our deck adds
  damage. A damage Tool (the opponents' Abomasnow decks play Maximum Belt) would be a deck
  change, for the owner.

### 4.5 Latias ex's locked turn (small)

- Latias ex's Eon Blade can't be used two turns running (`docs/deck.md`). The agent
  doesn't know this.
- After an Eon Blade, Latias ex stayed Active and didn't attack:

  | | Turns in losses | Turns in wins |
  |---|---|---|
  | sub-v5 | 8 | 6 |
  | ...with a ready attacker on the bench | 2 | 3 |

- Latias ex is a Basic, so with Latias ex in play its retreat is free. Small, but a clean
  rule: on the locked turn, retreat into a ready bench attacker.

### 4.6 Outpaced and close races (34 losses): mostly the deck

- **Alakazam** (hand-size damage), **Hydrapple/Teal Mask Ogerpon** and **Mega Abomasnow ex**
  knock out a 2-prize ex almost every turn.
- Their attackers are 1-prize (Alakazam, Kadabra) or have 210–350 HP. So we need 6
  knockouts against their 3, or two hits per knockout.
- This was already Finding 3 of the [sub-v3/sub-v4 analysis](2026-12-14_sub-v3-sub-v4-leaderboard.md).
  It is about the deck and the prize trade, not one bad move.
- **Judge** (1 copy) can't be read either way. In Alakazam games it was held on 7 turns in
  losses, played twice and discarded twice. Too few cases.

## 5. Checked and not causes

- **Benching 2-prize support ex against Dragapult ex** (the held Fix 5): it doesn't hold up
  in sub-v5's games.

  | Games with 2+ of Latias ex / Genesect ex / Clefairy ex / Fezandipiti ex on the bench | |
  |---|---|
  | sub-v5 wins vs Dragapult ex | 9 of 10 |
  | sub-v5 losses vs Dragapult ex | 3 of 10 |
  | sub-v4 losses vs Dragapult ex | 12 of 16 |

  Dragapult ex went 10–10 without the fix. **Drop Fix 5.**
- **Promotion choice:** never an unready Pokémon while a ready one was on the bench (0 cases
  in losses).
- **Declining an attack:** 0 of 137 turns without an attack had one offered.
- **Thin openings:** only 1 Pokémon after our first turn in 4 losses and 1 win.
- **Time and errors:** 0 errors or timeouts in 63 episodes.

## 6. Learnings

1. **A fix that fires is not a fix that wins.** `paid_retreat` did exactly what its test
   says: three retreats into Deoxys, which hit Crustle to 30. The matchup stayed at 20%,
   because the next step (finishing a 30-HP Crustle) had no rule. Check a fix through to the
   end of the game, not only the decision it targets.
2. **Card-id lists don't cover the ladder.** The agent knows one wall (Crustle) by id. The
   ladder brought two more (Sylveon, Cornerstone Mask Ogerpon ex), and the agent attacked
   for 0 on up to 19 turns in a row. The engine shows what each attack did: an attack that
   did nothing to the same Pokémon last turn should make the agent treat it as walled
   (retreat, Boss's Orders, power a non-ex), whatever the card id.
3. **The biggest loss cause is not a wrong decision, it's having nothing to do.** In 39% of
   losses we had 2+ turns where no attack was legal. Energy runs out (12 in the deck, 2–3
   lost per knockout), and the next attacker is empty when the Active falls. Rules that
   pick a better move can't fix a turn with no good move. This is the case for keeping the
   next attacker charged a turn ahead, and for an energy count the owner may want to
   revisit.
4. **Leaderboard findings must be re-checked on new games before they become rules.**
   sub-v4's "bench of 2-prize ex loses to Dragapult ex" (4 losses) reversed in sub-v5's
   20 Dragapult games. Holding Fix 5 for data was right.
5. **Fixes have side effects to count.** `xboot_type` stopped the wrong-type energy, and it
   also made "Metagross ex with only Psychic" 7 times more common. It isn't a loss cause by
   itself, but it is the kind of side effect that cost 11 points in the first cut of the
   same fix.
6. **Sample size:** 63 matches give ±12 points on the match rate. The +4 points v5 showed
   against sub-v4 locally is invisible on the leaderboard. Judge sub-v5 vs sub-v4 locally,
   and use the leaderboard games for causes, not for A/B verdicts.

## 7. Proposed next steps, most costly first

These are proposals, not built. Each needs a strategy doc before code (owner's rule), a
saved-position test from the game named, its own `AGENT_OFF` switch, and stage 2.

| # | Proposal | Test position | Expected effect |
|---|---|---|---|
| 1 | **Seen-zero walls.** Remember the opponent Pokémon our attack did 0 to (by serial, per game). Treat it like Crustle in `damage()`, so `paid_retreat` and `wall_target` (Boss's Orders) fire | `ep130616440_g1` T22: our attacks have done 0 to this Sylveon on T16–T20. Metagross ex should not attack it again for 0 | Sylveon and Cornerstone Mask Ogerpon ex losses (7 games here); the v2 A/B can't measure it |
| 2 | **Finish a damaged wall.** Against a wall, value Beldum/Metang as attackers: don't evolve the last Metang, and power a non-ex that can knock out the damaged wall. Extend `crustle_keep` to every Metang while Crustle is in play | `ep130623613_g0` T10 (don't evolve Metang; Crustle at 30). `ep130618614_g0` T9 (power Beldum for 30 into a 30-HP Crustle) | Crustle games (10 here, 0–8 and 0–6 before) |
| 3 | **Next attacker one turn ahead.** When the Active is likely to be knocked out next turn (their best hit ≥ its HP), give X-Boot's second energy (or the manual attachment) to the benched attacker that would come in next. Don't put energy on a Pokémon that will be knocked out without attacking | `ep130613340_g1` T4: X-Boot put M+P on a 10-HP Latias ex, which was knocked out without attacking; the benched Metagross ex came in empty | Stalled group (31 losses). Must be A/B'd vs sub-v4 and v2: it touches every game |
| 4 | **Boss's Orders when walled.** When our Active can't damage theirs and their bench has a target, Boss's Orders scores above holding it | `ep130616440_g1` T18: Clefairy ex has done 0 to Sylveon; Boss's Orders is in hand, Mega Lucario ex is on their bench, and a fully powered Metagross ex is on ours | Wall games |
| 5 | **Latias ex locked turn.** After Eon Blade, retreat Latias ex (free) into a ready bench attacker | From the 2 loss cases in §4.5 | Small; deterministic |

**For the owner (deck decisions, not code):**
- Energy count: 12 energies run dry in 39% of losses.
- A second non-ex attacker for Crustle.
- A damage Tool for the 210-HP Teal Mask Ogerpon ex.

Each change needs a strategy doc (v6) first.

## Limits

- 80 losses and 77 wins. Matchup records cover 10–30 games each, so the per-deck
  differences from sub-v4 are within noise.
- Counts of attacks that did 0, and of attacks that left 1–30 HP, compare board states
  across steps. A heal or a switch in between can hide a hit, so these counts can be off
  by a few. Every game named above was read by hand.
- What makes Sylveon and Cornerstone Mask Ogerpon ex immune was not checked against the
  card text in this session (the card data lives on Railway). The behaviour in the games
  is clear.
