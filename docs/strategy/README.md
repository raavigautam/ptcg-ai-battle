# Strategy docs: one per agent version

For V11.x, start with the [strategy review and product scorecard](v11-review.md) and [V11.4 release](v11.4.md).
See the [V11 through V11.4 detailed strategy reference](v11.4-decisions.md) to trace a Battery move or prioritize the next experiment.
See the [V11.5 plan](v11.5.md) for opponent calibration and attack conversion.

**Owner's rule (2026-12-14): every agent version has a strategy doc before it is built.**
A session asked to start a new agent version, or to change `agent/` for it, first checks
that `docs/strategy/vN.md` exists for that version. If it doesn't, the session stops and
asks the owner for one (or drafts it with the owner) before writing code or changing the
deck. `tools/check_docs.py` enforces this in CI and in the Stop hook (see below).

## What a strategy doc holds

- What the version is for: the losses or results it answers, with links to the records.
- The deck (full list, or "unchanged from vN-1") and its game plan.
- The play rules to add, change or remove, each with its intended effect.
- The matchup plan for the archetypes we meet on the ladder.
- The saved-position tests and the eval stages it must pass (CLAUDE.md).
- A **status header**: proposal / checked / built / submitted, and the claims still to be
  checked against the card data and the games. A doc from Gemini or anyone else is advice:
  each card claim is checked before it becomes a rule (`docs/gemini/README.md`).

Card names and paraphrased effects are fine; never paste the licensed card text.

## Which version a change belongs to

- Frozen versions live in `agents/vN/`. Work in `agent/` builds the next one: highest
  frozen N + 1 (with `agents/v4` frozen, `agent/` builds **v5**).
- Freezing a version (adding `agents/vN/`) also needs `docs/strategy/vN.md`.

## Index

| Version | Strategy doc | Source | Status |
|---|---|---|---|
| v1–v3 | Before this rule: the plan is in [docs/deck.md](../deck.md) and the version records in [evals/README.md](../../evals/README.md) | Owner, Claude, Gemini reviews | Built; v2 = sub-v1, v3 = sub-v2, v3 + `mega_pivot` = sub-v3 |
| v4 | [v4.md](v4.md) | Gemini, from the review doc of 2026-12-14 | First cut built 2026-12-14; **failed stage 2** (17.1% vs v2; its rules on the v3 deck 48.9%). Superseded by v4.1 |
| v4.1 | [v4.1.md](v4.1.md) | Gemini, from v4's stage 2 results (owner, 2026-12-14) | Revision of v4: 18-Pokémon deck with Poké Pad and 4 Rare Candy back, setup gated on the Beldum engine, two priority fixes. Revision 2 (2026-12-14) adds nine loophole fixes and an X-Boot tier order. Built with `active_first` and `drilling` (Excadrill's attack fix); **fails stage 2**: 36.9% vs v2. Submitted as sub-v4 (owner's override); frozen in `agents/v4` |
| v5 | [v5.md](v5.md) | Owner, from the [sub-v3 / sub-v4 leaderboard analysis](../../evals/error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md) | Four bug fixes on the v4.1 deck, each switchable: `xboot_type`, `paid_retreat`, `low_deck`, `crustle_keep`. Built 2026-12-14: 54.5% vs sub-v4, 41.1% vs v2 ([record](../../evals/2026-12-14_v5-run.md)); Fix 1's "typed slots first" dropped (−11 points). **Submitted as sub-v5** (ref 59888393) |
| v6 | [v6.md](v6.md) | Owner, from the [sub-v5 leaderboard analysis](../../evals/error_analysis/2026-12-15_sub-v5-leaderboard.md) | v6 deck and four switches (`seen_wall`, `keep_nonex`, `recycler_type`, `attack_lock`). 60.5% vs sub-v5. **Submitted as sub-v6** (ref 59901904); frozen in `agents/v6`; last version of hand-written rules |
| v7 | [v7.md](v7.md) | Owner: the v7–v9 white paper (search, learned value/policy, expert iteration) and the audit decisions, 2026-12-15 | v7-only section approved (2026-12-15). Step 0 (search smoke test) passed: 0 errors in Kaggle's env, ~2 ms per branch. Steps 1–4 done; **submitted as sub-v7** (ref 59926371, full-budget A/B gate not run); frozen in `agents/v7` |
| v8 | [v8.md](v8.md) | Owner: "Learned Value Model for 2-Ply Search" and the v8 audit decisions, 2026-12-15 | Value model base+g1+g4 shipped; **submitted as sub-v8** on the owner's call (ship gate stopped); frozen in `agents/v8` |
| v9 | [v9.md](v9.md) | Owner: "Re-Runnable Deck-Specific Policy Prior & Expert Iteration", 2026-12-16; deck switch to the Ogerpon / Kangaskhan toolbox | Policy prior cloned from top players (single + multi-card picks) + v8 search, no card rules: smoke 78–22 vs `first`, 66–34 vs v8 ([record](../../evals/2026-12-16_v9-build.md)). **Submitted as sub-v9** (ref 59971994, 2026-12-16; stage 3 0 errors); frozen in `agents/v9` |
| v9.1 | [v9.1.md](v9.1.md) | Owner, 2026-12-16: retrain the search for our deck | v9 + a value model trained only on our deck's positions (AUC 0.799 vs 0.789 on our deck); packed from `agents/v9_1`; 104–96 vs v9, 82–18 vs `first`; **submitted as sub-v9.1** (ref 59979005) |
| v9.2 | [v9.2.md](v9.2.md) | Owner, 2026-12-16: "submit 9.2 with removing the search" | v9.1 with the search off: policy prior + generic fallback; packed from `agents/v9_2`; **submitted as sub-v9.2** (ref 59979772) |
| v9.3 | [v9.3.md](v9.3.md) | Owner, 2026-12-16: back to the Metagross deck, trained for it, compared with v7 and v8 | v8 (Metagross deck, v6 rules, search) + a value model trained only on Metagross or Mega Excadrill ex states (8 days of daily data); A/Bs vs v8 and v7, the owner decides; being built (`agents/v9_3`) |
| v10 | [v10.md](v10.md) | Owner, 2026-12-16: the two changes from v9's retrain record | Spare-copy option features and a learned pick count; proposal, being built |
| v11 | [v11.md](v11.md) | Owner, 2026-12-17: close the gap to the top of the ladder; an agent that evolves as it plays | Plan: calibrated leaderboard test first; per-turn metrics; turn → attack → prizes → race-to-win chain, deck belief and move models per top deck, walls anticipated through abilities; whole-turn search; no hand-written strategy rules (each becomes a test); daily learning loop. Approved 2026-12-17 (step 2 deck: Mega Lopunny ex); step 0 (calibrated field test) being built |
| v11.1 | [v11.1.md](v11.1.md) | Owner, 2026-12-18: the fix from the [sub-v11 leaderboard analysis](../../evals/error_analysis/2026-12-18_sub-v11-leaderboard.md) | v11 with a whole-turn search that keeps cut worlds, rotates candidates and plays cheaper lines; sub-v11 frozen in `agents/v11`; **submitted untested** (owner's call), as sub-v11.1 (ref 60057220) |
| v11.2 | [v11.2.md](v11.2.md) | Owner, 2026-12-18: nothing prior to v11; retrain everything on leaderboard data, build and submit quickly | v11 encoder, v11 value model (win + prizes), chain tables, v11 move models and policy; no v9 fallback; no evals (owner's call), stage 3 kept; **submitted as sub-v11.2** (ref 60076607) |
| v11.3 | [v11.3.md](v11.3.md) | Owner, 2026-12-18: the search should play the opponent's turn as a strong player (items 1 and 2) | Several sampled opponent replies, the line scored against the worst; a goal reply toward a reachable knockout; **submitted as sub-v11.3** (ref 60086775) |
| v12 | [v12.md](v12.md) | Owner, 2026-12-17: train on GPU like competitors' 1M-parameter transformers | Proposal: a transformer move model trained in a private Kaggle notebook (free GPU) on step 3a's days, staged with a same-result check before any GPU time; replaces step 3a's networks behind `MovePolicy` only if it beats them by 3+ points top-1 and passes step 1's turn bar. Built by its own session, in parallel with v11 |
