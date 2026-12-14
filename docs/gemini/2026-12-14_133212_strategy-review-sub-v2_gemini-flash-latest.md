# Gemini strategy review sub v2: 2026-12-14 133212 UTC

- Run: `20261214-132631_dd9bf2e0-4572-4b`
- Model: `gemini-flash-latest`
- Input: 30 lost games from 20261214-124400_kaggle-ladder-59860137
- Tokens in/out: 292149/4580
- Card-text quotes removed: 0
- Advice only: each proposal is checked against the games and card text, then needs a
  saved-position test and an A/B before it ships.

---

## Loss causes

| Cause | Games and turns | How many games it decided | Confidence |
|---|---|---|---|
| **Meowth ex (1071) completely missing from `agent/main.py`**: Omitted from `POKEMON`, `active_value`, and `bench_value`. Defaults to `active_value` 30 (above Beldum 10), starting Active and wasting its bench-only Last-Ditch Catch ability; `retreat_cost` defaults to 9 so it cannot retreat; and attacking with empty bench self-bounces for an instant loss. | `ep130554924_g1_aseat0` T0, T4<br>`ep130557434_g1_aseat1` T0, T4<br>`ep130559280_g0_aseat0` T0, T4<br>`ep130559323_g1_aseat1` T0, T7<br>`ep130560515_g2_aseat1` T0, T3<br>`ep130560830_g0_aseat0` T0, T5 | 6 games | High |
| **Feeding 3 prizes via unpowered Mega Skarmory ex (1064)**: `active_value(SKARMORY)` is 70 (higher than Beldum 10, Latias 40, Clefairy 50, Fezandipiti 60), starting Active with 0 energy. Furthermore, `promote_value(SKARMORY)` is 45 even when unready (0 energy), promoting Skarmory over a 2-energy Metagross ex to be knocked out for 3 prizes. | `ep130554964_g0_aseat0` T6<br>`ep130554964_g1_aseat0` T0, T3<br>`ep130555590_g2_aseat1` T0, T5<br>`ep130556202_g1_aseat1` T0, T6<br>`ep130556815_g1_aseat1` T0, T6<br>`ep130557434_g0_aseat1` T0, T5<br>`ep130561468_g0_aseat0` T0, T4 | 7 games | High |
| **Safeguard immunity blindness (Sylveon 330) and missing Weakness knowledge**: `damage()` only checks Crustle, ignoring Sylveon's Safeguard (immune to Pokémon ex). Agent attacks Sylveon for 0 damage for 40+ turns until deckout. Also missing {M} weakness on Sylveon (where Steven's Metang one-shots it for 140) and {P} weakness on Mega Lucario ex (where Latias ex one-shots it for 400). | `ep130555279_g0_aseat1` T14–T50<br>`ep130555279_g1_aseat1` T5–T50<br>`ep130555590_g1_aseat1` T3, T5<br>`ep130557434_g0_aseat1` T6, T8 | 2 games directly (deckouts); heavily contributed to 2 Lucario losses | High |
| **Judge discarded and deprioritized against massive draw hands (Alakazam)**: `keep_value(JUDGE)` is 10 (lowest in deck), causing Ultra Ball to discard our only Judge on T1–T2. When held, Judge scores 72, which loses to Lillie (78), letting Alakazam opponents hold 15–20 cards and one-shot 340-HP Metagross ex. | `ep130556202_g0_aseat1` T5, T7<br>`ep130556202_g1_aseat1` T3, T6<br>`ep130556815_g0_aseat1` T3, T7<br>`ep130556815_g1_aseat1` T4, T6<br>`ep130560205_g0_aseat1` T4, T6<br>`ep130561140_g0_aseat0` T5, T7<br>`ep130561140_g2_aseat0` T1, T4 | 7 games | High |
| **Missing Raging Bolt ex (63) in `DRAGONS`**: Only Dragapult ex (121) is in `DRAGONS`. Against Raging Bolt ex decks, `dragon_seen` is False, Clefairy ex is never benched (`bench_value` = 0), and Fairy Zone's Psychic weakness is never applied. | `ep130558359_g0_aseat1` T2, T4<br>`ep130558359_g1_aseat1` T0, T2 | 2 games | High |
| **Evolving away Metang against ex-immune walls (Crustle 345)**: Evolving Metang into Metagross ex when facing Crustle leaves no non-ex attacker to bypass Mysterious Rock Inn, resulting in zero damage dealt and eventual loss. | `ep130559323_g0_aseat1` T4, T8<br>`ep130559323_g1_aseat1` T7, T11 | 2 games | Med |

---

## Proposed rule changes

### 1. Implement Meowth ex (1071), prevent starting it Active, and prevent suicide attacks
- **Rule**:
  1. Add `MEOWTH = 1071` to card constants and `POKEMON[MEOWTH] = (170, C, 0, 1, (C, C, C), 60, 2)`.
  2. Set `active_value(MEOWTH) = 0` (so Beldum at 10 or any other Basic is chosen at setup).
  3. In `bench_value`: `if card_id == MEOWTH: return 89 if have == 0 and room >= 1 else 0` (bench it to trigger Last-Ditch Catch for a free Supporter).
  4. In `score_attack`: `if a["id"] == MEOWTH and len(board.bench) == 0: return 0, "do not suicide attack with empty bench"` (preventing reason 3 loss).
- **Function**: `agent/main.py` (`POKEMON`, `active_value`, `bench_value`, `score_attack`).
- **Test position**: `ep130560830_g0_aseat0` T0 (setup Active: options `[Meowth ex, Beldum]`; must pick Beldum) and T5 (Meowth ex active with empty bench; must END, not attack).
- **Risk**: None. Meowth ex is currently missing from `POKEMON`, causing retreat bugs and setup misplays.

### 2. Protect 3-prize Mega Skarmory ex (1064): low setup priority, never promote when unready
- **Rule**:
  1. In `active_value`: Change `SKARMORY: 70` to `SKARMORY: 5`. It is a 3-prize Mega ex requiring 3 energy to attack; Beldum (10), Genesect (80), and Latias (40) must start ahead of it.
  2. In `promote_value`: Change `SKARMORY: 45` to `skarmory = (200 + damage(cid, board.opp_active, board)) if ready(card) else 5`. If Skarmory is not ready, it gets 5, ensuring a 2-energy Metagross ex (or any 1/2-prize Pokémon) is promoted over it.
- **Function**: `agent/main.py` (`active_value`, `promote_value`).
- **Test position**: `ep130554964_g0_aseat0` T6 (`P0 TO_ACTIVE: [Metagross ex (2 energy), Mega Skarmory ex (0 energy)]`; must promote Metagross ex, not Mega Skarmory ex).
- **Risk**: If all benched Pokémon have 0 energy and the Active is knocked out, Skarmory's 260 HP won't be prioritized as a meat shield; however, sacrificing a 3-prize Pokémon as a meat shield is almost always game-losing anyway.

### 3. Handle Safeguard walls (Sylveon 330) and update Weakness / Opponent Prize tables
- **Rule**:
  1. Define `SYLVEON = 330` and `EX_IMMUNE = {CRUSTLE, SYLVEON}`.
  2. In `damage()`: `if target["id"] in EX_IMMUNE and attacker_id not in NON_EX: return 0`.
  3. In `WEAKNESS`: Add `{SYLVEON: M, 678: P, 677: P, 104: M, 860: M}` (Mega Lucario ex and Riolu are weak to Psychic; Sylveon, Froslass, Snorunt are weak to Metal).
  4. In `OPP_PRIZES`: Add `{678: 3, 781: 3}` (Mega Lucario ex and Mega Heracross ex give 3 prizes).
  5. In `score_retreat`: If Active is an ex and opponent Active is in `EX_IMMUNE`, retreat into Metang if ready or available.
  6. In `score_main` (evolution): If opponent has any card in `EX_IMMUNE` in play/discard, never evolve our last Metang into Metagross ex (`board.count(METANG) <= 1`).
- **Function**: `agent/main.py` (constants, `WEAKNESS`, `OPP_PRIZES`, `damage`, `score_retreat`, `score_main`).
- **Test position**: `ep130555279_g0_aseat1` T14 (Metang in play, Sylveon active: do NOT attack with Metagross ex for 0 damage; promote/attack with Metang for 140 lethal damage).
- **Risk**: Low. Preventing our Pokémon ex from attacking into immunity shields avoids 40-turn stalls and deckouts.

### 4. Preserve Judge and prioritize hand disruption against large opponent hands (Alakazam)
- **Rule**:
  1. In `keep_value`: `if card_id == JUDGE: return 90 if board.opp.get("handCount", 0) >= 6 or board.opp_prizes <= 2 else 50`. (Currently 10, meaning Ultra Ball treats Judge as discard fodder).
  2. In `score_supporter`: For `JUDGE`, if `opp_hand >= 6`: return 82 (higher than Lillie's 78 and Petrel's 60/79).
- **Function**: `agent/main.py` (`keep_value`, `score_supporter`).
- **Test position**: `ep130561140_g2_aseat0` T1 (Ultra Ball discard choice with Judge in hand: do not discard Judge) and `ep130556202_g1_aseat1` T3 (play Judge over Lillie when opponent hand count is 11).
- **Risk**: Shuffles our hand to 4 cards; however, the rule already checks that we don't shuffle away a live Rare Candy + Metagross combo.

### 5. Expand `DRAGONS` to Raging Bolt ex (63) and dynamically boost Latias ex against Psychic-weak targets
- **Rule**:
  1. Update `DRAGONS = {63, 121}` (Raging Bolt ex and Dragapult ex).
  2. In `primary_attacker`: If the opponent Active is weak to `{P}` (Mega Lucario ex 678, or Dragons when Clefairy is in play), give Latias ex rank 150 (above Metagross 100), because Latias ex deals 400 damage (one-shotting Lucario, Dragapult, and Raging Bolt).
- **Function**: `agent/main.py` (`DRAGONS`, `primary_attacker`).
- **Test position**: `ep130558359_g0_aseat1` T2 (Raging Bolt ex in play: `dragon_seen(board)` returns True, Poffin/search fetches Clefairy ex).
- **Risk**: Latias ex has 210 HP, so committing energy to it must be accompanied by securing an immediate one-shot knockout on the opponent's 2-prize or 3-prize threat.

---

## Deck observations
- **Mega Kangaskhan ex (756)**: Cut in v3 deck (`metal_toolbox_v3.txt`), yet still referenced extensively in `agent/main.py` (`POKEMON`, `ATTACKER_RANK`, `bench_value`, `active_value`, `score_retreat`). These dead references should be cleaned up.
- **Meowth ex (1071)**: Present in the v3 deck list, but completely omitted from card logic in `agent/main.py`.
- **Precious Trolley**: Benches Mega Skarmory ex early against spread/bench-snipe decks (`ep130560830_g1_aseat0` T2), creating an easy 3-prize target for Dragapult's Phantom Dive.

---

## Opponent strategies

- **Alakazam / Dudunsparce** (`ep130556202`, `ep130556815`, `ep130560205`, `ep130561140`): Amasses 15–20 cards in hand using Kadabra/Alakazam Psychic Draw and Dudunsparce to one-shot 340-HP Metagross ex; answer by never discarding Judge and playing Judge immediately whenever their hand reaches 6+.
- **Mega Lucario ex / Fighting** (`ep130555590`, `ep130557434`, `ep130561468`): Accelerates Fighting energy to strike for 270 with High King Knuckle; answer by never starting Meowth ex (weak to Fighting) or 3-prize Skarmory active, and powering Latias ex to one-shot Lucario for 400 damage.
- **Sylveon Safeguard / Mega Lucario** (`ep130555279`): Stalls behind Sylveon's Safeguard (immune to Pokémon ex) while powering Lucario on the bench; answer by recognizing Sylveon as an ex-immune wall, preserving Metang, and one-shotting Sylveon with Metang's Metal Slash (140 damage with Metal weakness).
- **Dragapult ex / Dusknoir** (`ep130558973`, `ep130560515`, `ep130560830`): Uses Phantom Dive (200 damage + 60 damage bench snipe) to pick off support Pokémon and take multi-prize turns; answer by benching Clefairy ex, avoiding benching 3-prize Skarmory, and one-shotting Dragapult with Latias ex.
- **Teal Mask Ogerpon ex / Hydrapple ex** (`ep130554964`, `ep130559280`): Accelerates Grass energy with Ripening Charge and Teal Dance for massive damage scaling; answer by evolving Metagross ex on Turn 2 to two-shot their 330-HP Stage 2s before their energy scales, and never promoting unpowered Skarmory.
- **Crustle wall** (`ep130559323`): Hides behind Crustle's Mysterious Rock Inn (blocks Pokémon ex); answer by never evolving all Metang into Metagross ex and using Night Stretcher to recover Metang.
- **Marnie's Grimmsnarl ex / Munkidori** (`ep130559901`): Accelerates 5 Dark energy with Punk Up and snipes the bench; answer by keeping Full Metal Lab active to reduce damage and gusting damaged Grimmsnarls before they retreat.
- **Raging Bolt ex / Teal Mask Ogerpon ex** (`ep130558359`): Discards basic energies for uncapped burst damage with Bellowing Thunder; answer by identifying Raging Bolt ex as a Dragon, benching Clefairy ex for Fairy Zone, and one-shotting Raging Bolt with Latias ex.

---

## Documented findings checked

| Finding | Games and turns checked | Status | Why |
|---|---|---|---|
| "Matchups, not mistakes, decide most games." | `ep130555279_g0` T14<br>`ep130555279_g1` T5<br>`ep130561140_g2` T1<br>`ep130556202_g1` T3<br>`ep130558359_g0` T2 | **Doesn't hold** | Repeated "unwinnable" losses were caused by specific code bugs: attacking Sylveon for 0 damage for 40 turns due to missing Safeguard code, discarding our only Judge against Alakazam, not recognizing Raging Bolt as a Dragon, and missing Meowth ex implementation. |
| "v3's rules hurt against Lucario/Fighting (8–7 → 1–5) and going first (seat 0: 20–21 → 5–10)." | `ep130557434_g0` T0<br>`ep130557434_g1` T0<br>`ep130561468_g0` T0<br>`ep130555590_g1` T0 | **Holds** | In v3, Meowth ex (weakness {F}) was added but omitted from `active_value`, causing it to be set up Active on Turn 0 (seat 0) against Fighting decks and one-shot on Turn 2. Mega Skarmory ex (3 prizes) was also set up Active or promoted unready, surrendering 3 prizes immediately. |
| "Benching Basics is tagged in about half of all losses in both versions." | `ep130554964_g0` T0<br>`ep130558973_g0` T2<br>`ep130559901_g1` T1<br>`ep130560830_g1` T1 | **Partly** | Holding Clefairy ex when no Dragon is visible or holding Fezandipiti ex until a knockout occurs is intentional design. However, Meowth ex (1071) was never benched from hand because `score_play` requires `cid in POKEMON`, artificially inflating this mistake tag. |
