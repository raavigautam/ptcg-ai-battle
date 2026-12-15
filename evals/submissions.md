# Kaggle submissions

One row per submission, so every leaderboard entry maps to its exact code and to the
local results it was submitted on. CLAUDE.md asks for a `sub-vN` git tag on the commit;
the Claude cloud session can't push tags (the git proxy and the GitHub API both refuse),
so the commit is recorded here and the owner can add the tag from a laptop:
`git tag sub-v1 571991b && git push origin sub-v1`.

| Name | Date (UTC) | Kaggle ref | Commit on `main` | Agent | Local results at submission | Leaderboard |
|---|---|---|---|---|---|---|
| sub-v1 | 2026-12-14 06:04 | 59849224 | `571991b` | v2: rules, Metal toolbox, goes first | 98.3% ± 0.8% vs `first`, 84.4% ± 2.2% vs v1 (local); 99.0% ± 1.1% vs `first` in Kaggle's env; 0 errors. No ladder rating (stage 4 not built) | Score 600 at start, 485 after its first ladder games, 440.5 at 09:56, 449.1 at 12:40 (33–42 in 75 matches); 3–6 in the first 9 matches, 0 errors. [Loss analysis](error_analysis/2026-12-14_sub-v1-ladder-losses.md) |
| sub-v2 | 2026-12-14 09:56 | 59860137 | `6a05ec7` (merged to `main` as `5c9e989`, PR #7) | v3: all v3 rules, v3 deck (no Kangaskhan) | 47.7% ± 2.2% vs v2 (a small regression; owner's decision to submit), 97.7% vs `first` (local); Kaggle's env: 97.0% ± 2.4% vs `first`, 200–0 vs `random`, 0 errors (run `20261214-095344_a2fa572e-386b-40`). Ladder (first-option pilot, uncalibrated): 52.6% vs v2's 52.0% on the 8 hard decks | 394.6 at 12:40 (18–28 in 46 matches, 0 errors). [Check](error_analysis/2026-12-14_sub-v1-v2-ladder-check.md) |
| sub-v3 | 2026-12-14 16:50 | 59878555 | `469f4cc` (branch `claude/gallant-fermat-56iom5`, merged to `main` 2026-12-14) | v3 + `mega_pivot` (unready 3-prize Active retreats for free), v3 deck | Stage 2: 47.6% ± 2.2% vs v2 (v3 alone 47.7%, so no change vs sub-v2). Stage 3, Kaggle's env (run `20261214-164751_e2a9e7ac-2cc4-42`): 97.0% ± 2.4% vs `first`, 99.5% ± 1.0% vs `random`, 0 errors. Stage 4 ladder not run (owner's decision to submit). [Analysis](error_analysis/2026-12-14_ladder-losses-hand-read.md) | Pending at 16:50 (sub-v1 440.7, sub-v2 396.1 at that time); 428.7 at 19:49 (sub-v1 440.7, sub-v2 417.9); 420.3 at 20:24 (33–27 in 60 matches, 0 errors). [Leaderboard analysis with sub-v4](error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md) |
| sub-v4 | 2026-12-14 19:49 | 59885345 | `d9d8521` (`main`, PR #11) | v4.1 + `active_first` + `drilling`, v4.1 deck (Drilbur, Mega Excadrill ex, Deoxys CRI 32) | **Below the gate, submitted on the owner's override:** stage 2 36.9% ± 2.1% vs v2, 38.9% vs sub-v3, 97.2% vs `first`. Stage 3, Kaggle's env (run `20261214-194632_d9df5f72-96e1-47`): 97.0% ± 2.4% vs `first`, 200–0 vs `random`, 0 errors. Owner's reason: the v2 A/B hasn't predicted the leaderboard (v3 tied v2 locally, scored lower on Kaggle). [Wins vs losses](error_analysis/2026-12-14_v4.1-drilling-wins-vs-losses.md) | 416.6 at 20:24 (3–5 in 8 matches, 0 errors; too few to compare with sub-v3). [Leaderboard analysis](error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md): 0–8 vs Crustle; Deoxys and Mega Excadrill ex never attacked in a loss (wrong energy types) |
| sub-v5 | 2026-12-14 21:44 | 59888393 | `2992ddf` (`main`, PR #14) | v5: v4.1 deck + `xboot_type` (no wrong-type energy), `paid_retreat`, `low_deck`, `crustle_keep` | Stage 2: **53.3% / 54.5% ± 2.2% vs sub-v4** (two runs), 41.1% vs v2 (doc gate 51% not met; sub-v4 36%), 98.0% vs `first`. Stage 3, Kaggle's env in the submit run (`20261214-214143_b4d28df3-470e-45`): 98.5% ± 1.7% vs `first`, 200–0 vs `random`, 0 errors. Stage 4 ladder: uncalibrated pilot, leads only. Owner's go-ahead. [Record](2026-12-14_v5-run.md) | Pending at 21:44 (sub-v4 445.3, sub-v3 421.5, sub-v2 417.9, sub-v1 440.7 at that time). 0 submissions left that day. **417.6** at 2026-12-15 01:28 (30–33 in 63 matches, 0 errors; sub-v4 426.6, 33–41: within noise). [Leaderboard analysis](error_analysis/2026-12-15_sub-v5-leaderboard.md): X-Boot and low-deck fixes work; Crustle still 2–8; stalls with no attack possible are the top loss cause |
| sub-v6 | 2026-12-15 04:41 | 59901904 | `02fd536` (`main`, PR #16) | v6: v6 deck (9 Metal / 5 Psychic, 2 Deoxys, 2 Metang, 2 Poké Pad, no Full Metal Lab) + `seen_wall`, `keep_nonex`, `recycler_type`, `attack_lock` | Stage 1: 15 saved positions. Stage 2 (run `20261215-033823_2b8297c6-9010-4b`): **60.5% ± 2.1% vs sub-v5** (deck alone 56.8%, `attack_lock` alone 61.3%), 50.2% vs v2, 98.9% vs `first`. Stage 3, Kaggle's env in the submit run (`20261215-043946_dda57311-b2b3-4f`): 199–1 vs `first`, 200–0 vs `random`, 0 errors. Stage 4 ladder not run (uncalibrated pilot). Owner's go-ahead. [Record](2026-12-15_v6-run.md) | Pending at 04:41 (sub-v5 415.6, sub-v4 424.1, sub-v3 421.5 at that time). 4 submissions left that day |
| sub-v7 | 2026-12-15 (pending) | pending | `46ec9f2` (branch `claude/v7-step4`; PR #21 to merge it into `main`) | v7: v6 rules + 2-ply search at high-leverage picks (6 candidates, up to 64 worlds, 75 s per game target, 400 s hard stop), 6-term evaluator, 21-deck prior (held-out decks excluded); v6 deck | **Gate not run, submitted on the owner's go-ahead (2026-12-15):** the full-budget paired A/B (≥ +3 vs v6) wasn't run for this build. Evidence: step 3's build (4 candidates, 24 worlds) +4.8 vs v6 at a tenth of the budget (paired 54.8% ± 4.4%, 400 matches); this build 6–10 vs v6 in 16 full-budget timing matches (±24 points, no signal); no-op check exact (1000–1000). Stage 3 at full budget: 0 errors, worst game 36 s; also run in the submit command. [Record](2026-12-15_v7-step4.md) | Pending |

Submitted from Railway (run `20261214-060448_728c5bdc-e554-43`): `RUN_CMD` =
`./scripts/submit.sh '<message>' && kaggle competitions submissions -c <competition>`.
Kaggle reported 4 submissions left that day.

## What sub-v1 taught us

- Beating `first` 98% said little about real opponents: the ladder brought decks we had
  never played (single-prize swarms, Crustle walls, Budew Item lock, Teal Mask Ogerpon ex,
  Dragapult ex) and v2 went 3–6.
- Losses came from prize trades (3-prize Mega Kangaskhan ex left unpowered in the Active,
  2-prize exes against 0–1 prize attackers), hits 10 HP short (200 vs 210 HP), and walls
  our exes can't damage.
- Fixing those as rules (v3) cost play quality against v2 (46.6%): see
  [the v3 record](2026-12-14_v3-run.md). Next submission needs both: no regression vs v2,
  and evidence against leaderboard-style decks (stage 4 ladder).
