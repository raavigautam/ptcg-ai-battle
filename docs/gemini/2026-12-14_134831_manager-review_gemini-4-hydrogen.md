# Gemini manager review: 2026-12-14 134831 UTC

- Run: `20261214-132631_dd9bf2e0-4572-4b`
- Model: `gemini-4-hydrogen`
- Input: analyst records 2026-12-14_133212_strategy-review-sub-v2_gemini-flash-latest.md, 2026-12-14_133939_strategy-review-sub-v1_gemini-flash-latest.md; docs submissions.md, README.md, deck.md, 2026-12-14_sub-v1-v2-ladder-check.md; spot-checked ep130541434_g1_aseat1.jsonl.gz, ep130556202_g1_aseat1.jsonl.gz, ep130538659_g1_aseat0.jsonl.gz, ep130537424_g0_aseat0.jsonl.gz
- Tokens in/out: 53725/3269
- Card-text quotes removed: 0
- Advice only: each proposal is checked against the games and card text, then needs a
  saved-position test and an A/B before it ships.

---

## Verdicts

| Finding | Source | Verdict | Evidence checked |
|---|---|---|---|
| Meowth ex missing from `agent/main.py` starts Active, can't retreat, suicide-attacks | `strategy-review-sub-v2` | **plausible** | Unchecked in spot-check logs, but consistent with `sub-v1-v2-ladder-check.md` counts: bench-out losses rose 6%→11% and seat-0 / Lucario records dropped (5–10, 1–5). Code internals unverified in logs. |
| Meowth ex is never benched from hand (`score_play` requires `cid in POKEMON`) | `strategy-review-sub-v2` | **rejected** | `ep130556202_g1_aseat1` T3 explicitly plays `PLAY Meowth ex` from hand to bench and activates Last-Ditch Catch. |
| Unready Mega Skarmory ex starts Active (`active_value=70`) and is promoted over Metagross ex (`promote_value=45`) | `strategy-review-sub-v2` | **needs evidence** | Spot-checked citation `ep130556202_g1_aseat1` T0 had Skarmory as the *only* Basic in hand, and T6 promoted `Steven's Metagross ex`, not Skarmory. Other 6 cited games unchecked. |
| Safeguard (Sylveon `330`) immunity blindness & missing `{M}`/`{P}` weaknesses (Sylveon, Mega Lucario) | `strategy-review-sub-v2` | **needs evidence** | None of the cited games (`ep130555279`, `ep130555590`, `ep130557434`) were spot-checked, and card IDs/weaknesses are claimed without card-data verification. |
| Judge deprioritized against big Alakazam hands (7 games; T3 cites 11-card hand) | `strategy-review-sub-v2` | **rejected** (T3/T6 citation) / **confirmed** (T5, T9) | In `ep130556202_g1_aseat1` T3, opponent hand was **4** (not 11), and T6 had no Judge option. However, T5 (`hand 11`, played Petrel) and T9 (`hand 21`, attacked without Supporter) confirm Judge was skipped against huge hands. |
| Missing Raging Bolt ex (`63`) in `DRAGONS` prevents Clefairy ex benching | `strategy-review-sub-v2` | **needs evidence** | `ep130558359` unchecked; card ID `63` unverified against card data. |
| Evolving away last Metang into Metagross ex vs Crustle | `strategy-review-sub-v2` & `sub-v1` | **plausible** | Cited Crustle games unchecked, but consistent with Crustle 0–5 (sub-v1) and 1–2 (sub-v2) records in `sub-v1-v2-ladder-check.md`. |
| Mega Kangaskhan ex starts Active, is promoted unready, and refuses free retreat at 300 HP | `strategy-review-sub-v1` | **confirmed** | `ep130538659_g1_aseat0` T0 picks Kangaskhan Active over Fezandipiti/Skarmory (KO'd T3 for 3 prizes, then promotes Skarmory over Beldum). `ep130537424_g0_aseat0` T8 promotes 0-energy Kangaskhan over Beldum/Latias/Fezandipiti and T9 chooses `END` instead of `RETREAT` (KO'd T10 for 3 prizes). |
| Budew Item-lock freezes Lillie and sends Petrel for dead Items | `strategy-review-sub-v1` | **plausible** | `ep130538965`/`ep130538352` unchecked; consistent with 0–2 Dragapult record in `sub-v1-v2-ladder-check.md`. |
| `combo_live` Rare Candy bug on Metang (evolves Beldums to Metang, stuck holding Candy + Metagross ex) | `strategy-review-sub-v1` | **confirmed** (stuck state) / **needs evidence** (Petrel pick) | `ep130541434_g1_aseat1` T5 evolves both Beldums to Metang and ends holding `Rare Candy` + `Steven's Metagross ex`. (`Rare Candy` was already in hand before Petrel; Petrel's `deck3` pick isn't named in the log.) |
| Off-color `{P}` attachment bricks Genesect ex | `strategy-review-sub-v1` | **needs evidence** | `ep130540502`/`ep130538037` unchecked; Genesect ex attack cost unverified in card data. |
| "Matchups, not mistakes, decide most games" **doesn't hold** | Both Gemini records | **needs evidence** | Analysts checked 0 wins and generalized from 4–15 bug-tagged losses, while missing/misreading citations (`ep130556202_g1` T3, `ep130541434_g1` T7). |
| "Attacked without attaching energy" **holds** in sub-v1 | `strategy-review-sub-v1` | **rejected** | Both spot-checked turns explicitly attached energy: `ep130541434_g1_aseat1` T7 (`ATTACH Basic {M} Energy -> bench1`) and `ep130537424_g0_aseat0` T5 (`ATTACH Basic {M} Energy -> bench0`; T7 had no energy in hand). |
| "Benching Basics" tag in losses **holds** / **partly** | Both Gemini records & `ladder-check` | **needs evidence** | Wins weren't tagged. Spot-check `ep130537424_g0_aseat0` T11 held a 3-prize Kangaskhan with 1 open bench slot (intentional `keep_open`) and lost on prizes (`reason: 1`), not bench-out. |
| "Ended/attacked without evolving" **partly** explains sub-v1 | `strategy-review-sub-v1` | **confirmed** (T5 state) / **needs evidence** (tag rate) | `ep130541434_g1_aseat1` T5 held unplayable `Rare Candy` + `Metagross ex` over Metangs, though `sub-v1-v2-ladder-check.md` shows `—` (0%) for this tag in sub-v1. |
| Matchups drive most ladder outcomes (19–2 vs Abomasnow; 2–19 vs Alakazam/Crustle/Dragapult/Metagross; 21–28% 0-prize losses) | `sub-v1-v2-ladder-check.md` | **plausible** | Consistent with `sub-v1-v2-ladder-check.md` archetype/prize counts and `ep130556202_g1` (Alakazam 20-card hand), but confounded by unfixed bugs and unread replays. |
| v3 hurt vs Lucario (8–7→1–5) and seat 0 (20–21→5–10); v3 regressed vs v2 | `sub-v1-v2-ladder-check.md`, `submissions.md`, `lessons-learned.md` | **plausible** | Consistent with local A/B (`46.6%`/`47.7% ± 2.2%` vs v2) and Kaggle scores (`394.6` vs `449.1`), though Kaggle match margins (±11–14%) overlap and deck + rules changed together in sub-v2. |
| "Attacked without attaching" (2%→14%) & "without evolving" (0%→8%/6%) point to v3 rules | `sub-v1-v2-ladder-check.md` | **plausible** | Consistent with sub-v2's higher tag counts, though auto-tag accuracy needs checking given false positives above. |

## What the analysis gets wrong or misses

- **Hallucinated citations:** Gemini misread multiple turns we checked (`ep130541434_g1` T7 and `ep130537424_g0` T5 *did* attach energy; `ep130556202_g1` T3 opponent had 4 cards, not 11, and T0/T6 didn't show Skarmory preference; Meowth ex *was* benched in `ep130556202_g1` T3). No proposed rule should be trusted without opening the replay first.
- **Zero win-sample comparison:** Neither Gemini nor `sub-v1-v2-ladder-check.md` checked tags or patterns in won games. Treating 50%-tagged "benching Basics" or Judge holds as loss causes repeats the v1 error.
- **Rules-from-memory and bundling risk:** Both reviews bundle 5 multi-part rule tweaks from 2–7 games each and cite unverified card IDs/weaknesses (`330`, `63`, `678`, `781`) and code internals (`agent/main.py` isn't in logs). Shipping another rule bundle without one-change A/B will repeat v3's regression.
- **Confounded deck + rules in sub-v2:** Replacing Mega Kangaskhan ex with Meowth ex at the same time as v3's rules (and apparently omitting Meowth ex from `agent/main.py`) hides whether Lucario/seat-0 losses came from v3's rules or from unconfigured Meowth ex.
- **Missing local gate:** `search_pilot` isn't calibrated yet (0.61 ranking score), 53 new pool decks aren't committed, and `replay_pages.py` crashes on 5 sub-v1 episodes.

## Next steps

1. **Fix `replay_pages.py` `TypeError`, commit the 53 new pool decks, verify card IDs/weaknesses (`Meowth ex`, `Sylveon`, `Raging Bolt ex`, `Mega Lucario ex`, `Genesect ex`) via `deck_check`, and run `analyze_losses.py` on wins too** | Claude session + Railway run | Pre-eval prep | 0 viewer errors on all 121 episodes; 82 pool decks in `decks/pool/`; card-data table & win-vs-loss tag counts logged.
2. **Complete a 50+ lost-game error analysis across sub-v1 and sub-v2 (with win comparison), reading the remaining cited games (Meowth ex, Sylveon, Budew, Raging Bolt, Lucario, seat 0)** | Claude session (plus Flash only on unread/win games if needed, verified by hand) | Error analysis (`CLAUDE.md` gate) | `evals/error_analysis/` doc committed with free-text counts over 50+ losses vs wins and saved-position tests written for each confirmed bug.
3. **Isolate v2-deck vs v3-deck (v2 rules on both) and test confirmed fixes one at a time via `rule_buildup.sh` (starting with Meowth ex / Kangaskhan active & retreat fixes, `combo_live` Beldum fix, 0-damage/Safeguard check, Budew Lillie/Petrel, Judge vs 10+ cards)** | Claude session + Railway run | Stage 1 (`pytest` saved positions) → Stage 2 (paired/alternating A/B vs v2) | 100% `pytest` pass; only changes scoring ≥50% (no regression within 95% margin) vs v2 stay.
4. **Calibrate `search_pilot` on the 82-deck pool, then gate the winning candidate on the full pool + held-out decks + Kaggle `cabt` env** | Claude session + Railway run | Stage 3 (`kaggle_env_match.py`) → Stage 4 (`ladder.sh`) | Stage 3: 0 errors, ≥97% vs `first`, 100% vs `random`; Stage 4: calibrated `search_pilot` beats 0.61, candidate beats v2 head-to-head and improves on hard/held-out archetypes.
5. **Submit `sub-v3` on owner's go-ahead** | Owner (approval + git tags) + Railway run (`./scripts/submit.sh`) | Stage 5 (Kaggle leaderboard) | 0 errors/crashes; climbs past `sub-v1`'s 449.1 after ~50+ ladder matches.

## Decisions for the owner

- **Active Kaggle submissions (`sub-v1` vs `sub-v2`):** Keep **`sub-v1` (449.1)** active and **deactivate `sub-v2` (394.6)** unless you specifically want a few more days of v3-deck replays—`sub-v2` regressed locally (47.7% vs v2), trails on the leaderboard, and still ships unconfigured Meowth ex.
- **Working baseline while fixing bugs:** Revert `agent/` locally to **v2's rules + v2's deck** as the clean A/B baseline until Step 3 measures the v3 deck separately under v2 rules and adds verified fixes one by one.
- **Git tags & next submission:** Tag `sub-v1` (`571991b`) and `sub-v2` (`5c9e989`) from your laptop per `evals/submissions.md`, and hold `sub-v3` until Steps 1–4 pass with zero regression vs v2.
