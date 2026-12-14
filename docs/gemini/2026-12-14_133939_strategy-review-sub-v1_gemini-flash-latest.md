# Gemini strategy review sub v1: 2026-12-14 133939 UTC

- Run: `20261214-132631_dd9bf2e0-4572-4b`
- Model: `gemini-flash-latest`
- Input: 30 lost games from 20261214-124058_kaggle-ladder-59849224
- Tokens in/out: 326537/3524
- Card-text quotes removed: 1
- Advice only: each proposal is checked against the games and card text, then needs a
  saved-position test and an A/B before it ships.

---

## Loss causes

| Cause | Games and turns | How many games it decided | Confidence |
|---|---|---|---|
| **Crustle wall lock & evolving away Metang**: Attacking Crustle for 0 damage with Pokémon ex instead of pivoting/passing, and evolving our single Metang into Metagross ex (destroying our only non-ex attacker). | ep130539468_g0 T5–T25, ep130539468_g1 T6–T22, ep130542976_g0 T3–T33, ep130542976_g1 T3–T23 | 4 games | High |
| **Mega Kangaskhan ex active liability & refusal to pivot**: Starting Kangaskhan active (weak to Fighting, 3 prizes) at setup, promoting unready Kangaskhan, and refusing to retreat it at 300 HP because `score_retreat` required `hp <= 200`. | ep130538659_g1 T0–T3, ep130537424_g0 T8–T10, ep130538037_g0 T4–T6, ep130539580_g2 T7, ep130542669_g0 T11 | 5 games | High |
| **Budew Item lock Supporter freeze & Petrel dead search**: Petrel searching for Items (Rare Candy, Trolley) under Itchy Pollen lock, and Lillie's Determination being blocked for 10+ turns because `holding and combo_live()` suppressed it. | ep130538965_g0 T3–T17, ep130538352_g1 T3–T7 | 2 games | High |
| **`combo_live` Rare Candy bug on Metang**: `combo_live` returning True when Metang was in play without Beldum, causing Petrel to search Rare Candy which cannot legally be played on Stage 1 Metang. | ep130541434_g1 T5 | 1 game | High |
| **Off-color energy attachment bricking Genesect ex**: Attaching {P} Energy from hand to Genesect ex (cost {M}{M}{C}), locking it from completing its attack cost via X-Boot. | ep130540502_g0 T1–T4, ep130538037_g0 T7 | 1 game | Med |

---

## Proposed rule changes

### 1. Crustle counter-play: ban 0-damage attacks, keep Metang, and prioritize Metang as attacker
- **Rule**:
  1. In `score_attack`: If `damage(a["id"], board.opp_active, board) == 0`, score 0 (never attack for 0 damage; pass or retreat instead).
  2. In `score_main` (under `cid == METAGROSS`): If `crustle_wall(board)` and the target is `METANG`, return `(0, "keep Metang: Crustle blocks Pokémon ex")` unless `board.count(METANG) >= 2`. Remove the condition `and board.has(METAGROSS)`.
  3. In `score_retreat`: If `damage(a["id"], board.opp_active, board) == 0` and a benched Pokémon can deal damage (e.g., Metang) or act as a pivot/shield, return `(85, "pivot away from wall")`.
  4. In `primary_attacker` and `need_value`: If `crustle_wall(board)` is True, assign `METANG` an attacker rank of 105 (above Metagross) so manual attachments and recoveries prioritize Metang.
- **Function**: `score_attack`, `score_main`, `score_retreat`, `primary_attacker`, `need_value`.
- **Test position**: `ep130542976_g0 T6`: Active is Latias ex [90 HP], opponent active is Crustle [170 HP]. Bench has Steven's Metang [100 HP, 0 energy]. Hand has Rare Candy and Metagross ex. Correct move: do not evolve Metang to Metagross ex; attach Energy to Metang and prepare to retreat into Metang.
- **Risk**: Delaying Metagross ex when facing Crustle reduces energy acceleration via X-Boot. However, Metagross ex deals 0 damage to Crustle (Mysterious Rock Inn), while Metang deals 70 damage per hit and is our sole route to taking prizes without Boss's Orders.

### 2. Remove Mega Kangaskhan ex as Active preference and force free pivot when unready
- **Rule**:
  1. In `active_value`: Demote `KANGASKHAN` from 100 to 20 (below Beldum, Latias, Genesect, Skarmory). A 3-prize Basic with {F} weakness must never be our default starter.
  2. In `promote_value`: If `card["id"] == KANGASKHAN` and `not ready(card)`, score it -50 so it is never promoted after a knockout if any other Pokémon is available.
  3. In `score_retreat`: In the Kangaskhan pivot check, remove `or a["hp"] <= 200`. If `a["id"] == KANGASKHAN and cost == 0 and not ready(a)`, retreat immediately (score 66). An unpowered 300 HP Kangaskhan must never end the turn Active when Latias ex provides free retreat.
- **Function**: `active_value`, `promote_value`, `score_retreat`.
- **Test position**: `ep130537424_g0 T9`: Active is Mega Kangaskhan ex (300/300 HP, 0 energy). Bench has Latias ex (Skyliner active), Metagross ex, and Mega Skarmory ex. Correct move: RETREAT Kangaskhan ex into a benched Pokémon rather than ending turn.
- **Risk**: Kangaskhan will not absorb turn 1 chip damage with its 300 HP. However, absorbing damage is irrelevant when opponents (Mega Lucario ex, Mega Abomasnow ex) hit for 260–400 damage and take 3 prizes in one shot.

### 3. Fix Item lock detection, Supporter hoarding, and Petrel search priority
- **Rule**:
  1. In `need_value`: Move `if card_id in ITEMS and item_locked(board): return 5` to the very beginning of the function (before `RARE_CANDY` and `TROLLEY`). When Item-locked, Items must never have a need value of 90+.
  2. In `score_supporter(PETREL)`: If `item_locked(board)`, only search for Supporters (`LILLIE`, `BOSS`) or Stadiums (`FULL_METAL_LAB`), never Items.
  3. In `score_supporter(LILLIE)`: If `item_locked(board)`, return `(85, "Lillie: Item-locked")` regardless of whether Rare Candy and Metagross ex are in hand. Shuffling away dead Items under lock is necessary to dig for Energy and Stage 1 Metang.
- **Function**: `need_value`, `score_supporter`.
- **Test position**: `ep130538965_g0 T9`: Budew is opponent's Active (Item lock). Hand holds Lillie's Determination, Judge, and dead Items. Correct move: play Lillie's Determination to draw fresh cards instead of passing turn with END.
- **Risk**: Shuffling away Rare Candy and Metagross ex means they must be searched again later once Item lock ends. However, holding them while passing 10+ turns under Budew loses the game outright.

### 4. Correct `combo_live` to require Beldum (not Metang) for Rare Candy
- **Rule**:
  In `Board.combo_live()`: Change `return self.has(BELDUM) or self.has(METANG) or BELDUM in self.hand` to:
  `return self.has(BELDUM) or (BELDUM in self.hand and self.bench_room > 0)`.
  Rare Candy explicitly states: "[card text omitted: Rare Candy].. skipping the Stage 1." It cannot evolve Metang. If only Metang is in play, `combo_live` must be False, and `need_value(RARE_CANDY)` must drop to 15.
- **Function**: `Board.combo_live`, `need_value`.
- **Test position**: `ep130541434_g1 T5`: Both Beldums have evolved into Metang. Hand has Petrel. Correct move: Petrel must search a Supporter or Stadium, NOT Rare Candy.
- **Risk**: None. Rare Candy is mechanically illegal to target Metang under the engine rules.

---

## Deck observations
- **Mega Kangaskhan ex (MEG 182)**: Yields 3 prizes upon knockout and is weak to Fighting. In ep130538659_g1 T0–T3, starting it gave the opponent an effortless 3 prizes on turn 3. In ep130539580_g2 T7 and ep130542669_g0 T11, sitting unpowered on our bench allowed opponent Boss's Orders to steal 3 prizes.
- **Lillie's Clefairy ex (JTG 56)**: Intended as a Dragon counter (Fairy Zone gives Dragons {P} weakness), but in ep130538352_g0 T11 and ep130538965_g0 T19, Clefairy was discarded to Ultra Ball or kept in hand because Dragapult ex was already one-shotting our Pokémon, while Clefairy itself only does 20 + 20 per benched Pokémon.

---

## Opponent strategies
- **Crustle Wall (Dwebble, Crustle, Grass/Special Energy)**: Uses Mysterious Rock Inn to block all damage from Pokémon ex and hits for 110 with Superb Scissors; counter by preserving Steven's Metang (non-ex), attaching {M}{C} to Metang, and never attacking Crustle with Pokémon ex.
- **Mega Lucario ex / Fighting (Riolu, Solrock, Lunatone, Premium Power Pro)**: Rapidly powers 340 HP Mega Lucario ex with Aura Jab (130+ damage, attaches 3 {F} from discard); counter by never starting or promoting Colorless Pokémon (Mega Kangaskhan ex), and setting up Full Metal Lab immediately.
- **Teal Mask Ogerpon ex / Hydrapple ex (Meganium, Grass acceleration)**: Scales attack damage by 30 per Grass Energy in play via Ripening Charge; counter by not benching 3-prize Mega Pokémon and targeting benched Meganium/Ogerpon with Boss's Orders before energy stacks.
- **Alakazam / Dudunsparce (Abra, Kadabra, Battle Cage, Handheld Fan)**: Rapid bench setup and hand-drawing with Psychic Draw into Alakazam 140+ damage hits and Boss's Orders; counter by keeping bench lean (avoiding 3-prize bench targets) and gusting Kadabra before it evolves.
- **Dragapult ex / Budew (Drakloak, Crushing Hammer, Risky Ruins)**: Uses Budew (Itchy Pollen) to lock Items on early turns while building Dragapult ex for Phantom Dive (200 + 60 bench spread); counter by aggressively playing Supporters under Item lock, benching Metang manually, and never searching Items with Petrel under lock.
- **Mega Excadrill ex / Metal Mirror (Beldum, Metang, Drilbur)**: Accelerates Metal Energy via Metang's Metal Maker into Mega Excadrill ex (340 HP, Undermine / 180 damage); counter by winning the prize trade with Metagross ex (340 HP) and using Boss's Orders to KO opposing Metang batteries.

---

## Documented findings checked

| Finding | Games and turns checked | Status | Why |
|---|---|---|---|
| "Matchups, not mistakes, decide most games." | ep130539468_g0 T5–T25, ep130542976_g0 T3–T33, ep130538965_g0 T3–T17, ep130538659_g1 T0–T3 | Doesn't hold | Replays show clear, severe engine-level mistakes decided these games: attacking Crustle for 0 damage for 20+ turns while evolving away Metang; freezing under Budew lock for 14 turns without playing Supporters; and starting 3-prize Kangaskhan against Fighting decks. |
| "v3's rules hurt against Lucario/Fighting" | ep130538659_g1 T0, ep130540195_g0 T0, ep130540195_g1 T0 | Can't tell from these games | The replay logs here are from submission sub-v1 (run `59849224`, which is v2 rules). While v2 was crushed by Lucario due to starting Kangaskhan/Skarmory active, v3 replays were not in this dataset. |
| "Benching Basics is tagged in about half of all losses in both versions." | ep130537424_g0 T11, ep130538037_g0 T5, ep130540195_g1 T7, ep130540818_g0 T3 | Holds | In `bench_value`, `keep_open = room <= 1` drops the value of backup Basics to 0. In ep130540195_g1 T7, holding Basics left the bench with only 1 Beldum; opponent Boss's Orders KO'd it, resulting in a bench-out loss (`reason: 3`) on T9. |
| "Attacked without attaching energy" | ep130541434_g1 T7, ep130537424_g0 T5, ep130538037_g0 T7 | Holds | In `score_attach`, when all ready attackers have energy, attaching to an unready bench Pokémon scores 20–29, while attack scores 50. In ep130541434_g1 T7, P1 held Basic {M} Energy but attacked without attaching. |
| "Ended the turn / attacked without evolving" | ep130541434_g1 T5, ep130539580_g0 T10 | Partly | In ep130541434_g1 T5, the agent held Metagross ex and Rare Candy, but could not evolve because both Beldums were already Metang (Rare Candy only works on Basics). The tag fires on illegal evolution states caused by earlier search bugs. |
