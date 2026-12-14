# Kaggle submissions

One row per submission, so every leaderboard entry maps to its exact code and to the
local results it was submitted on. CLAUDE.md asks for a `sub-vN` git tag on the commit;
the Claude cloud session can't push tags (the git proxy and the GitHub API both refuse),
so the commit is recorded here and the owner can add the tag from a laptop:
`git tag sub-v1 571991b && git push origin sub-v1`.

| Name | Date (UTC) | Kaggle ref | Commit on `main` | Agent | Local results at submission | Leaderboard |
|---|---|---|---|---|---|---|
| sub-v1 | 2026-12-14 06:04 | 59849224 | `571991b` | v2: rules, Metal toolbox, goes first | 98.3% ± 0.8% vs `first`, 84.4% ± 2.2% vs v1 (local); 99.0% ± 1.1% vs `first` in Kaggle's env; 0 errors. No ladder rating (stage 4 not built) | Score 600 at start, 485 after its first ladder games, 440.5 at 09:56; 3–6 in the first 9 matches, 0 errors. [Loss analysis](error_analysis/2026-12-14_sub-v1-ladder-losses.md); 431.2 at 10:09 (below the top 20, which starts at 1226.8; leader 1544.0) |
| sub-v2 | 2026-12-14 09:56 | 59860137 | `6a05ec7` (merged to `main` as `5c9e989`, PR #7) | v3: all v3 rules, v3 deck (no Kangaskhan) | 47.7% ± 2.2% vs v2 (a small regression; owner's decision to submit), 97.7% vs `first` (local); Kaggle's env: 97.0% ± 2.4% vs `first`, 200–0 vs `random`, 0 errors (run `20261214-095344_a2fa572e-386b-40`). Ladder (first-option pilot, uncalibrated): 52.6% vs v2's 52.0% on the 8 hard decks | 394.5 at 10:09, 13 minutes after submitting (still settling; sub-v1 was at 431.2) |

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
