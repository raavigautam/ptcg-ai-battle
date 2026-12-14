# Gemini strategy review: 2026-12-14 074406 UTC

- Run: `20261214-074356_6a725d54-27fc-46`
- Model: `gemini-flash-latest`
- Input: sub-v1 ladder losses, run 20261214-064354_afc400ca-0bbc-4e (backfill)
- Tokens in/out: None/None
- Card-text quotes removed: 1
- Advice only: each proposal is checked against the games and card text, then needs a
  saved-position test and an A/B before it ships.

---

# Strategy review 20261214-064416

Model `gemini-flash-latest` · 12 lost games from 20261214-064354_kaggle-ladder-59849224 · tokens in/out 154117/2513

Advice only: every proposal needs a saved-position test and an A/B before it ships.

## Loss causes

| Cause | Games and turns | How many games it decided | Confidence |
|---|---|---|---|
| Attacking Crustle (Mysterious Rock Inn) with `ex` attackers dealing 0 damage instead of gusting bench or attacking with non-ex (Steven's Metang) | ep130539468_g0 T8, T9, T11, T13, T14, T17, T18, T21, T23, T25; ep130539468_g1 T6, T8, T10, T12, T14, T16, T18, T20, T22, T24 | 2 | High |
| Promoting damaged Mega Kangaskhan ex (3-prize liability) or leaving it stranded Active without retreating to attack | ep130537424_g0 T8-T10; ep130538037_g0 T4-T6; ep130538352_g0 T9-T13; ep130538965_g0 T20-T24; ep130538965_g1 T1-T5 | 5 | High |
| Missing attacks / passing turns due to bad manual energy attachment priorities (attaching to benched Basic/Latias instead of the Active or charging attacker) | ep130537113_g0 T1; ep130537113_g1 T2, T4; ep130538352_g1 T1, T3; ep130538965_g0 T1, T11 | 3 | High |
| Discarding critical combo pieces (Petrel, Rare Candy, Metagross ex, Recycler) to Ultra Ball when junk is available, or failing to play Supporter to draw out of bricked hands | ep130537113_g0 T1; ep130537424_g0 T1; ep130538965_g0 T3, T5, T7, T9, T11 | 2 | Med |

---

## Proposed rule changes

### 1. Account for Crustle's immunity (`Mysterious Rock Inn`) and gust around it
- **Rule:** Card 345 (Crustle) has the ability *Mysterious Rock Inn*: "[card text omitted: Sylveon]" In `damage()`, if `target["id"] == CRUSTLE` (345) and the attacker is a Pokémon `ex` (`POKEMON[attacker_id]` or rule box), the returned damage must be 0. Furthermore, update `boss_target()` and `score_supporter(BOSS)` so that if the opponent's active is Crustle and we cannot damage it, Boss's Orders has top priority (score 95+) to pull any non-immune benched Pokémon into the Active spot.
- **Function:** `damage()`, `boss_target()`, `score_supporter()` in `agent/main.py`.
- **Test position:** `ep130539468_g0 T19`: P0 has Boss's Orders in hand and ready Steven's Metagross ex Active facing Crustle with damaged Teal Mask Ogerpon ex and Yanma on the opponent's bench. Correct move: Play Boss's Orders targeting Teal Mask Ogerpon ex or Yanma, then attack for prizes.
- **Risk:** If the opponent has no benched Pokémon or only other immune Pokémon, Boss cannot be played; the agent must ensure Metang (non-ex) is prioritized to attack if available.

### 2. Guard Mega Kangaskhan ex strictly and pivot it out when unable to attack
- **Rule:** 
  1. In `score_retreat()`, if Active is Mega Kangaskhan ex (756) and it cannot attack this turn (`missing_cost(a) > 0`), and a ready attacker exists on the bench with free retreat available (`board.has(LATIAS)`), retreat immediately (score 95).
  2. In `promote_value()`, never promote Mega Kangaskhan ex if it has remaining HP $\le 200$ or if it has 0 energy and the game is past turn 2, unless no other Pokémon can be promoted. Deduct 150 points from Kangaskhan's promotion score when uncharged.
- **Function:** `score_retreat()`, `promote_value()` in `agent/main.py`.
- **Test position:** `ep130537424_g0 T8` -> `T9`: Mega Kangaskhan ex is promoted upon Metagross ex KO despite having 0 energy, while Mega Skarmory ex has energy on bench. Then on T9 and T10 it sits Active with 0 energy doing nothing and gets KO'd on T10 giving up 3 prizes. Correct move: Promote Mega Skarmory ex or Metagross ex, or retreat Kangaskhan on T9 to Steven's Metagross ex.
- **Risk:** If Kangaskhan was intended as an early-game meat shield on turn 1, penalizing promotion could force promoting a frail 70 HP Beldum. The rule should only apply after turn 2 or when a charged attacker is available.

### 3. Fix manual energy attachment scoring (`score_attach`)
- **Rule:** If the Active Pokémon is 1 energy away from attacking this turn, `score_attach` to Active must score higher (score 85) than any bench attachment. Furthermore, never attach to a benched Pokémon if attaching to Active enables an immediate attack on the current turn, and never attach to Latias ex if another attacker (Beldum line, Skarmory, Genesect) needs energy.
- **Function:** `score_attach()` in `agent/main.py`.
- **Test position:** `ep130538965_g0 T11`: P1 has Latias ex Active with 0 energy and Steven's Beldum on bench. Hand has Basic Metal Energy. Agent attaches Basic Metal to bench Beldum instead of Active Latias ex (which could attack with Psychic/Colorless) or a ready attacker, resulting in zero attack and passing turn.
- **Risk:** In rare cases where Active is doomed to be knocked out next turn without doing significant damage, saving energy on bench is preferable; however, taking a prize or dealing damage is almost always superior to doing nothing.

### 4. Fix Supporter play starvation under item lock or dead hands
- **Rule:** In `score_supporter()`, when holding `Lillie's Determination` or `Petrel`, do not pass the turn with unplayed Supporters if hand size is low or no energy/attack was executed. In `ep130538965_g0`, turns 5, 7, 9, 11, 13, 15, 17, P1 repeatedly ended turns holding `Lillie's Determination` and `Judge` because `score_supporter(LILLIE)` scored 0 ("would shuffle away Rare Candy / Metagross ex") while Budew's *Itchy Pollen* prevented playing Items! Add a check: if Item-locked (e.g., Budew's attack was used last turn) or if stalled for $\ge 1$ turn without attacking, ignore the combo-holding restriction and play Lillie or Judge to refresh the hand.
- **Function:** `score_supporter()` in `agent/main.py`.
- **Test position:** `ep130538965_g0 T7` and `T9`: P1 is item-locked by Budew's *Itchy Pollen* (ID 235), holds `Lillie's Determination`, but passes without playing a Supporter because it is hoarding Rare Candy. Correct move: Play `Lillie's Determination`.
- **Risk:** Shuffles away Rare Candy and Stage 2 pieces; however, sitting under item lock with unusable items guarantees a slow loss.

---

## Deck observations

- **Clefairy ex (ID 272):** Intended to give opposing Dragons Psychic weakness, but in all Dragapult ex games (`ep130538352_g0`, `ep130538965_g0`, `ep130538965_g1`), Clefairy was either discarded as Ultra Ball fodder (e.g. `ep130538965_g0 T11`, `ep130538965_g1 T16`) or never benched because bench space was 0. It never once doubled damage in the lost games.
- **Non-ex attacker deficiency:** Against Crustle (`ep130539468_g0`, `ep130539468_g1`), our entire deck relies on Pokémon `ex` (Metagross ex, Skarmory ex, Kangaskhan ex, Genesect ex, Latias ex). The only non-ex is Steven's Metang (70 damage), but the bot quickly evolved all Metangs into Metagross ex, rendering itself completely unable to damage Crustle for 20+ turns.

---

## Opponent strategies

- **Dhelmise / Banette Discard Rush (`destbreso`):** Dumps *Hide 'n' Sneak* cards to hit 170+ for 1 energy with Dhelmise. *Counter:* Set up Full Metal Lab (-30 damage) immediately so Metagross ex survives 2 hits (140 vs 170), and use Boss's Orders on benched Shuppet/Banette before Dhelmise is powered up.
- **Dragapult ex Spread (`aaazhangnnnn`, `Juhil Modi`):** Uses Budew early for item lock, powers Dragapult ex with Crispin, and spreads 60 damage across bench. *Counter:* Do not hoard Rare Candy under Budew lock—play Supporters to draw Energy; evolve Beldum to Metang manually; avoid benching 50-70 HP Beldums when Dragapult is ready to Phantom Dive.
- **Crustle Stall / Wall (`Bros 360x`):** Uses Dwebble *Ascension* into Crustle to completely block damage from Pokémon `ex`. *Counter:* Recognize *Mysterious Rock Inn*, keep Steven's Metang unevolved to attack, and save Boss's Orders to gust and KO benched Ogerpon ex / Heracross ex.
- **Mega Lucario ex Fighting Beatdown (`Igor Zharov`):** Uses Fighting Gong and Solrock/Lunatone to power Mega Lucario ex quickly, hitting Kangaskhan for weakness ($130 \times 2 = 260+$). *Counter:* Never promote or bench Mega Kangaskhan ex against Fighting decks; rely exclusively on Metal Pokémon (Mega Skarmory ex and Steven's Metagross ex) backed by Full Metal Lab.
