# Evals index

Every agent, deck, A/B and submission in one place. Each row links to its full record
(run ids, tables, conclusions). Add a row in the same commit as a new record.

## Agent versions

| Version | Where | What changed | Status |
|---|---|---|---|
| v0 | `agents/v0` | Random legal moves, sample deck | Baseline: 7–11% vs `first` |
| v1 | `agents/v1` | Hand-written rules + Metal toolbox deck | 95.8% vs `first` |
| v2 | `agents/v2` | First-turn plan for 2nd-turn Metagross ex; goes first | **Submitted as sub-v1**. 84.4% vs v1 |
| v3 | `agent/`, frozen in `agents/v3` | Rules from leaderboard losses + owner's guardrails, each switchable (`AGENT_OFF`); v3 deck | **Submitted as sub-v2** (owner's decision): 47.7% vs v2 with the v3 deck, 97.0% vs `first` in Kaggle's env, 0 errors |
| v3 + `mega_pivot` | `agent/` (sub-v3, ref 59878555) | An unready 3-prize Active retreats for free (`mega_promote` tried and dropped) ([fix 1](error_analysis/2026-12-14_ladder-losses-hand-read.md#fix-1-implemented-mega_promote-ab-pending)) | Stage 2 (2 runs): `mega_promote` loses (−2.6 alone, −3.7 with all rules); `mega_pivot` (free retreat of an unready 3-prize Active) neutral: 47.1% alone vs 47.9% none, 47.6% with v3 vs v3 47.7%. Owner kept pivot, dropped promote |
| v4 | `agent/` ([record](2026-12-14_v4-run.md)) | [Strategy doc](../docs/strategy/v4.md): Mega Excadrill ex + 2 Deoxys (CRI 32) deck, bench-evolve Excadrill to 330, Psychic-weakness knockouts, 4 v3 rules removed | **Fails stage 2**: 17.1% vs v2 (v4 rules on the v3 deck 48.9%; old rules on the v4 deck 37.9%). Diagnosis in progress |
| v4.1 | `agents/v4` (frozen as submitted: sub-v4, ref 59885345) ([record](2026-12-14_v4-run.md#v41-docsstrategyv41md)) | [Strategy doc](../docs/strategy/v4.1.md): 18-Pokémon deck, Beldum engine first (`engine_first`), Excadrill evolve and Night Stretcher priority fixes (`priority_fix`) | **Fails stage 2**: 27.9% vs v2. Deck fixed (46.8% with sub-v3's rules); v4.1's play of Drilbur / Deoxys / Excadrill costs ~19 points. `active_first` (X-Boot to the Active) changed nothing (27.7%). Not recognising Drilbur / Excadrill / all three: 42.8% / 44.4% / 45.0%, so the loss is v4.1's play of the Drilbur line. Cause found in 499 lost games: Excadrill always used Undermine (90), never Maximum Drilling; fix `drilling` ([analysis](error_analysis/2026-12-14_v4.1-drilbur-line.md)): **36.9% vs v2** (control 27.2%), 97.2% vs `first`. Wins vs losses: [analysis](error_analysis/2026-12-14_v4.1-drilling-wins-vs-losses.md) |
| v5 | `agents/v5` (frozen as submitted: sub-v5) | [Strategy doc](../docs/strategy/v5.md): four fixes from the [sub-v3 / sub-v4 leaderboard analysis](error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md) on the v4.1 deck: X-Boot energy by type (`xboot_type`), paid retreat when walled (`paid_retreat`), no deck thinning at ≤ 8 cards (`low_deck`), keep Deoxys / last Metang vs Crustle (`crustle_keep`). 6 saved-position tests in `tests/test_positions_v5.py`, each failing without its fix | **Submitted as sub-v5** (ref 59888393). Passes stage 2 vs sub-v4: 54.5% / 53.3% ± 2.2%; 41.1% vs v2 (sub-v4 36%); 96.7% vs `first`. The doc's "typed slots first" X-Boot rule cost 11 points and was dropped ([record](2026-12-14_v5-run.md)) |
| v6 | `agents/v6` (frozen as submitted: sub-v6) | [Strategy doc](../docs/strategy/v6.md): from the [sub-v5 leaderboard analysis](error_analysis/2026-12-15_sub-v5-leaderboard.md). v6 deck (9 Metal, 2 Deoxys) and four switches: walls seen in play (`seen_wall`), keep Deoxys/Metang vs walls (`keep_nonex`), Energy Recycler per type (`recycler_type`), attack lock from the engine's options (`attack_lock`). 15 saved positions in `tests/test_positions_v6.py` | **Submitted as sub-v6** (ref 59901904). Passes stages 1–3: 60.5% ± 2.1% vs sub-v5 (deck alone 56.8%; `attack_lock` the only rule that moves the mirror, 61.3%); 50.2% vs v2; 98.9% vs `first`; Kaggle env 199–1 / 200–0, 0 errors ([record](2026-12-15_v6-run.md)) |
| v7 step 0 | `agent/` ([record](2026-12-15_v7-smoke.md)) | [Strategy doc](../docs/strategy/v7.md): v6's rules plus `agent/search_core.py`, which searches from the live position after v6 has chosen (measures only, never changes the move) | **Smoke test passed** (run `20261215-054502_8f5542bc-9570-42`): 0 search / 0 game errors in Kaggle's env over 2,481 probes, ~2 ms per branch, win rate unchanged; module state lasts across a match's games. Not for submission |
| v7 step 1 | `tools/seeded_engine.py`, `run_matches.py --engine-seed` ([record](2026-12-15_seeded-engine.md)) | Seeded local engine (a `random_device` shim around the official `libcg.so`, local evals only), paired matches with seats swapped, test-only `SEARCH_BUDGET_SCALE` | **Validated** (run `20261215-062553_5f9bc79c-3939-4d`): v6 vs v5 seeded twice 1258–742 both times; `agent/` (v6 + searches) the same 1258–742; v6 vs v6 50.0% ± 0.0%. Paired margin ±2.0% vs ±2.1% unpaired (different decks) |
| v7 step 2 | `agent/main.py` (`decide`, `round_reset`), `agent/search_core.py` (`generic_choice`, `rollout`), search pilot ([record](2026-12-15_v7-step2.md)) | v6 as a stateless search policy; per-game memory reset on a new game of the match; shared deck-agnostic rollouts for both pilots | **Done** (run `20261215-075846_8444104c-ad94-4f`): 0 root mismatches and 0 memory changes in 328k probes, `AGENT_OFF=round_reset` vs v6 exactly 50.0% ± 0.0%, 0 rollout policy errors, 9.6 ms per branch. Pilot calibration: v2 mean 61.8% (bar 20–50%, fails), AUC 0.69 (passes; old pilot 72.9%, 0.61) |
| v7 step 3 | `agent/` (search at high-leverage picks), `agent/search_core.py`, `agent/deck_prior.json` ([record](2026-12-15_v7-step3.md)) | 2-ply search over sampled worlds, 6-term board evaluator, 21-deck opponent prior (held-out excluded), 120 s target / 400 s hard stop | **Checks passed** (run `20261215-091902_cace6e0e-d3e2-47`): stage 3 at full budget 10–0, 0 errors, worst game 36 s; A/B vs v6 at a tenth of the budget **+4.8** (paired 54.8% ± 4.4%, 400 matches), 0 search errors in 56k searches. The full budget is mostly unused (24-world cap) |
| v7 step 4 | `agent/` budget recalibrated (75 s over ~56 searches), 64 worlds, 6 candidates ([record](2026-12-15_v7-step4.md)) | Ship gate: full-budget paired A/B vs v6 (≥ +3), directional 23-deck ladder | Run A: no-op exact, 66.5 s per game, 0 errors. **Submitted as sub-v7 on the owner's go-ahead; full-budget A/B gate not run** |
| v8 step 1 | `tools/value_data_probe.py`; v7 frozen in `agents/v7` | [Strategy doc](../docs/strategy/v8.md): learned value model for v7's search leaves. Probe: do Kaggle's daily episode datasets exist, what replays we already hold, card CSV columns | **Probe done** ([record](2026-12-15_v8-step1-probe.md)): daily datasets exist (~1,700 episodes a day, `manifest.csv` with `avg_score`), replays rebuild with `games_from_env`; 572 own episodes; 49,433 games in the bucket |
| v8 step 2 | `tools/extract_value_features.py`, `tools/train_value_model.py`, feature groups g1-g4 | Baseline value model on the first extraction (27,850 states, 2,106 Kaggle games); Kaggle rate limit (429) found | **Baseline:** MLP held-out AUC 0.800 vs v7's heuristic 0.734 (+0.066, every phase); the ablation's bar ([record](2026-12-15_v8-step2-baseline.md)) |
| v8 step 2 (ablation) | Re-extraction with compact boards + decks; g1-g4 ablation | 87,250 states (6,718 Kaggle games, 0 errors via whole-day zips); 11 deck archetypes cover 99.7% | **Kept base+g1+g4** (101 features): MLP AUC 0.816 vs heuristic 0.723 (+0.092); turns 1-6 0.719 vs 0.604; g2 hurt, g3 ≈ g4, both together worse ([record](2026-12-15_v8-step2-ablation.md)) |
| v8 step 3 | `agent/value_weights.npz` (base+g1+g4) in `search_core.evaluate`; leaf diagnostics | Model on vs v7 (200, scale 0.1) with leaf errors, µs per leaf, model-vs-heuristic picks on the same rollouts; no-op `AGENT_OFF=value_model` | **Plumbing and no-op pass:** 0 errors, 0 leaf errors, 237 µs per leaf; off = 51.5% ± 6.5%. **On vs v7: 49.0% ± 6.2% paired, no gain at this size**; model and heuristic pick differently in 39% of searches; margin scale checked: the same size as the heuristic's (24 vs 40 for equal switch rates), no rescale ([record](2026-12-15_v8-step3.md)) |
| v8 step 4 | Ship gate vs v7 (2,000 paired, scale 0.1) | Stopped at 100 matches (44–56, 0 errors): the owner judged a mirror test useless for a model meant to help against other decks | **Submitted on the owner's call** as sub-v8 (ref 59939638; stage 3 16–0 in games, 0 errors, model ran in Kaggle's env), gate not run; leaderboard judges ([record](2026-12-15_v8-step4.md)) |
| v9 steps 1–3 | `agent/policy_features.py`, `agent/policy_model.py`, `tools/train_deck_policy.py`, `agent/main.py` wiring; sub-v8 frozen in `agents/v8` | [Strategy doc](../docs/strategy/v9.md): learned deck-specific policy prior for the search's candidates and rollouts; Mode A (Kaggle replays of our deck) and Mode B (search distillation, expert iteration) | **Built, not trained**: 22 new tests, 0.16 ms per decision; plays as v8 until `agent/policy_weights.npz` exists. Mode A: 0 of 3,666 top-half Kaggle seats play our deck, so Mode B carries it ([record](2026-12-16_v9-build.md)) |
| Meta report | `tools/meta_report.py --days 7` (run `20261216-020208_0656ef68-5c36-43`) | Win rate per deck archetype over 25,994 ladder seats (owner's question) | Top: Kangaskhan/Ogerpon toolbox 57.3% (24.5% of seats, 15 teams), Mega Lopunny ex 56.2% (57.4% in the top half); **our Excadrill/Metagross archetype 32.9%, the lowest** ([record](2026-12-16_meta-report.md)) |
| v12 stages 1-2 | `tools/v12_notebook.py`, `tools/v12_stage.py`, `notebooks/v12/` ([record](2026-12-17_v12-stage1-2.md)) | [Strategy doc](../docs/strategy/v12.md): a private Kaggle notebook extracts decisions with step 3a's code from mounted daily datasets, then retrains step 3a's 128-64 generalist as a same-result check before any GPU time | **Built**, not yet run on Kaggle |
| v9 deck switch | `agent/deck.csv` = meta-756 (Ogerpon / Kangaskhan toolbox), `agent/main.py` = policy + search + generic fallback (v6 rules only in `agents/v8`) | Owner's decision after the meta report: clone the ladder's best deck's top players (Mode A) | **Mode A trained** (run `20261216-042230_38020a14-96c3-4d`): held-out top-1 57.2% vs fallback 27.5%; smoke 66–34 vs `first`, 60–40 vs v8, 4–96 without the policy; 0 errors. Policy alone 49–51 vs `first`: search adds ~17 points; the policy's own play is the gap ([record](2026-12-16_v9-build.md)) |
| v9 multi-card picks | `agent/main.py` `policy_choice` (top k, k from the fallback's count), `train_deck_policy.py` multi-card targets and set metrics, retrained weights | Owner: the fallback's multi-card picks looked like the policy-alone leak; learn them from Mode A | **Retrained** (run `20261216-075911_7b7fa5a5-8547-4e`): multi-card exact sets 51.4% vs fallback 38.2%; smoke 78–22 vs `first`, 66–34 vs v8; policy alone 63–37 / 47–53 (was 49–51 / 33–67); deck-outs halved, Kangaskhan stall remains, more Pokémon ex discarded ([record](2026-12-16_v9-build.md)) |
| v9.1 deck value model | `agents/v9_1` = `agents/v9` + `value_weights.npz` trained on our deck's states only; `--anchors` in `extract_value_features.py`, `--baseline` in `train_value_model.py` | Owner: retrain the search for our deck | Held-out AUC on our deck 0.799 vs 0.789; 104–96 vs v9 (paired 52.0% ± 5.7%), 82–18 vs `first`, 0 errors ([record](2026-12-16_v9.1-deck-value.md)) |
| v9.2 no search | `agents/v9_2` = `agents/v9_1` with `OFF.add("search")` | Owner: sub-v9 and sub-v9.1 scored low; test the policy alone on the ladder | Local only: policy alone 63–37 vs `first`, 47–53 vs v8 (run `20261216-075911_7b7fa5a5-8547-4e`); submitted for the leaderboard's answer ([strategy](../docs/strategy/v9.2.md)) |
| v9.3 Metagross value model | `agents/v9_3` = `agents/v8` + a value model trained on Metagross / Excadrill states (`deck_value_retrain.sh`, anchor groups) | Owner: back to the v7/v8 deck, retrain the search's value model | Held-out AUC 0.825 vs v8's 0.776; 223–177 vs v8 (paired 55.8% ± 4.3%). Run stopped by the owner before upload: weights lost, not submitted ([record](2026-12-17_v9.3-build.md)) |
| v10 | `agent/policy_features.py` spare-copy features, `policy_model.py` + `train_deck_policy.py` learned pick count, `main.pick_count`; runner loads each agent's own helper modules; `agents/v9` frozen | [Strategy](../docs/strategy/v10.md), owner 2026-12-16: the two changes from v9's retrain | **Built, not trained** (v9 weights don't fit the new features) ([record](2026-12-16_v10-build.md)) |
| v11 step 3b | `agent/chain.py`, `tools/build_chain_tables.py`, `scripts/chain_tables.sh` ([record](2026-12-17_v11-step3b-chain.md)) | [Strategy](../docs/strategy/v11.md) 4.1, 4.2, 4.6: attack -> prizes -> race -> win from a damage matrix, a learned wall table and learned heads; win blends the value model with the race; step 4 calls it at every leaf | **Built, table run pending** |
| v11 step 3a | `agent/deck_belief.py`, `tools/opponent_model.py` ([record](2026-12-17_v11-step3a-opponent.md)) | [Strategy](../docs/strategy/v11.md) 4.3, 5: deck belief over the field's lists, hidden cards weighted by behaviour, a move model per top deck; scored on a held-out day; `agents/move_pilot` plays them as step 0's pilots | **First results** (run `2c144a62`): deck read 99.5% right archetype by turn 4, 88% exact list by end of game 1; behaviour-weighted hidden cards no better than uniform; fine-tuned move models 0.54-0.62 top-1 on every decision (separate 0.51-0.60), data helps more than size; as step 0's pilots without search they fail the matchup check (error 0.386, Spearman −0.01) |
| v11 step 1 | `tools/daily_turns.py`, `tools/turn_metrics.py`, `tools/turn_regret.py`, `run_matches.py --search-inputs` / `LAST_PREDICTION`, `scripts/turn_measure_daily.sh` | [Strategy](../docs/strategy/v11.md) sections 6 and 8: per-turn outcomes per layer, turn gain, gap to top players on daily leaderboard games; turn regret and the agent's own chain for the v11 agent (owner: leaderboard data only, new model only) | **Run on 499 top-player games** (run `20261217-064319_31975f2c-7353-4f`): judge AUC 0.820 (turns 1-6 0.695), calibrated; simulated chain weak (knockout Brier 0.218 vs 0.243 constant, gap to top players 0.106, same in won and lost games); empty bench at turn end → 48.6% empty-board losses. **Baseline on held-out 2026-12-16** (run `20261217-103908_a02dd12d-f4ca-46`, 506 games): AUC 0.823, knockout Brier 0.220 (constant 0.240), gap 0.110: the bar for steps 3a and 4 ([record](2026-12-17_v11-step1-measure.md)) |
| v11 build | `agent/` assembly: Mega Lopunny ex deck, deck belief, move-model rollouts, chain and whole-turn search hooks, `tools/v11_bundle.py` ([record](2026-12-17_v11-build.md)) | [Strategy](../docs/strategy/v11.md) section 14: the full v11 with fewer evals | **Submitted as sub-v11** (ref 60040664, 2026-12-18): ft-849 policy, move models, belief, whole-turn search; chain without trained tables. Stage 3 5–1 vs `first`, 3–0 vs `random`, 0 errors, worst game 242 s (run `20261218-024705_d659ee92-5928-44`) |
| v11 step 4 | `agent/turn_search.py`, `tools/turn_search_dev`, `scripts/turn_search_smoke.sh`, `tools/turn_search_report.py` ([record](2026-12-17_v11-step4-search.md)) | [Strategy](../docs/strategy/v11.md) 4.4-4.6: whole-turn search (candidates, policy-guided turn completion, move-model reply, chain / value leaf, mean over worlds, paired-margin switch) | **Built, stand-in engine tests pass (15)**; smoke run on the real engine pending |

## Decks

| Deck | File | Status |
|---|---|---|
| Sample deck | `agents/v0/deck.csv` | v0 only |
| Metal pivot-and-accelerate toolbox | `decks/metal_toolbox.csv`, `agents/v2/deck.csv` | v1–v2 (sub-v1) |
| v3 deck (no Mega Kangaskhan ex) | `agents/sub_v3/deck.csv`, `decks/metal_toolbox_v3.csv` / `.txt` | sub-v2, sub-v3 |
| v4 deck (Mega Excadrill ex, 2 Deoxys CRI 32) | `decks/metal_toolbox_v4.csv` / `.txt` | Failed: 37.9% vs v2 with sub-v3's rules |
| v4.1 deck (18 Pokémon, Poké Pad back) | `decks/metal_toolbox_v4_1.csv` / `.txt` | v4.1, sub-v4, sub-v5 (kept in `agents/v5`) |
| v6 deck (9 Metal / 5 Psychic, 2 Deoxys) | `agent/deck.csv`, `decks/metal_toolbox_v6.csv` / `.txt` | **Current** since v6 (under test) |

Details and how each deck plays: [docs/deck.md](../docs/deck.md).

## Agent-vs-agent and starter-bot results

| Date | Record | Headline |
|---|---|---|
| 2026-12-11 | [v0 vs first](error_analysis/2026-12-11_v0-random-vs-first.md) | 7–93: always-first-option beats random |
| 2026-12-14 | [v0 vs first on Railway](error_analysis/2026-12-14_v0-vs-first-railway.md) | Losses: opponent's Mega ex attacks first |
| 2026-12-14 | [v1 runs](2026-12-14_v1-first-run.md) | v1 95.8% vs `first`; stage 3 passed |
| 2026-12-14 | [v1 losses](error_analysis/2026-12-14_v1-vs-first.md) | v1 loses on its first turn |
| 2026-12-14 | [v2 runs](2026-12-14_v2-first-run.md) | v2 84.4% vs v1; going first 57.2% vs second; stage 3 passed |
| 2026-12-14 | [v3 runs](2026-12-14_v3-run.md) | v3 46.6% vs v2 (regression); ablation; rule build-up |

## Opponent pool (ladder)

Decks in `decks/pool/pool.json`: real leaderboard decks and Gemini-projected ones, played by
`agents/pilot` in `scripts/ladder.sh`. Ladder results go in the record of the version tested.

| Date | Pool | Result | Record |
|---|---|---|---|
| 2026-12-14 | 23 real + 6 Gemini decks; held out: Trynewthing, wwww (Slowpoke) | v2 / v3 / v3 new deck average 52.0 / 50.8 / 52.6 on the 8 hard decks; 96–100% on the rest. Pilot too weak to match the leaderboard | [v3](2026-12-14_v3-run.md#stage-4-first-ladder-run-20261214-074356_6a725d54-27fc-46-commit-2c4f641) |

## Kaggle leaderboard

| Submission | Record |
|---|---|
| sub-v1 (agent v2) | [submissions.md](submissions.md), [ladder loss analysis](error_analysis/2026-12-14_sub-v1-ladder-losses.md) |
| sub-v2 (agent v3, v3 deck; ref 59860137) | [submissions.md](submissions.md), [v3 record](2026-12-14_v3-run.md#decision-submit-v3-with-the-v3-deck-as-sub-v2-owner-2026-12-14) |
| sub-v3 (v3 + `mega_pivot`; ref 59878555) | [submissions.md](submissions.md), [analysis and A/B](error_analysis/2026-12-14_ladder-losses-hand-read.md) |
| sub-v4 (v4.1 + `drilling`; ref 59885345) | [submissions.md](submissions.md), [leaderboard analysis](error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md) |
| sub-v5 (v5; ref 59888393) | [submissions.md](submissions.md), [v5 record](2026-12-14_v5-run.md), [leaderboard analysis](error_analysis/2026-12-15_sub-v5-leaderboard.md) |
| sub-v6 (v6; ref 59901904) | [submissions.md](submissions.md), [v6 record](2026-12-15_v6-run.md), [strategy doc](../docs/strategy/v6.md) |
| sub-v9 (v9, Ogerpon / Kangaskhan deck; ref 59971994) | [submissions.md](submissions.md), [leaderboard analysis](error_analysis/2026-12-16_sub-v9-leaderboard.md): ran as built (0 errors, policy played 87/87 multi picks); 2–6, score 331; policy matches top players' main-step moves 49% on held-out and training games alike; the search changed 46% of our main-step picks; turns without a plan |
| sub-v11 (v11, Mega Lopunny ex; ref 60040664), 08:05 UTC | [leaderboard analysis](error_analysis/2026-12-18_sub-v11-leaderboard.md) (run `20261218-080532_65427dd7-84fd-43`): 37–36 in matches, 0 errors; policy played (81% / 95% agreement); Mega Lucario ex 8–20; no prize taken in 25 of 93 losses; the value-model leaf says 96% where we win 60%. Re-run (run `20261218-082350_094c596c-6683-4d`): **the whole-turn search completed no world on 94% of decisions and changed 0.1% of moves, so sub-v11 played as its policy alone**; chain win forecast Brier 0.280 (worse than a constant), damage forecast half of actual |
| Both, 12:40 UTC check | [ladder check](error_analysis/2026-12-14_sub-v1-v2-ladder-check.md): sub-v1 449.1, 33–42; sub-v2 394.6, 18–28; 0 errors; by archetype |
| sub-v3 + sub-v4, 20:24 UTC | [leaderboard analysis](error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md) (run `20261214-202436_2c06ad8e-fb33-4f`, read by Claude, no Gemini): sub-v3 420.3 (33–27), sub-v4 416.6 (3–5). Both 0–8 vs Crustle (52 ex attacks for 0); sub-v4's Deoxys and Mega Excadrill ex never attacked in a loss (X-Boot ignores energy type); retreat never paid to reach a bench attacker; one-hit-KO prize trades |
| sub-v5 + sub-v4, 2026-12-15 01:28 UTC | [leaderboard analysis](error_analysis/2026-12-15_sub-v5-leaderboard.md) (run `20261215-012831_fc94e278-325a-48`, read by Claude, no Gemini): sub-v5 417.6 (30–33), sub-v4 426.6 (33–41), within noise. `xboot_type` and `low_deck` work; `paid_retreat` fires but Crustle is still 2–8; top loss cause is stalling with no attack possible (31 of 80 losses); unknown walls (Sylveon, Cornerstone Mask Ogerpon ex) take 36 attacks for 0 |
| Both, 50 losses read by hand | [hand-read analysis](error_analysis/2026-12-14_ladder-losses-hand-read.md): top cause is an unready Mega ex we put Active and lose for 3 prizes (Kangaskhan in sub-v1, Skarmory in sub-v2: 15 losses vs 0 wins); 4 saved-position tests (xfail until fixed) |

## Gemini answers

Every Gemini answer (strategy reviews, opponent builder) is committed to
[docs/gemini/](../docs/gemini/README.md), with its index. The Flash and Hydrogen reviews of
sub-v1's ladder losses were used in [v3](2026-12-14_v3-run.md); the opponent builder's 6
decks are in the pool.

## Search pilot

| Date | What | Record |
|---|---|---|
| 2026-12-14 | Deck-agnostic search pilot for the ladder: forward-model probe, then calibration against sub-v1's leaderboard games. v2 72.9% on real decks (Kaggle 26%), ranking score 0.61: not passing yet | [search pilot](2026-12-14_search-pilot.md) |

## Lessons

Surprises and mistakes across all of the above: [docs/lessons-learned.md](../docs/lessons-learned.md).
