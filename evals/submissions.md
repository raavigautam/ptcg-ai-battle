# Kaggle submissions

One row per submission, so every leaderboard entry maps to its exact code and to the
local results it was submitted on. CLAUDE.md asks for a `sub-vN` git tag on the commit;
the Claude cloud session can't push tags (the git proxy and the GitHub API both refuse),
so the commit is recorded here and the owner can add the tag from a laptop:
`git tag sub-v1 571991b && git push origin sub-v1`.

| Name | Date (UTC) | Kaggle ref | Commit on `main` | Agent | Local results at submission | Leaderboard |
|---|---|---|---|---|---|---|
| sub-v1 | 2026-12-14 06:04 | 59849224 | `571991b` | v2: rules, Metal toolbox, goes first | 98.3% ± 0.8% vs `first`, 84.4% ± 2.2% vs v1 (local); 99.0% ± 1.1% vs `first` in Kaggle's env; 0 errors. No ladder rating (stage 4 not built) | pending |

Submitted from Railway (run `20261214-060448_728c5bdc-e554-43`): `RUN_CMD` =
`./scripts/submit.sh '<message>' && kaggle competitions submissions -c <competition>`.
Kaggle reported 4 submissions left that day.
