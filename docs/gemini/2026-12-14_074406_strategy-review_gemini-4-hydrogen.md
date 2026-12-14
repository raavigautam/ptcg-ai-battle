# Gemini strategy review: 2026-12-14 074406 UTC

- Run: `20261214-074356_6a725d54-27fc-46`
- Model: `gemini-4-hydrogen`
- Input: sub-v1 ladder losses, run 20261214-064906_271816bb-f852-4e (backfill)
- Tokens in/out: None/None
- Card-text quotes removed: 0
- Advice only: each proposal is checked against the games and card text, then needs a
  saved-position test and an A/B before it ships.

---

# Strategy review 20261214-064931

Model `gemini-4-hydrogen` · 12 lost games from 20261214-064906_kaggle-ladder-59849224 · tokens in/out 148982/6153

Advice only: every proposal needs a saved-position test and an A/B before it ships.

## Loss causes

| Cause | Games and turns | How many games it decided | Confidence |
|---|---|---|---|
| **Blind to Crustle's `Mysterious Rock Inn` (ex immunity) & Tera bench protection**: `damage()` assumes ex Pokémon hurt Crustle, so we attack for 0 damage for 20 turns, evolve all `Steven's Metang` away, and `boss_target()` refuses to gust KO-able bench Pokémon | `ep130539468_g0 T5–T25`; `ep130539468_g1 T6–T26` (missed `Boss's Orders` on `Yanma`/`Grookey` at `T24`) | 2 (`ep130539468_g0`, `ep130539468_g1`) | high |
| **Broken `score_retreat()` & `promote_value()`**: blocks `cost > 0` retreats out of a ready Active even for immediate lethal (`Mega Skarmory ex`); blocks free-retreating an unready/injured 3-prize `Mega Kangaskhan ex` when no bench attacker is ready; promotes 0-energy `Kangaskhan` over 2-prizers; retreats `Latias ex` into `Beldum` for 30 chip | `ep130537424_g2 T13, T15` (missed lethal twice); `ep130537424_g0 T8–T9`; `ep130538352_g0 T10, T12`; `ep130538037_g0 T4–T5`; `ep130537113_g0 T7` | 2 directly (`ep130537424_g2`, `ep130537424_g0`), also appeared in 3 likely/partial losses (`ep130538352_g0`, `ep130538037_g0`, `ep130537113_g0`) | high |
| **Item-lock (`Budew`) freezes `Lillie's Determination` and tricks `Petrel`**: `score_supporter(LILLIE)` returns 0 while holding `Rare Candy + Metagross ex` even when `Itchy Pollen` blocks Rare Candy; `Petrel` searches unplayable Items | `ep130538965_g0 T3, T5, T7, T9–T17` (5 straight turns ending with 0 Supporters/attachments); `ep130538352_g1 T3` | 1 (`ep130538965_g0`); also appeared in `ep130538352_g1` (likely lost anyway to T10–T12 Dragapult + Boss) | high |
| **`Lillie's Clefairy ex` never benched and discarded to Ultra Ball vs Dragon decks**: `bench_value(CLEFAIRY) = 0` and `keep_value = 12`, denying `{P}` ×2 weakness vs `Dragapult ex` | `ep130538352_g0 T8`; `ep130538352_g1 T11`; `ep130538965_g0 T13–T19`; `ep130538965_g1 T13` | 1–2 (key miss in `ep130538352_g0` and `ep130538965_g1`; also present in `ep130538965_g0`, `ep130538352_g1`) | med |
| **Bench uniqueness ignores `board.active`, premature `Fezandipiti ex`, & wasteful `Ultra Ball` discards**: benches a 2nd `Latias ex`; drops `Fezandipiti ex` before any KO (and fails to drop it *after* a KO); plays `Ultra Ball` on a full bench and discards `Energy Recycler`, `Petrel`, `Boss` | `ep130538352_g0 T4`; `ep130537424_g0 T3, T9`; `ep130537424_g2 T15`; `ep130538037_g0 T5`; `ep130538352_g1 T3, T9`; `ep130538965_g1 T1, T3`; `ep130537113_g0 T1` | 1 (`ep130538352_g0` T4 extra ex let Dudunsparce ex hit 240); appeared in 5 games lost primarily to other causes or variance | med |
| **X-Boot (`X_ATTACH_TARGET`) ignores `needs_type()`**: attaches `{P}` energy onto `{M}` attackers (`Genesect ex`, `Mega Skarmory ex`) that already have `{P}` and need `{M}{M}` | `ep130538037_g0 T7`; `ep130538659_g1 T4` | 0–1 (both games already behind from 3-prize `Kangaskhan` KOs, though `ep130538037_g0` needed `Metagross ex` to OHKO Abomasnow) | med |
| **Opening brick / blind Fighting weakness**: single-Basic `Beldum` start with 0 draw/search; blind turn-0 `Kangaskhan` start into Fighting-type `Mega Lucario ex` | `ep130537113_g1 T0–T7`; `ep130538659_g1 T0–T3` | 2 (`ep130537113_g1` unwinnable; `ep130538659_g1` lost 3 prizes on T3) | high |

## Proposed rule changes

### 1. Make combat math and evolution aware of `Crustle`, `Tera` bench immunity, and `Fairy Zone`
- **Functions**: `damage()`, `target_value()`, `score_main()`, `score_attach()`
- **Rule**:
  - In `damage(attacker_id, target, board, bench_count)`:
    - If `target["id"] == 345` (Crustle) and `attacker_id in (METAGROSS, KANGASKHAN, SKARMORY, CLEFAIRY, GENESECT, LATIAS, FEZANDIPITI)`, return `0`. (Because `boss_target()`, `score_attack()`, and `score_retreat()` all call `damage()`, `boss_target()` will immediately stop thinking an ex Pokémon can KO Active Crustle and will gust benched targets instead.)
    - If `board.has(CLEFAIRY)` and `POKEMON[attacker_id][1] == P` and `(target["id"] in (119, 120, 121) or target.get("type") == 9)`, double `dmg` (`dmg *= 2`).
  - In `target_value(card, board, o)`: if `card["id"] in (96, 121)` (Tera: Teal Mask Ogerpon ex, Dragapult ex) and `o.get("area") == A_BENCH`, or if `damage(a["id"], card, board) == 0`, return `-1` (never target immune Pokémon with `Sonic Ripper`).
  - In `score_main()` for `T_EVOLVE`: if `Crustle (345)` or `Dwebble (344)` is in `opp_active`, `opp_bench`, or `opp["discard"]`, `cid == METAGROSS`, `board.has(METAGROSS)`, and `board.count(METANG) <= 1`, score `0` (keep one non-ex `Steven's Metang` to damage Crustle). In `score_attach()` / `primary_attacker()`, when `opp_active["id"] == 345`, boost `SKARMORY` above `METAGROSS` (unless `SKARMORY` is already in play/charged) so we snipe opponent's bench for 220.
- **Test position**: `ep130539468_g1 T24` (`Latias ex` Active `[PPP]`, `Boss's Orders` in hand, opponent Active `Crustle 150/150 HP`, bench `Yanma 70/70 HP` and `Grookey 70/70 HP`). Correct move: `PLAY Boss's Orders` (selecting `Yanma` or `Grookey`) instead of attacking Crustle for 0.
- **Risk**: Hardcoding card IDs (`345`, `96`, `121`, `119`, `120`) won't catch other unseen immune/Tera/Dragon cards unless `type` is also present in `obs`; keeping a `METANG` unevolved slows down a 2nd X-Boot if the opponent only played 1 Dwebble and never evolved it.

### 2. Fix `score_retreat()` and `promote_value()` (lethal pivots, 3-prize guardrail, no Beldum suicide)
- **Functions**: `score_retreat()`, `promote_value()`
- **Rule**:
  - In `score_retreat(board)`:
    1. **3-prize guardrail before `target is None`**: If `a["id"] == KANGASKHAN` and `cost == 0` and `(a["hp"] <= 220 or not ready(a))`: find the best bench Pokémon `b` (preferring `METAGROSS`, `SKARMORY`, `GENESECT`, `LATIAS` with `hp >= 150`, `FEZANDIPITI`, `METANG`, never a sole `BELDUM`); if such `b` exists and `(target is None or not ready(target))`, return `66, "pivot: protect Mega Kangaskhan ex (3 prizes)"`.
    2. **Allow `cost > 0` retreat from a ready Active for a winning/missing KO**: Compute `skarmory_bench_ko = (target["id"] == SKARMORY and any(p["hp"] <= 220 and p["id"] not in (96, 121, 345) and opp_prize_value(p) >= board.my_prizes for p in board.opp_bench))`. Change the pivot condition to:
       `if (their_dmg > my_dmg and (cost == 0 or not ready(a))) or (opp_a is not None and their_dmg >= opp_a["hp"] > my_dmg and opp_prize_value(opp_a) >= board.my_prizes) or skarmory_bench_ko:` (also allow retreating if `my_dmg == 0 and their_dmg > 0`, e.g. ex stuck vs Crustle).
    3. **Stop retreating into `Beldum` for chip**: If `target["id"] == BELDUM` and `opp_a is not None and their_dmg < opp_a["hp"]` (and `a["id"] != KANGASKHAN`), return `0` unless `my_dmg == 0` and `a["hp"] <= 70`.
  - In `promote_value(card, board)`: if `not ready(card)`, reduce `KANGASKHAN` from `60` to `35` (or `5` if `board.opp_prizes <= 3`), below `METAGROSS (55)`, `SKARMORY (45)`, `GENESECT (40)`.
- **Test position**: `ep130537424_g2 T13` (`Steven's Metagross ex` Active `[MMP]`, opponent Active `Teal Mask Ogerpon ex 210/210 HP`, 2 prizes left, bench `Mega Skarmory ex [MPP]`). Correct move: `RETREAT` into `Mega Skarmory ex` (and KO Ogerpon for the win).
- **Risk**: Free-retreating an unready `Kangaskhan ex` on turns with no ready bench attacker puts a 2-prizer (`Genesect ex` / `Latias ex`) in the Active spot; against spread decks (`Dragapult ex`), a damaged `Kangaskhan` on the bench can still be finished by Phantom Dive + Boss, and losing `Latias ex` removes free retreat.

### 3. Fix bench uniqueness (`board.active`), Dragon counter (`Lillie's Clefairy ex`), and `Fezandipiti ex` timing
- **Functions**: `bench_value()`, `need_value()`, `keep_value()`, `score_play()`, `choose_other()` (`X_SETUP_BENCH, X_TO_BENCH`)
- **Rule**:
  - Pass `in_play_ids = [p["id"] for p in board.in_play]` (including `board.active`) to `bench_value()`, so `have` and `lines` count the Active Pokémon too and never bench a 2nd `LATIAS`, `KANGASKHAN`, `GENESECT`, `SKARMORY`, or `FEZANDIPITI`.
  - Add `opp_dragon(board)`: True if any opponent Pokémon in play has `id in (119, 120, 121)` or `type == 9`, or any `c in (119, 120, 121)` is in `opp["discard"]`. When `opp_dragon(board)` is True and `not board.has(CLEFAIRY)`: set `bench_value(CLEFAIRY) = 88`, `need_value(CLEFAIRY) = 85`, and `keep_value(CLEFAIRY) = 90`. Also boost `LATIAS` in `primary_attacker()` / `score_attach()` when `board.has(CLEFAIRY)` and `opp_active` is Dragon (`id in (119, 120, 121)`).
  - For `FEZANDIPITI`: check if `board.obs.get("logs")` shows one of our Pokémon knocked out since our last turn (or simpler fallback: `ko_last_turn` via tracking `my_in_play_count`/logs). When `Flip the Script` is live (`ko_last_turn` and `not board.has(FEZANDIPITI)` and `room >= 1`), set `bench_value(FEZANDIPITI) = 87` (above `score_attack = 50`!) so it drops and draws 3 immediately; otherwise set `bench_value(FEZANDIPITI) = 0` and `keep_value(FEZANDIPITI) = 55`.
- **Test position**: `ep130538352_g0 T4` (`Latias ex` Active, `Precious Trolley` played with 2 bench slots free). Correct move: bench `Mega Kangaskhan ex` (and `Genesect ex` or `Beldum` if in deck), **not** a 2nd `Latias ex`. (Also `ep130538965_g1 T13`: with `Dragapult ex` Active and `Clefairy ex` in hand with 1 bench slot, bench `Lillie's Clefairy ex`).
- **Risk**: Holding `Fezandipiti ex` in hand until a KO means `Lillie's Determination` can shuffle it back into the deck; benching `Clefairy ex` (190 HP) before a Psychic attacker is charged gives `Dragapult ex` a 2-prize bench target.

### 4. Make X-Boot (`X_PICK_FROM_DECK` / `X_ATTACH_TARGET`) check `needs_type()`
- **Functions**: `choose_other()`, `choose()`
- **Rule**:
  - Maintain a module-level list `_xboot_queue: list[int]`. Clear `_xboot_queue` whenever `ctx not in (X_PICK_FROM_DECK, X_ATTACH_TARGET)`.
  - In `X_PICK_FROM_DECK`: determine `etype = {E_METAL: M, E_PSYCHIC: P}.get(cid, C)` for each chosen card and append to `_xboot_queue`. (Also only take `E_PSYCHIC` if `sel["minCount"] == 0` and some `{P}`/`{M}` Pokémon in play satisfies `needs_type(p, P)`.)
  - In `X_ATTACH_TARGET`: pop `etype = _xboot_queue.pop(0)` if `_xboot_queue` is non-empty; if `not needs_type(c, etype)`, subtract `250` from `v` (same penalty tier as `missing_cost == 0`, so `{P}` is routed to `Metagross ex` / `Latias ex` / `Beldum` instead of being wasted on a `Genesect ex [P]` or `Mega Skarmory ex [P]`).
- **Test position**: `ep130538037_g0 T7` (`Genesect ex` Active `[P]`, `Steven's Metagross ex` on bench `[-]`, X-Boot picks `M` then `P`). Correct move: attach `P` to `Steven's Metagross ex` (not `Genesect ex`).
- **Risk**: Assumes `X_ATTACH_TARGET` prompts follow the exact FIFO order of `X_PICK_FROM_DECK` (observed in `ep130538037_g0 T7`, `ep130538659_g1 T4`, `ep130537113_g0 T3`, `ep130538352_g0 T4`); if another card ever used `X_PICK_FROM_DECK`, clearing the queue on non-X-Boot contexts prevents stale state.

### 5. Handle Item-lock (`Budew`), block full-bench `Ultra Ball`, and protect key Trainers in `keep_value()`
- **Functions**: `score_supporter()`, `score_play()`, `need_value()`, `keep_value()`
- **Rule**:
  - Add `item_locked(board)`: True if `(board.opp_active and board.opp_active["id"] == 235)` or if an expected Item play is missing from `board.sel["option"]` (e.g. `RARE_CANDY in board.hand and METAGROSS in board.hand and board.my_turn_no >= 2 and any(p["id"] == BELDUM and not p.get("appearThisTurn") for p in board.in_play)` yet no `T_PLAY` option has `hand[o["index"]] == RARE_CANDY`).
  - In `score_supporter(LILLIE)`: only hold `Rare Candy + Metagross ex` when `not item_locked(board)` (`if holding and board.combo_live() and not item_locked(board): return 0`). When `item_locked(board)` and we have no ready attacker, return `78` so we dig for Energy/`Metang`.
  - In `score_supporter(PETREL)` and `need_value()`: when `item_locked(board)`, don't score `key_missing` for Items and set `need_value` of Items (`RARE_CANDY`, `TROLLEY`, `ULTRA_BALL`, `POKE_PAD`, `POFFIN`) to `5`, so `Petrel` searches `LILLIE` instead of unplayable Items.
  - In `score_play(ULTRA_BALL)`: only include Basics (`BELDUM, LATIAS, KANGASKHAN, GENESECT, SKARMORY`) in `want` when `board.bench_room > 0`.
  - In `keep_value()`: protect singletons (`BOSS: 55` if `hand.count(BOSS) == 1`, `PETREL: 55` if `not board.cur.get("supporterPlayed")`, `ENERGY_RECYCLER: 55` if `sum(1 for c in board.discard if c in (E_METAL, E_PSYCHIC)) >= 2 or board.in_deck(E_METAL) + board.in_deck(E_PSYCHIC) <= 4`).
- **Test position**: `ep130538965_g0 T9` (under Budew Item-lock, holding `Lillie's Determination`, `Judge`, `Rare Candy`, `Metagross ex`, `Lillie's Clefairy ex` with `Beldum` on bench and 0 energy). Correct move: `PLAY Lillie's Determination` instead of `END`.
- **Risk**: Playing `Lillie's Determination` under Budew shuffles away `Rare Candy + Metagross ex`, which can delay `Metagross ex` by a turn if the opponent switches Budew out immediately next turn; raising `keep_value` on `Petrel`/`Boss`/`Energy Recycler` can occasionally block an early `Ultra Ball` if the hand lacks Energy/extra Basics to discard.

## Deck observations

- **Wall vulnerability (`Crustle`)**: 11 of our 16 Pokémon are ex, so once `Steven's Beldum`/`Steven's Metang` evolve, only `Boss's Orders` or `Mega Skarmory ex` bench sniping can take prizes against `Crustle` (`ep130539468_g0`, `ep130539468_g1`).
- **Energy exhaustion**: With 12 Basic Energy (`6 Metal, 6 Psychic`), discarding Energy to `Ultra Ball` and discarding `Energy Recycler` (`ep130538965_g1 T1`, `ep130538659_g1 T4`, `ep130537424_g0 T9`) left `X-Boot` empty by mid/late game (`ep130537424_g0 T11`, `ep130538965_g1 T13`).
- **`Judge` rarely helped**: The 1-of `Judge` sat dead in hand or was discarded to `Ultra Ball` across multiple games (`ep130538037_g0 T5`, `ep130538965_g0 T9–T17`, `ep130539468_g1 T18–T26`); a `Switch` or 3rd `Buddy-Buddy Poffin` / 2nd `Genesect ex` would reduce Item-lock and single-Basic start losses (`ep130537113_g1`).

## Opponent strategies

- **Hide 'n' Sneak / Dhelmise** (`ep130537113_g0`, `ep130537113_g1`): Discards `Hide 'n' Sneak` Pokémon (`Poltchageist`/`Sinistcha`/`Shuppet`/`Banette`) to hit 170 for `{P}` with 1-prize `Dhelmise` (plus `Legacy Energy` -1 prize); answer by protecting `Beldum` on bench, sweeping with 340-HP `Metagross ex` behind `Full Metal Lab` (turns 170 into 140 = 3-hit KO), and never retreating `Latias ex` into `Beldum`.
- **Hydrapple ex / Teal Mask Ogerpon ex / Meganium** (`ep130537424_g0`, `ep130537424_g2`): Chains `Teal Dance`, `Forest of Vitality`, `Ripening Charge`, and `Meganium`'s `Wild Growth` to flood `{G}` energy and one-shot ex Pokémon; answer by keeping 3-prize `Mega Kangaskhan ex` out of Active when unready, taking 2-prize KOs on `Ogerpon ex`/`Fezandipiti ex` with `Mega Skarmory ex` (220 dmg) or `Boss's Orders` + `Metagross ex`, and retreating for lethal.
- **Mega Abomasnow ex / Kyogre** (`ep130538037_g0`): Plays ~34 `{W}` energy so `Hammer-lanche` mills top 6 for 300+ dmg; answer by evolving `Metagross ex` fast (200 × 2 `{M}` weakness = 400 dmg OHKO) and never promoting 0-energy 3-prize `Mega Kangaskhan ex`.
- **Dragapult ex / Budew** (`ep130538352_g0`, `ep130538352_g1`, `ep130538965_g0`, `ep130538965_g1`): Locks Items with `Budew` (`Itchy Pollen`) + `Crushing Hammer` while setting up `Drakloak` and `Dragapult ex` (`Phantom Dive` 200 + 60 bench spread); answer by using `Lillie's Determination` under Item-lock to find Energy/`Metang` to KO `Budew`, benching `Lillie's Clefairy ex` so `Latias ex`/`Clefairy ex` OHKO `Dragapult ex` for `{P}` weakness, and retreating damaged `Kangaskhan ex`/`Latias ex`.
- **Mega Lucario ex / Solrock-Lunatone** (`ep130538659_g1`): Draws with `Lunar Cycle`, accelerates `{F}` energy with `Aura Jab` onto 340/440-HP `Mega Lucario ex`, and hits `{F}` weakness with `Premium Power Pro` + `Hariyama` gust; answer by pivoting `Mega Kangaskhan ex` (`{F}` weak, 3 prizes) to bench immediately and attacking with `{F}`-resistant `Mega Skarmory ex` + `Full Metal Lab`.
- **Crustle wall** (`ep130539468_g0`, `ep130539468_g1`): Walls Pokémon ex with `Crustle` (`Mysterious Rock Inn`) while chipping for 90 and benching Grass attackers; answer by keeping one `Steven's Metang` (70 dmg), gusting non-Crustle targets with `Boss's Orders`, and sniping the bench for 220 with `Mega Skarmory ex`.
