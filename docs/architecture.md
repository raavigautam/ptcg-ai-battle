# Architecture: how work and eval runs happen

A living document. **Any agent or person who changes how code is built, run, evaluated or
stored updates this file in the same commit** (see "Keeping this file current" at the end).
It describes how things run, not how the agent plays; game rules are in
[game-rules.md](game-rules.md), working rules in [CLAUDE.md](../CLAUDE.md).

Last updated: 2026-12-17 (v11 step 4 turn-search smoke harness; RUN_CMD runs in its own process group; v11 step 0 redesigned on real matchup data; v11 step 3a opponent model tool, move-model pilot, memory-safe shards).

## 1. Why it's built this way

- The owner works from a phone. Nothing may depend on the laptop.
- The agent will use lookahead search, so eval runs are CPU-heavy: thousands of games at
  seconds each. A phone, or the Claude cloud session, is the wrong place for that.
- Compute should cost money only while a run is going.
- The engine, card data and sample code are licensed for competition use only. They must
  never be committed, baked into an image, or put anywhere public. They are kept only on
  the owner's private Railway volume (and a laptop's git-ignored `data/`).

## 2. The pieces

```
  Owner (phone, Claude app)
        |  asks in chat: "run agent vs first, 2000 matches"
        v
  Claude cloud session  -------- git push --------->  GitHub
  (control plane)                                     raavigautam/ptcg-ai-battle
   - edits code, runs pytest/ruff                     branch railway-runs (for now)
   - drives Railway via the Railway connector               |
   - reads results from Railway logs                        | Railway builds from it
        |                                                    v
        |  set RUN_CMD, deploy, read logs        Railway project "ptcg-ai-battle"
        +--------------------------------------> ┌────────────────────────────────┐
                                                 │ service eval-runs (run-once)   │
                     Kaggle  <-- data download --│  railway/Dockerfile            │
                     (first run, or refresh)     │  railway/entrypoint.sh         │
                                                 │  volume kaggle-data -> data/   │
                                                 │         | upload logs+replays  │
                                                 │         v                      │
                                                 │ bucket eval-results (S3)       │
                                                 └────────────────────────────────┘
```

| Piece | What it does | What it never does |
|---|---|---|
| **Claude cloud session** | Writes code, runs fast checks (pytest, ruff), commits, pushes when the owner approves, starts Railway runs and reports results | Run heavy evals; hold Kaggle data or secrets |
| **GitHub** | Source of truth for code. Railway builds from it | Hold `data/`, replays, logs, secrets |
| **Railway `eval-runs`** | Builds the image, gets Kaggle data from its volume (downloads it the first time), plays matches, analyses replays, uploads results, exits | Stay running between jobs; serve traffic |
| **Railway `kaggle-data` volume** | Private 1 GB disk at `/app/data` on `eval-runs`: the competition data, downloaded once | Hold results; be shared or made public |
| **Railway `eval-results` bucket** | Keeps every run's `logs/` and `replays/` | Hold competition data |
| **Kaggle** | Competition data (downloaded per run), submissions, leaderboard | — |
| **Gemini API** (strategy reviewer, opponent builder) | Called once at the end of a run by `tools/strategy_review.py` (reads lost games, rules and card text, proposes rule changes) or `tools/opponent_builder.py` (proposes opponent decks for the ladder pool) | Edit code; run during a Kaggle game (the submitted agent stays offline) |
| **CI (GitHub Actions)** | `ruff` + `pytest` on push/PR, no `data/`; on PRs, `tools/check_docs.py` fails if a change skips its doc | Play real games |

## 3. Lifecycle of one run

1. **Code is on GitHub.** The run uses whatever commit Railway builds (see §6.2).
2. **Agent sets `RUN_CMD`** on `eval-runs` and starts a deployment.
3. **Railway builds** `railway/Dockerfile` with the repo root as context: Python 3.11-slim,
   `requirements.txt`, the repo minus `.dockerignore` (no `data/`, logs, replays, secrets).
4. **Container starts** `railway/entrypoint.sh`:
   1. Fails fast (exit 2) if `RUN_CMD` or the Kaggle credentials are missing.
   2. Uses the competition data already on the volume (`data/`, mounted from
      `kaggle-data`) and prints when it was downloaded. If it's missing, or
      `REFRESH_DATA=1`, it wipes `data/` and downloads again with `KAGGLE_API_TOKEN`
      (`scripts/download_data.sh`), then stamps the time in `data/.downloaded_at`.
      Credentials are checked for presence only, never printed.
   3. `scripts/build_engine.sh` copies the official Linux `libcg.so` into `data/local/cg`,
      and compiles the engine seed shim `data/local/rd_shim.so` (`tools/engine_seed/rd_shim.c`,
      local evals only) with the image's gcc.
   4. If `S3_BUCKET` is set, checks the bucket (`upload_results.py check`): prints bucket
      name, endpoint host and whether the keys are set (never their values), and exits 3 if
      it can't reach it, so a long run can't fail only at the end.
   5. Prints the CPU count it may use, a run id (`<UTC time>_<deployment id>`), and runs
      `RUN_CMD`, teeing output to `logs/console.log`.
   6. Builds replay viewer pages for each replay folder (`tools/replay_pages.py` ->
      `reports/<run>/`); a failure here never fails the run.
   7. Prints `logs/runs.jsonl` (one summary line per `run_matches.py` call).
   5b. While `RUN_CMD` runs: checkpoints `logs/` and `reports/` every `CHECKPOINT_MIN` minutes and on SIGTERM.
   8. Uploads `logs/`, `replays/` and `reports/` to `runs/<run id>/` in the bucket: 16 files
      at a time, 10 s connect timeout, 3 attempts, and a 20-minute hard limit. Then uploads
      `index-private.html` per viewer (game links are private links valid 7 days) and prints
      `Replay viewer (private link, valid 7 days): <url>`.
   9. Exits with `RUN_CMD`'s exit code (1 if the upload failed).
5. **Container stops.** Restart policy is Never, so compute billing stops. The data stays
   on the volume for the next run.
6. **Agent reads the result** from the deployment logs and reports to the owner.

Inside the run, `tools/run_matches.py --workers 0` plays one match per task across all
CPUs the container may use (cgroup quota respected). Each worker process loads its own
engine, because the engine keeps one game in global state. With `--seed S`, match `m`
reseeds `random` with `S*1_000_003 + m`, so results don't depend on the worker count. The
engine's own shuffles and coin flips use `std::random_device`, and its Python API takes no
seed; `--engine-seed E` seeds them anyway (local evals only, never in a submission):
`tools/engine_seed/rd_shim.c`, loaded before the engine, replaces
`std::random_device::_M_getval()`, and `tools/seeded_engine.py` feeds it a seed only around
`battle_start` / `battle_select` (agents' own searches keep real entropy). Matches 2k and
2k+1 get the same seeds with seats swapped, and the summary adds the paired win rate with
a pair-based margin. Each worker first checks that the same seed replays the same game and
stops the run if not.

## 4. Where data and secrets live

| Thing | Lives in | Notes |
|---|---|---|
| Code | GitHub | |
| Competition data (engine, cards, sample) | Railway volume `kaggle-data` (private, attached to `eval-runs` only) | Licensed. Never in git, image, bucket or chat |
| `KAGGLE_API_TOKEN` | Railway variable on `eval-runs`, sealed | Entered by the owner in the Railway app. Never in chat or git |
| `GEMINI_API_KEY` | Railway variable on `eval-runs`, set by the owner (Google AI Studio key) | Never in chat or git. Owner OK'd sending game data and card text to Gemini (2026-12-14) |
| Bucket credentials | `eval-results`, referenced by `eval-runs` as `S3_*` variables | Reference variables, so no value is copied anywhere |
| Run results (summaries, replays, console) | Bucket `runs/<run id>/` | Replays hold card ids and game states, not licensed code |
| Replay viewer pages | Bucket `runs/<run id>/reports/<run>/` | Show card names (licensed): opened only through private 7-day links; never published |
| Local outputs | `logs/`, `replays/`, `runs/`, `dist/` | Git-ignored |

**Consequence for analysis:** tools that print card names (`narrate.py`,
`analyze_losses.py`) need `data/`. Only Railway runs have it. So replay analysis runs on
Railway too, as part of `RUN_CMD`, and its output is read from the logs (§6.3).
The Claude cloud session holds no bucket keys, but its environment ("Kaggle - Pokemon
battle") allows the bucket hosts `t3.storageapi.dev` and
`eval-results-j7fpqdfk-lbi.t3.storageapi.dev`, so it can open any private link a run
prints (viewer pages, and replays through them). `tools/fetch_runs.py` needs the keys, so
it runs on Railway or a machine that has them.

## 5. Eval stages: where each runs

| CLAUDE.md stage | Where | How |
|---|---|---|
| 1. Saved-position tests | Cloud session + CI | `pytest -q` (engine tests skip without `data/`) |
| 2. Paired SPRT vs previous best | Railway | `run_matches.py A B -n 2000 --workers 0 --seed S --engine-seed S` (paired, seeded; even `-n`). SPRT stopping rule: **not built yet** |
| 3. Kaggle environment check | Railway (or laptop Docker) | `./scripts/build_submission.sh && python tools/kaggle_env_match.py first -n 200`, then `random`. Plays the built archive through Kaggle's `kaggle_environments` `cabt` (its own bundled engine). One process, about 0.4 s per match. Writes replays in the runner's format (`--replays all`), so the viewer and `analyze_losses.py` work on Kaggle's games too (no move reasons: Kaggle runs the agent itself). Gate before submitting, not for A/B |
| 4. Ladder before submitting | Railway | First version: `./scripts/ladder.sh` plays the agent against every deck in `decks/pool/` (real leaderboard decks + Gemini-built ones, see §6.8), each piloted by `agents/pilot` (first options) or, with `PILOT=search`, `agents/search_pilot`; `SET=real` for the real decks only. It ends with `tools/ladder_calibration.py` (v2's ladder vs Kaggle results). Run it for the candidate and for the previous best (`AGENT=agents/v2`). Not trusted until a pilot passes calibration; no TrueSkill rating yet |
| 5. Kaggle leaderboard | Kaggle | From Railway: `RUN_CMD` = `./scripts/submit.sh '<message>' && kaggle competitions submissions -c the-pokemon-company-ptcg-ai-battle-challenge-playground \| head -6`, on the merged `main` commit, only with the owner's go-ahead. Record it in `evals/submissions.md` |

## 6. Agent playbook

For a Claude session asked to run an eval. Use the Railway connector tools.

### 6.1 IDs

| Name | ID |
|---|---|
| Workspace | `ca4b5f51-c4a3-4420-a42d-a3a1a08e9b1b` |
| Project `ptcg-ai-battle` | `cdcb2e7c-16f2-4592-8bb4-2a7e84b37cef` |
| Environment `production` | `33314e8a-1462-4a87-9145-2aa5e640a165` |
| Service `eval-runs` | `cb860cc0-8692-4069-b8bc-a1e6939c4ea6` |
| Bucket `eval-results` | `1e1dc51c-b30c-49c9-8ceb-aaf19d94bdcc` |
| Volume `kaggle-data` (mounted at `/app/data`) | `40fb8024-0e40-4328-adbe-5b93db7add94` |

### 6.2 Start a run

1. Make sure the code to test is committed and pushed (push only with the owner's OK).
2. Set `RUN_CMD` with `set-variables`, `skipDeploys: true`. Examples:
   - `python tools/run_matches.py agent first -n 2000 --workers 0`
   - stage 3 (Kaggle's environment):
     `./scripts/build_submission.sh && python tools/kaggle_env_match.py first -n 200 && python tools/kaggle_env_match.py random -n 200`
   - rule build-up A/B (every `AGENT_OFF` rule alone vs `agents/v2`, about 40 s per 2000
     matches on 8 CPUs): `./scripts/rule_buildup.sh` (`N`, `RULES`, `OPP`, `AGENT` override; `AGENT` = a folder with `main.py` + `deck.csv`, to test another deck)
   - analysis in the same run:
     `python tools/run_matches.py agent first -n 2000 --workers 0 && python tools/analyze_losses.py replays/*`
3. Start the run with the connector's `redeploy`, passing `commitSha` (the full 40-character
   SHA of the pushed commit to test) or `latestCommit: true`. This builds that commit with
   the current settings, like the dashboard's "Deploy Latest Commit".
   - Pushes don't start runs, and neither does `connect-service-source`: both are marked
     SKIPPED by the watch pattern `__no_auto_deploy__`.
   - A plain `redeploy` (no `commitSha`/`latestCommit`) reuses the last build: only for
     rerunning the same code.
   - Starting a run replaces any deployment still running; Railway marks the old one REMOVED.
4. Tell the owner what is running, on which commit, and roughly how long it should take.

### 6.3 Follow and report

- `get-logs` on the deployment (filter `-"%]"` hides progress lines): progress lines `[done/total pct] A w-l-d ...` about every
  5%, then the summary line(s) and `Uploaded N files to runs/<run id>/`.
- Report: win rate with its 95% margin, errors A/B (must be 0), fallbacks (must be 0),
  ms/move mean and max, matches, workers, wall time, run id.
- The log says `Using stored competition data, downloaded <time>` or
  `Competition data downloaded <time>`. Mention the data date when reporting.
- Exit code 3 = bucket check failed; the log line says why.
- Exit code 2 = missing `RUN_CMD` or Kaggle token. Kaggle 401/403 = token expired or rules
  not accepted. `Upload failed` = bucket variables wrong.

### 6.4 Debugging games

- Runs should save every game: `--replays all` (default is losses only).
- The run log ends with `Replay viewer (private link, valid 7 days): <url>`. Give the owner
  that link: an index of every game (filter won/lost/mistake), each game with both 60-card
  decks, the result, and a step-through of every decision (boards, hand, legal moves, the
  chosen move and reason, mistake tags, final board).
- The cloud session can open the same link (Playwright) to check a game before discussing it.
- Text versions, on Railway: `tools/analyze_losses.py replays/<run>` (tag counts) and
  `tools/narrate.py <replay>` (one game). For an older run, prefix
  `python tools/fetch_runs.py get <run id> &&` and use `runs/<run id>/replays/<run>`.

### 6.5 Reading leaderboard games

Kaggle keeps every episode our submission plays on the leaderboard. Only Railway has the
Kaggle token, so download them there:
`RUN_CMD` = `python tools/kaggle_episodes.py <submission id>` (ids in `evals/submissions.md`;
`--limit N` for the newest N). For each episode it saves Kaggle's replay JSON and our
agent's logs under `logs/kaggle_episodes/<sub>/`, writes `episodes.jsonl` (opponent, seat,
result, our final status, game score, opponent deck), and rebuilds every game into
`replays/<stamp>_kaggle-ladder-<sub>/`, so the viewer link and `analyze_losses.py` work on
real leaderboard games against real opponents' decks. All of it lands in the bucket with
the run and stays there for later analysis. `python tools/ladder_health.py logs/kaggle_episodes/<sub>`
(same run) lists each episode's final statuses, Kaggle error fields, our time left per game, odd
results (0-0, games with no decisions) and any problem lines in our agent's logs.

### 6.6 Strategy review (Gemini)

Append to `RUN_CMD`, after the matches:
`python tools/strategy_review.py replays/<run folder> [--max-games 12]`, e.g.
`python tools/kaggle_episodes.py 59849224 && python tools/strategy_review.py replays/*kaggle-ladder*`.
It narrates the lost games, adds the mistake tags, card text, `agent/main.py`,
`docs/deck.md` and `docs/game-rules.md`, and asks Gemini (`GEMINI_MODEL`, default
`gemini-flash-latest`, set as a Railway variable; Pro models need billing on the key) for loss causes with game and turn, and ranked rule changes, each with a
saved-position test. The answer is printed as a `===== GEMINI RECORD docs/gemini/<name>.md` block in the log
(card-text quotes removed, `tools/gemini_record.py`) and saved to `reports/gemini/` and
`reports/strategy/<stamp>.md`. After upload the run prints a private link to each record;
**the session downloads each record from its link and commits it to `docs/gemini/`** (the
log copy can be out of order; `python railway/upload_results.py gemini-links <run id>`
prints links for an older run); the full prompt and raw response go to
`logs/strategy_review/<stamp>/` (trace). `--dry-run` builds the prompt without calling
Gemini. Advice only: a Claude session or the owner turns proposals into tests and code,
and they pass the eval stages like any change. A 404 prints the models the key can use.

**Analyst and manager (owner's design).** Two models, two jobs. The analyst,
`strategy_review.py --model gemini-flash-latest`, gets everything (narrated lost games,
card text, rules) plus our documented findings (`--docs evals/error_analysis/<file>.md`)
and writes the detailed review, including a "Documented findings checked" table;
`--label sub-v2` names its record. The manager, `tools/manager_review.py` (default
`gemini-4-hydrogen`, `GEMINI_MODEL_MANAGER` to change), gets only the analysts' records,
our docs (`evals/submissions.md`, `evals/README.md`, `docs/deck.md`, `--docs`), CLAUDE.md's
spec and eval stages, lessons learned, and the narration of the `--spot-check N` (default
4) games the records cite most. It gives a verdict on every finding (confirmed / plausible
/ rejected / needs evidence), ranked next steps with who, eval stage and success check,
and decisions for the owner. Its prompt has no card list and few games, so the slower
model answers in time (Hydrogen timed out at 600 s on a 97k-token review). Example:
`python tools/strategy_review.py replays/*ladder-59860137 --model gemini-flash-latest --label sub-v2 --max-games 20 --docs <doc> ; python tools/manager_review.py --records reports/gemini/*strategy-review* --replays replays/*kaggle-ladder-* --docs <doc>`.
Both records are committed to `docs/gemini/` like any other. Gemini calls retry HTTP
429/500/503 after 65 s, then 130 s (the free tier allows 250k input tokens per minute per
model; keep one review under ~200k tokens, about 30 games).

### 6.8 Opponent pool (ladder decks)

Spec: test the agent against the decks it will meet on the leaderboard, not only `first`.
- **Real decks:** Kaggle replays hold each player's full deck. After
  `tools/kaggle_episodes.py <sub>`, `python tools/opponent_pool.py logs/kaggle_episodes/*/episodes.jsonl --print`
  adds every distinct opponent deck to `decks/pool/` (card IDs, `pool.json` records the
  source). `--print` puts each list in the log as `DECK <file> <ids>` so a Claude session
  can commit it.
- **Projected decks (opponent builder):** `python tools/opponent_builder.py --decks 6 --print`
  sends the real decks, their card text and a one-line summary of every other card to
  Gemini (`GEMINI_MODEL_BUILDER`, default `gemini-flash-latest`), which proposes completed
  versions of the archetypes we've met and other strong archetypes. Code accepts a deck
  only if all 60 cards resolve with at most 4 copies (`deck_check.py` rules) and the engine
  plays it with 0 errors (`agents/pilot` vs `first`). Trace in `logs/opponent_builder/<stamp>/`;
  `--dry-run` prints the prompt size without calling Gemini. Its answer is recorded the
  same way as a strategy review (`GEMINI RECORD` block, committed to `docs/gemini/`).
- **Pilot:** pool decks are played by `agents/pilot` (always the first options, like
  `first`). The first ladder showed this is far too weak: v2 beat 22 of 30 decks 96–100%
  but went 8–17 against them on Kaggle. Kaggle's own simulator can't help (same engine,
  only `random` and `first`). `PILOT=search` plays them with `agents/search_pilot`, which
  searches every option through the engine's forward model
  ([record](../evals/2026-12-14_search-pilot.md)). `ladder.sh` ends with
  `tools/ladder_calibration.py`, which checks v2's ladder results against its real Kaggle
  result per deck; until a pilot passes it, don't judge agents on the ladder.
- **Held out:** set `"held_out": true` in `pool.json` for one or two real decks; never look
  at their games while tuning. `ladder.sh` labels them.

### 6.9 Rules

- Never print, echo or read back secrets. `get-service-config` shows variable names only;
  prefer it over `list-variables`, which can return values.
- Don't change restart policy, watch patterns, vCPU limits or the volume without the
  owner's OK; they control cost.
- **Refreshing data:** when Kaggle announces a data or engine update, set `REFRESH_DATA=1`
  for exactly one run, then delete the variable. Left on, it re-downloads every run.
- Don't commit anything from `data/`, `logs/`, `replays/`, `runs/`.
- Record every run that informs a decision (SPRT result, ladder, error analysis) in
  `evals/`, with its run id.

## 7. Cost

- A full-budget v7 game spends ~70–76 s searching (step 4): 400 paired matches ≈ 1,000 games
  ≈ 2–3 hours on 8 CPUs. Use `SEARCH_BUDGET_SCALE` for anything but the ship-gate confirmation.
- A search agent costs far more per match than a rule agent: `agent/` with search probes at
  a fifth of their budget (22 ms per move) took 1,046 s for 2,000 matches on 8 CPUs, against
  15 s for v6. Run search A/Bs with a small `SEARCH_BUDGET_SCALE` and `--engine-seed`, and
  keep full-budget runs to a few hundred paired games.

- `eval-runs` is billed for vCPU and memory only while a deployment runs. Cost ≈ vCPUs ×
  minutes. `--workers 0` uses all vCPUs given, so a bigger limit finishes sooner at about
  the same total cost.
- The `kaggle-data` volume (1 GB) is billed for its size all month, even with no runs.
  It can grow, never shrink.
- The bucket is billed for storage. Old replays can be deleted or expired with a lifecycle
  rule.
- Builds take build minutes; avoid needless deploys.
- Check spend with the connector's `get-bill`.
- A strategy review is one Gemini call of roughly 50–150k input tokens (about 12 lost
  games plus rules and card text). The free tier may let Google use the data; billing on
  the AI Studio project avoids that and costs cents per review.

## 8. Status and open questions

| Item | Status |
|---|---|
| `--workers` runner | Done. Tested with a stand-in engine (same results at 1/2/4 workers) |
| Linux engine setup | Done. Works with the real `libcg.so` on Railway |
| Run image + entrypoint | Done. Builds and runs on Railway |
| Upload / `tools/fetch_runs.py` | Done; both use short timeouts and 16 parallel transfers. Fetch tested on Railway |
| Replay viewer (`tools/replay_pages.py`) | Done. Works on real Railway runs (100 matches, 222 game pages); phone layout checked with Playwright |
| Railway project, service, bucket, variables | Created. `KAGGLE_API_TOKEN` set by owner |
| Data volume `kaggle-data` + `REFRESH_DATA` | Created; script paths tested locally with a stand-in engine |
| Bucket variable names | Confirmed by the bucket check: `BUCKET`, `ENDPOINT`, `REGION`, `ACCESS_KEY_ID`, `SECRET_ACCESS_KEY` |
| Code on GitHub | On `main`: PRs merged through 2026-12-15 (latest: PR #19, v7 step 2: stateless v6 policy, shared rollouts) |
| First real run | 2026-12-14: second attempt passed end to end (see change log); first attempt's upload hung, fixed |
| Rule switches + build-up A/B | Done: `AGENT_OFF` (test-only) switches each v3 rule; `scripts/rule_buildup.sh` plays each alone vs `agents/v2`. First run on `c8e8400` |
| Opponent pool + ladder (first version) | Built and run: 29 decks committed in `decks/pool/` (23 real, 6 Gemini; 2 held out). The first-option pilot is too weak to match the leaderboard; no TrueSkill rating |
| Search pilot (deck-agnostic opponent) | Built (`agents/search_pilot`); with v7's shared generic rollouts (run `20261215-075846_8444104c-ad94-4f`) v2 averages 61.8% on the real decks (old pilot 72.9%, Kaggle 26%), ranking score 0.69: ranking passes, mean doesn't. Next: search multi-card picks, more rollouts on key turns ([record](../evals/2026-12-15_v7-step2.md)) |
| Seeded engine, paired matches | Done and validated (run `20261215-062553_5f9bc79c-3939-4d`): seeded runs reproduce exactly, searches don't shift the game's randomness; pairing narrows little with different decks (±2.0% vs ±2.1%), expected to pay for same-deck A/Bs. Linux only (not the Intel Mac build) ([record](../evals/2026-12-15_seeded-engine.md)) |
| SPRT stopping rule | Not built |
| Policy prior (v9) | Mode A retrained with multi-card picks (run `20261216-075911_7b7fa5a5-8547-4e`, ~2 h 20 min: data 9 minutes, 57 epochs of ~2.4 min, early stop): `agent/policy_weights.npz` committed; smoke 78–22 vs `first`, 66–34 vs v8 (policy alone 63–37, 47–53). Built: `tools/train_deck_policy.py` (Mode A + Mode B), replays carry search records; Mode B not yet run ([record](../evals/2026-12-16_v9-build.md)) |
| Search in the submitted agent (v7) | Step 3 passed (run `20261215-091902_cace6e0e-d3e2-47`): stage 3 at full budget 0 errors, worst game 36 s; small-budget A/B +4.8 vs v6 ([record](../evals/2026-12-15_v7-step3.md)). Step 2 done: v6 as a stateless search policy, shared rollouts ([record](../evals/2026-12-15_v7-step2.md)). Step 0 passed in Kaggle's env (run `20261215-054502_8f5542bc-9570-42`): 0 errors, ~2 ms per branch; the agent's `libcg.so` is a separate copy from the env's ([record](../evals/2026-12-15_v7-smoke.md)) |
| Kaggle env check (stage 3) on Railway | Image has `kaggle-environments` 1.33.3 and `rsync`; see §5 |
| Submitting from the cloud | Done from Railway: sub-v1 (ref 59849224) and sub-v2 (ref 59860137) and sub-v3 (ref 59878555) and sub-v4 (ref 59885345) and sub-v5 (ref 59888393) and sub-v6 (ref 59901904) and sub-v7 (ref 59926371, v7 search agent) and sub-v8 (ref 59939638, v8 learned value) and sub-v9 (ref 59971994, v9 policy prior, Ogerpon / Kangaskhan deck) and sub-v9.1 (ref 59979005, deck-specific value model, packed from `agents/v9_1`) and sub-v9.2 (ref 59979772, v9.1 without search, `agents/v9_2`), each gated by stage 3 `--fail-on-error` in the same `RUN_CMD`. Tags can't be pushed from the cloud session |
| Which branch Railway follows long-term | Runs build a given commit (`redeploy` + `commitSha`), from any branch; use `main` for anything that informs a submission |
| Region | Service runs in `ams`, bucket in `sjc`. Fine for now; co-locate if uploads get slow |

## 9. Keeping this file current

Update this file in the same commit as any change to: what runs where, the run lifecycle,
Railway settings or IDs, variables, where data or secrets live, eval stages, or costs.
Move items in §8 as they change, bump "Last updated", and add a line to the change log.

### Change log

- 2026-12-17: v11 submission script `scripts/submit_v11.sh` (`RUN=<step 3a run>`; Railway: Kaggle token, bucket
  keys, card data): fetches that run's `reports/artifacts`, vendors `move_models/` + `deck_belief.json` into `agent/`
  with `ft-849.npz` as our policy (`tools/v11_bundle.py vendor`, in the container only), checks the bundle, builds,
  plays stage 3 (`N_FIRST` 6 vs `first` and `N_RANDOM` 3 vs `random`, two processes side by side,
  `--fail-on-error`), gates on `tools/v11_bundle.py kenv` (searches scored leaves, 0 leaf and search errors, move
  models and belief loaded, slowest game ≤ `MAX_GAME_S` 300 s of our time) and submits only then (`SUBMIT=0` stops
  before). With full search a game may take up to ~240 s, so the gate is roughly 30-60 minutes.
- 2026-12-17: v11 build ([record](../evals/2026-12-17_v11-build.md)): `scripts/build_submission.sh` runs
  `tools/v11_bundle.py check` on any folder with `move_policy.py` (the move models in `move_models/`, the deck
  belief and our deck's policy must ship and load; `ALLOW_NO_MOVE_MODELS=1` for test builds) and prints ms per
  decision. `tools/v11_bundle.py vendor <artifacts>` copies a step 3a run's `move_models/` and `deck_belief.json`
  into `agent/` (committed: ids and numbers only). Search time per game rises to a 240 s target, 420 s hard stop.
- 2026-12-17: v11 step 4 ([strategy](strategy/v11.md) 4.4, [record](../evals/2026-12-17_v11-step4-search.md)):
  `scripts/turn_search_smoke.sh` (Railway: card data) plays `tools/turn_search_dev` (v9's policy and deck with
  `agent/turn_search.py` on top, eval only) against `OPP` (`agents/v9`), seeded, `N` (10) matches at `SCALE`
  (0.3), every decision of ours logged to `logs/turn_search.jsonl`; `tools/turn_search_report.py` prints
  decisions and searches per game, ms per world and per leaf, branching share, changed moves and errors
  (`reports/artifacts/turn_search_report.txt`). `MOVE_MODELS_RUN=<run>` fetches step 3a's move models for the
  opponent's replies. Cost not yet measured: at full budget a game may search up to ~300 s, so 10 matches
  (~25 games) at scale 0.3 is roughly 20-40 minutes on 8 CPUs.
- 2026-12-17: v11 step 3b ([strategy](strategy/v11.md) 4.1, 4.2, 4.6): `scripts/chain_tables.sh` (Railway: Kaggle
  token, card data) rebuilds 600 top daily episodes of 2026-12-13..15 and the 200 of 2026-12-16 into replays under
  `/tmp/chain-replays` (outside `replays/`: not uploaded, no viewer pages), learns `agent/chain.py`'s tables with
  `tools/build_chain_tables.py` and scores the chain on 2026-12-16 (step 1's bar). Output
  `reports/artifacts/chain_tables.json` (numbers and card ids only; committed as `agent/chain_tables.json`, shipped
  with the agent) and `chain_eval.json`. Roughly 20-40 minutes on 8 CPUs (not yet measured).

- 2026-12-17: v11 step 3a ([strategy](strategy/v11.md) 4.3, 5): `tools/opponent_model.py` (Railway: Kaggle
  token, card table) downloads the newest `--days` daily datasets (the newest served one is the test day), builds
  the deck-belief catalogue and learned rates and trains a move model per field archetype on the other days, and
  scores them on the test day; report and weights in `reports/artifacts/` (`opponent_model.*`, `deck_belief.json`,
  `move_models/`), decisions in `logs/opponent_data/`, checkpointed after each pass. Runs only through the
  coordinator session. ~45-60 minutes on 8 CPUs with `--days 4`.
  `agents/move_pilot` plays those models as step 0's pilots (`scripts/field_check.sh PILOT=agents/move_pilot`,
  weights committed under `agents/move_pilot/move_models/` after the run; `MOVE_PILOT_SEARCH=1` adds search).
  Second recipe: `--days 15 --gen-seats 2000 --finetune ...` downloads 15 daily datasets (~0.7 GB each), scans
  ~27,000 episodes, trains generalists one at a time on all CPUs and fine-tunes per deck: roughly 1.5-2.5 hours on
  8 CPUs (not yet measured); `--probe-days` checks how far back the daily datasets download.
  The first such run (`3c030d26`) was killed at the 8 GB limit in pass 2; decisions now go to float16 shards in
  `logs/opponent_data/shards/` (uploaded with the run's logs) and the parent stays ~50 MB; `--pass-workers` caps
  the replay readers. All 79 listed daily datasets (back to 2026-09-29) still download.

- 2026-12-17: `railway/entrypoint.sh` runs `RUN_CMD` in its own process group (`setsid`), waits for it
  rather than for `tee`, and kills the group when it ends or the container is stopped. Run
  `20261217-071647_3c030d26-32ad-40` (v11 step 3a) was killed for memory at ~7.9 GB (the limit is 8 GB);
  its worker processes kept the output pipe open and the container idled, billed, for 3 hours.

- 2026-12-17: v11 step 1 ([record](../evals/2026-12-17_v11-step1-measure.md); owner: leaderboard data only,
  measure only the new model). `tools/daily_turns.py` (Railway, Kaggle token) rebuilds the newest daily
  datasets' top episodes as replays (`replays/daily-top`, both seats measured; `games_from_env(keep_input=True)`
  keeps `search_begin_input` if Kaggle's log has it). `tools/turn_metrics.py` (no engine) labels every turn of
  any replay folder: damage, knockouts, prizes over 2 turns, a judge value model's turn gain and calibration,
  non-prize endings and their risk flags, end-of-turn tags, an agent's own chain prediction. `tools/turn_regret.py`
  (engine) gives the gap to top players on daily games, or turn regret on an agent's games, plus simulated
  chain predictions. `run_matches.py --search-inputs` keeps positions in replays; an agent's `LAST_PREDICTION`
  is logged as `pred`; agents without `LAST_SEARCH` still get their search record (play unchanged).
  `scripts/turn_measure_daily.sh` (`DAYS`, `EPISODES`, `TOP_FRAC`, `JUDGE`, `REGRET_GAMES`): ~20-40 minutes on
  8 CPUs; `scripts/turn_measure.sh` does the same for the v11 agent's games once it exists.
  `daily_turns.py --date` pins the day measured; `turn_measure_daily.sh` defaults to `DATE=2026-12-16` (held out
  from step 3a's models), 200 episodes.
  `turn_regret.py --move-models <dir>` (and `MOVE_MODELS` in the script) plays both sides of every rollout with step
  3a's move models (`tools/move_policy.py`, each side its own deck's model); output `turn_metrics_daily-top-move.json`,
  the generic baseline `turn_metrics_daily-top.json`. `MOVE_MODELS_RUN=<run id>` fetches them from that run's bucket folder
  (`fetch_runs.py get <run> reports/artifacts/move_models`, into `runs/<run>/...`) and fails if `index.json` is missing.

- 2026-12-17: v11 step 0 redesigned (owner: only real leaderboard data, no old submissions):
  `scripts/calibrate.sh` and `tools/calibration_report.py` removed before any match finished (runs
  `972b2811`, `445f55f8`, the second stopped by step 1's run `31975f2c`). Step 0 now checks pilots
  against the real deck-vs-deck matchup matrix of the daily leaderboard games ([strategy](strategy/v11.md) §12).
  `meta_report.py --write-decks` writes the matrix (`matchups` in `meta.json`, `MATCHUP` lines);
  `scripts/field_check.sh` (Railway: Kaggle token, card data) plays every pair of the 8 field decks pilot vs
  pilot and `tools/field_check.py` compares with the real rates. 28 pairs × 10 matches with two search
  pilots at scale 0.3: roughly 45-90 minutes on 8 CPUs (not yet measured).

- 2026-12-17: **Runs checkpoint their outputs** (owner: a stopped run must keep its weights and
  outputs). While `RUN_CMD` runs, the entrypoint uploads new or changed files in `logs/` and `reports/`
  to `runs/<run id>/` every `CHECKPOINT_MIN` (10) minutes, and once more when the container gets
  SIGTERM (a new deployment replacing it). Run scripts call `scripts/checkpoint.sh` right after a step
  worth keeping: `deck_value_retrain.sh` after extraction and after training, `calibrate.sh` after each
  agent (with a partial report). Replays still go only at the end (thousands of files). A checkpoint
  prints `Artifact <name> (private link...)` for new artifacts; for any earlier or stopped run,
  `python railway/upload_results.py links <run id> [folder]` lists private links to what it banked.
  Found when the v9.3 run was stopped and its trained weights, held only in the container, were lost.

- 2026-12-17: v11 step 0 ([strategy](strategy/v11.md) §12): `tools/meta_report.py --write-decks decks/meta`
  writes the top archetypes' most common lists (`--decks-k`, `--min-share`) and `meta.json` (field share,
  weights). `scripts/calibrate.sh` (Railway: Kaggle token, card data) builds the field, pulls our
  leaderboard scores (`kaggle competitions submissions --csv`), plays every submission's frozen folder
  against each field deck (search pilot, seeded, `N`=12 per deck, scale 0.3) and ends with
  `tools/calibration_report.py`: field score per agent, Spearman vs the leaderboard, group check
  (sub-v7/v8 vs sub-v9/v9.1); report in `reports/artifacts/calibration.*`. Not yet run; 11 agents × 8
  decks × 12 matches is ~1,000 search games, roughly 1-2 hours on 8 CPUs.

- 2026-12-16: v9.3 ([strategy](strategy/v9.3.md)): `scripts/deck_value_retrain.sh` takes `BASE`
  (agent whose value weights are replaced; default `agents/v9`), `OPPS` (agents the candidate plays,
  `N` paired matches each), `REF` (a reference pair on the same seeds) and `REPORT_ANCHORS`, and
  copies the card table into every agent with a value model. `extract_value_features.py --anchors`
  takes groups separated by `|` (a seat is kept if its deck holds any group) and prints samples per
  group; `train_value_model.py --report-anchors` adds held-out metrics per deck. v9.3's run
  (8 days, all episodes, 8,000 bucket games, three 400-match A/Bs at scale 0.3) takes ~4 hours on 8 CPUs.

- 2026-12-16: sub-v9.2 (v9.1 without search, `4c5d054`, `SRC=agents/v9_2`) submitted from Railway (run
  `20261216-192253_c9fdbc69-f0c3-49`), ref 59979772, gated by stage 3 (20 matches vs `first`, 10 vs `random`;
  no leaf check: nothing to score without search). Without search a stage 3 match takes about a second.

- 2026-12-16: sub-v9.1 (v9 + deck-specific value model, `be48da1`, packed with `SRC=agents/v9_1`) submitted
  from Railway (run `20261216-184248_5d5ced83-701c-49`), ref 59979005, gated by stage 3 and `tools/leaf_check.py`
  in the same `RUN_CMD` (`export SRC=... SEARCH_SMOKE_LOG=logs/kenv.jsonl && build && check first && check random
  && leaf_check && submit`).

- 2026-12-16: `scripts/build_submission.sh` takes `SRC=agents/<folder>` to pack a frozen folder instead of
  `agent/` (v9.1 ships from `agents/v9_1` while v10's work sits in `agent/`); the card table built into
  `agent/` is copied in. `tools/leaf_check.py logs/kenv.jsonl` is sub-v8's Kaggle-env leaf check as a
  tool (exit 1 on 0 model leaves or any leaf error), run after stage 3 with `SEARCH_SMOKE_LOG=logs/kenv.jsonl`.

- 2026-12-16: `scripts/deck_value_retrain.sh` (Railway: Kaggle token, bucket keys, card data) retrains the
  search's leaf value model on our deck's positions only: `extract_value_features.py --anchors 96,756` keeps
  only seats whose deck holds every anchor card, `train_value_model.py --baseline agents/v9/value_weights.npz`
  scores the shipped model on the same held-out states, then a paired seeded A/B (v9 + new weights vs
  `agents/v9`, `SEARCH_BUDGET_SCALE=0.3`) and 100 matches vs `first`. Weights come back as an artifact link.
  Cost: extraction up to 90 minutes (7 daily datasets), training minutes, A/B ~20-30 minutes on 8 CPUs.

- 2026-12-16: `tools/compare_top_players.py --agent agents/v9 --days 1 --ours replays/<run>` (Railway: Kaggle token,
  card data): the model's pick vs top players' moves on held-out daily-dataset games with our deck (by
  context, and at the main step as "they did X, we would do Y"), and on our own games the search's overrides;
  report with card names to `reports/artifacts/compare_top_players.md` (private link, never committed).

- 2026-12-16: sub-v9 (v9: learned policy prior + v8 search, Ogerpon / Kangaskhan deck, `44beee6`, PR #25)
  submitted from Railway with the stage 3 gate in the same `RUN_CMD` (run `20261216-150817_bd62b14f-01e0-41`),
  ref 59971994. The command lacked sub-v8's Kaggle-env leaf check; v10's submit adds it back.

- 2026-12-16: v10 ([strategy](strategy/v10.md), [record](../evals/2026-12-16_v10-build.md)): `tools/run_matches.py`
  gives each agent its own copies of its helper modules (`sys.modules` had handed the second agent the
  first one's `policy_features`, `search_core`...; no effect so far, v8 and v9 ship identical helpers).
  `train_deck_policy.py` also trains a pick-count model (`--count-hidden`, `c_*` arrays in the same
  weights file) on Mode A's multi-card answers and reports count accuracy. `agents/v9` freezes sub-v9.

- 2026-12-16: `train_deck_policy.py` Mode A also learns multi-card picks (discards, bench, search
  targets) and reports them apart as exact sets, with a second offline gate; a multi-card record keeps
  `picks` and the fallback's `base_picks`. Run cost unchanged apart from epochs (~2 min each).

- 2026-12-16: v9 deck switch (owner): `agent/` plays the Ogerpon / Kangaskhan toolbox with no card rules
  (policy + search + `search_core.generic_choice`); v6's rules run only in `agents/v8`, and the v1-v7
  saved-position tests load it. `scripts/rule_buildup.sh` now defaults to
  `AGENT=agents/v8` (its v3-v6 switches). `train_deck_policy.py` Mode A keeps float32 features per decision (`.pkl.gz` in
  `logs/policy_data/`) and takes `--keep-frac`; a run of `agents/v8` still needs the card table copied in.

- 2026-12-16: `tools/meta_report.py` (Railway: Kaggle token, card data): win rate per deck archetype
  (main attacker) over the newest `--days` daily playground datasets, overall and in each day's top
  half, with each archetype's most common list (`DECK` lines) and top teams; report in
  `reports/artifacts/meta_report.*` (private links; holds card names, never committed as is).
  `train_deck_policy.py` Mode A now matches decks on anchor cards (`--anchors`, default our evolved
  2+-prize attacker line), not on the whole list (owner: "the complete deck will never match").

- 2026-12-16: v9 steps 1–3 ([strategy](strategy/v9.md), [record](../evals/2026-12-16_v9-build.md)):
  `tools/run_matches.py` adds the agent's `LAST_SEARCH` (candidates, mean leaf scores, v6's move) to
  each searched decision line as `search`. New `tools/train_deck_policy.py` (Railway: Kaggle token
  for Mode A, card table): `--kaggle-days` reads whole daily zips (as `extract_value_features.py
  --whole-day`) and keeps seats playing our deck; `--selfplay-per-deck N` plays `agent/` against every
  tuning pool deck (search pilot, `SEARCH_BUDGET_SCALE=--scale`, `--replays all`); decisions go to
  `logs/policy_data/*.jsonl.gz`, weights and report to `reports/artifacts/policy_*` (private links).
  `scripts/build_submission.sh` fails without `agent/policy_weights.npz` (`ALLOW_NO_POLICY=1` for test
  builds) and builds the card table when it is there. `agents/v8` freezes sub-v8; a run of it needs
  the card table copied in (`cp agent/card_table.json agents/v8/`), or it silently plays v7's heuristic.
  Cost: Mode A ~20 GB download and ~1-2 minutes of parsing per day on 8 CPUs; Mode B at scale 0.3
  roughly 20-25 s per game, so 21 decks × 20 matches (~1,000 games) ≈ 45 minutes on 8 CPUs per round.
  Self-play runs several decks side by side (each `run_matches` call gets min(matches, CPUs)
  workers), after the first smoke run kept 6 of 8 CPUs idle with 2 matches per deck.

- 2026-12-16: `tools/ladder_health.py` checks a submission's leaderboard episodes for errors we might
  miss (statuses, Kaggle error fields, time left, odd results, agent log lines), §6.5.

- 2026-12-15: sub-v8 (v8: learned value model at v7's search leaves, `main` `e3782f4`, PR #23)
  submitted from Railway with the stage 3 gate in the same `RUN_CMD` (run
  `20261215-232345_c89ae009-e67e-42`), ref 59939638, on the owner's call without the ship gate. The
  submit command now also checks the model scored leaves inside Kaggle's environment (search log
  `SEARCH_SMOKE_LOG=logs/kenv.jsonl`, exit 1 on 0 leaves or any leaf error), since a missing numpy
  or card table would silently fall back to v7's heuristic.

- 2026-12-15: v8 step 3: `agent/value_weights.npz` (base+g1+g4) is committed, so every run of
  `agent/` must build `agent/card_table.json` first (`python tools/build_card_table.py && ...`),
  or the agent silently falls back to v7's heuristic. Search records gain `leaf` (model leaves, ms,
  errors) and, in log runs, `means_h`/`chosen_h` (v7's heuristic on the same leaves);
  `search_smoke_report.py` summarizes them ([record](../evals/2026-12-15_v8-step3.md)).
  `tools/value_scale_report.py <search log>` compares the two scorers' score gaps (needs only the
  log; on Railway, `fetch_runs.py get <run> logs` first).

- 2026-12-15: `extract_value_features.py --whole-day` downloads each daily episode dataset in one
  request (kept zipped in the temp dir, replays read from it, at most two days on disk) instead of
  one request per episode, waiting 1-15 minutes on a 429. The first extraction hit Kaggle's rate
  limit after ~850 per-file downloads; the run container has ~2 TB free. Baseline recorded in
  [evals](../evals/2026-12-15_v8-step2-baseline.md).

- 2026-12-15: `extract_value_features.py` prints error kinds with each progress line and stops
  Kaggle downloads after `--kaggle-breaker` (25) failures in a row, retrying one in 100; the first
  extraction lost most Kaggle downloads after ~850 (likely throttling, see lessons learned).

- 2026-12-15: v8 step 2, feature groups (owner's plan: one re-extraction, one ablation pass):
  `extract_value_features.py` also writes `<name>_boards.jsonl.gz`, one compact board per row
  (`value_features.compact`: only what the features read; the opponent's hand as a count), so new
  features never need a re-download. `build_card_table.py` adds type, weakness, resistance, typed
  attack costs and effect flags (numbers only; `agent/card_table.json` stays git-ignored and is
  built on Railway). `train_value_model.py --ablation` computes groups g1 (typed energy, KO
  reach), g2 (hand by kind, tools, abilities, stadium) and g3 (Pokémon-id counts) from the boards
  and keeps each only if held-out MLP AUC rises by `--min-gain` (0.002); the weights file records
  its groups and vocabulary. Owner's addition: g4, deck archetypes. Each board also carries both
  players' 60-card decks from the replay (training only); the trainer clusters the training split's
  real decks into as many archetypes as are played (each by >= 0.3% of decks, cap 48; the log
  prints the count and coverage) and g4 counts each side's *shown* cards (in play, tools,
  discard) that match each archetype's core cards, so the hidden deck is never a feature. The
  ablation's last step tries g3, g4 and g3+g4 and keeps the best if it clears the bar; the weights
  file stores the archetype signatures (`arch`).
- 2026-12-15: v8 step 3 wiring: `search_core.evaluate` scores non-terminal leaves with the learned
  value when `agent/value_weights.npz` and `agent/card_table.json` are both present (else v7's six
  terms, now `heuristic()`); `AGENT_OFF=value_model` switches it off for A/Bs.
  `scripts/build_submission.sh` builds the card table into the archive whenever weights are
  shipped, and fails without it, so it must run where `data/` is (Railway).

- 2026-12-15: v8 step 2 tooling: the run image installs scikit-learn (`requirements.txt`; training
  only, the submission stays numpy). `tools/train_value_model.py` trains the value model on an
  extracted `.npz` (fetched with `fetch_runs.py get <run> logs`) and writes
  `reports/artifacts/value_weights.npz` + a report. `upload_results.py` now prints a private
  link for every file in `reports/artifacts/` (`Artifact <name> (private link, valid 7 days)`),
  so the session downloads weights exactly and commits them (logs reorder lines).

- 2026-12-15: v8 step 1: `tools/extract_value_features.py` (Railway: Kaggle token, bucket keys,
  `agent/card_table.json`) streams Kaggle's daily playground episodes (top `avg_score`) and
  bucket replays one file at a time (never stored, 8 processes), and writes the value model's
  training set to `logs/value_data/<name>.npz` + `.json`, uploaded with the run. Bucket folders
  saved as losses-only are detected and dropped. About 30–60 minutes for 3,000 episodes.

- 2026-12-15: v8 step 1: `tools/build_card_table.py` (Railway, needs `data/`) writes the derived
  numbers-only card table `agent/card_table.json` (git-ignored; owner's audit decision, §4 data
  rules unchanged: no names or text). `--report` prints how the CSV columns parsed.

- 2026-12-15: v8 step 1 ([strategy](strategy/v8.md)): `tools/value_data_probe.py` (Railway: Kaggle
  token, card data, bucket keys) checks the training data for the value model: Kaggle's daily
  episode datasets (manifest, one replay, downloaded to a temp folder and deleted), our own
  episode counts, replays already in the bucket (keys only), card CSV columns. Read-only.
  `agents/v7` freezes sub-v7.

- 2026-12-15: sub-v7 (v7: v6 rules + 2-ply search, commit `46ec9f2`, PR #21) submitted from Railway
  with the stage 3 gate in the same `RUN_CMD` (run `20261215-153640_ac0e1a0e-851f-4e`), ref 59926371,
  on the owner's go-ahead without the full-budget A/B gate. With search on, the stage 3 gate takes
  ~9 minutes for 4+4 matches (one process, ~12–14 s per game).

- 2026-12-15: v7 step 4 ([record](../evals/2026-12-15_v7-step4.md)): a full-budget v7 game now
  plans ~70–76 s of search, so a full-budget A/B of 400 matches takes ~2–3 hours on 8 CPUs
  (§7); search records also log `round_reset` resets, walls and the candidate options.
  `tools/search_diagnostics.py replays/<run> <search log>` (Railway: needs card data) prints
  per-turn decision counts, the 2-ply check and sample overrides. PR #20 (step 3) merged.
  `fetch_runs.py get <run> [subfolders...]` retries each file and can fetch only some folders.

- 2026-12-15: v7 step 3 ([record](../evals/2026-12-15_v7-step3.md)): the agent searches at
  high-leverage picks and ships `agent/deck_prior.json` (21 real pool decks, held-out ones
  excluded), built by `tools/build_deck_prior.py` (`--check` in CI). `search_smoke_report.py`
  also summarizes per-search records. A full-budget game can now use up to ~120 s of search
  (400 s hard stop): run search evals with a small `SEARCH_BUDGET_SCALE` (§7).

- 2026-12-15: v7 step 2 ([record](../evals/2026-12-15_v7-step2.md)): `scripts/ladder.sh` with
  `PILOT=search` also copies `agent/search_core.py` into each pilot folder (the pilot's rollouts
  use its generic policy; `SEARCH_ROLLOUT_POLICY=first` for the old ones). `run_matches.py` adds
  `current.round` (1, 2, 3) to observations, as Kaggle does. `search_smoke_report.py` counts
  step 2's checks. PR #18 (seeded engine) merged. After run `20261215-075846_8444104c-ad94-4f`:
  `run_matches.py` always sets `current.round` (it used `setdefault`, which an engine-sent value
  would block) and logs the engine's own value as `engine_round` in each replay's start line.

- 2026-12-15: Seeded local engine for paired evals (v7 step 1): `tools/engine_seed/rd_shim.c`
  (a `std::random_device` replacement, built by `scripts/build_engine.sh`; the run image now
  installs `gcc libc6-dev`), `tools/seeded_engine.py` (gate, self-check, paired stats),
  `run_matches.py --engine-seed`. Test-only `SEARCH_BUDGET_SCALE` in `agent/search_core.py`
  scales search budgets for fast A/Bs. Engine facts behind it (source read on Railway):
  `ApiBattleStart` takes no seed and sets `deviceRand = true`; searches use the agent-side
  engine state (`AgentStart`), not the battle's. Validated in run
  `20261215-062553_5f9bc79c-3939-4d` ([record](../evals/2026-12-15_seeded-engine.md)): v6 vs v5
  seeded twice gave the same 1258–742, and `agent/` (v6 + searches) the same again.

- 2026-12-15: v7 step 0 ([strategy](strategy/v7.md), [record](../evals/2026-12-15_v7-smoke.md)):
  `agent/search_core.py` probes the forward model after v6's move and, when `SEARCH_SMOKE_LOG`
  is set (Railway/local only), writes one JSON line per probe; `tools/search_smoke_report.py`
  summarizes errors, ms per search, libcg copies loaded and match memory.
  `tools/kaggle_env_match.py` now prints and records our charged time per game (mean, max)
  and the slowest move (`game_s_mean`, `game_s_max`, `move_ms_max`), for v7's 300 s gate.
  `agents/v6` freezes sub-v6.

- 2026-12-15: sub-v6 (v6, `main` `02fd536`, PR #16) submitted from Railway with the stage 3 gate in
  the same `RUN_CMD` (run `20261215-043946_dda57311-b2b3-4f`), ref 59901904, §8.

- 2026-12-15: `scripts/rule_buildup.sh` lists v6's switches (`seen_wall`, `keep_nonex`,
  `recycler_type`, `attack_lock`); `agents/v5` freezes sub-v5 as an A/B baseline (`OPP=agents/v5`).

- 2026-12-14: sub-v5 (v5, `main` `2992ddf`) submitted from Railway with the stage 3 gate in the
  same `RUN_CMD` (run `20261214-214143_b4d28df3-470e-45`), ref 59888393, §8.

- 2026-12-14: `scripts/rule_buildup.sh` takes `SET` (switch only these rules, keep every other
  rule on: a new version's fixes on top of the last one) and lists v5's switches
  (`xboot_type`, `paid_retreat`, `low_deck`, `crustle_keep`). New `tools/probe_select.py`
  prints the raw selection of a decision context from replays (used to find X-Boot's
  `contextCard`). `agents/v4` freezes sub-v4 as an A/B baseline.

- 2026-12-14: `.claude/settings.json` allows, without a prompt (owner's request): the Railway
  tools for runs (`set-variables`, `redeploy`, `get-logs`, `list-deployments`,
  `get-service-config`, `get-bill`) and `git push -u origin claude/*`. Deleting or changing
  Railway infrastructure still asks. A submission is a `redeploy`, so "submit only with the
  owner's go-ahead" is now kept by the session, not by a prompt. sub-v4 submitted (ref 59885345).

- 2026-12-14: Eval-system check (owner's request, run `20261214-191902_297dc428-4fd0-42`): v4.1
  vs itself 50.0%, vs a copy in another folder 50.8%, `first` vs `first` 50.3%, Kaggle's env
  96.0% vs `first` (local 97.1%); 0 errors. `scripts/rule_buildup.sh` lists v4.1's switches
  (`engine_first`, `priority_fix`, `active_first`, `drilling`).

- 2026-12-14: `scripts/rule_buildup.sh` lists v4's switches (`excadrill`, `psychic_ko`); the four
  rules v4 dropped are gone from it. `agents/sub_v3` freezes sub-v3 as an A/B baseline.

- 2026-12-14: sub-v3 (v3 + `mega_pivot`, commit `469f4cc`) submitted from Railway with the
  stage 3 gate (run `20261214-164751_e2a9e7ac-2cc4-42`), §8.

- 2026-12-14: Gemini analyst + manager (§6.6): `strategy_review.py` takes `--docs`, `--label`,
  `--timeout`; new `tools/manager_review.py` (Hydrogen) validates the Flash analysts' records
  and our docs, spot-checks cited games, and ranks next steps.

- 2026-12-14: sub-v2 submitted from Railway with stage 3 as a gate in the same command
  (`build && check first && check random && submit`), §8. Status rows brought up to date.

- 2026-12-14: `tools/kaggle_env_match.py --fail-on-error` exits 1 when our agent errs, so
  stage 3 can gate a submit in the same `RUN_CMD` (`check && check && submit`).

- 2026-12-14: `scripts/ladder.sh` takes `PILOT=search` (pool decks played by
  `agents/search_pilot` through the forward model) and `SET=real`, and ends with
  `tools/ladder_calibration.py` (ladder vs v2's real Kaggle result per deck, `kaggle_v2` in
  `pool.json`). `run_matches.py` also records player B's time and fallbacks.

- 2026-12-14: `tools/search_probe.py` probes the engine's forward model on Railway for a
  deck-agnostic search pilot (§6.8, §8). Gemini records are copied from private links,
  not from the log (§6.6).

- 2026-12-14: Pool committed (23 real + 6 Gemini decks, 2 held out). `upload_results.py`
  prints a private link to each Gemini record after upload, and `gemini-links <run id>`
  lists them for an older run (logs reorder lines, so records are copied from the links).

- 2026-12-14: Every Gemini answer is recorded (`tools/gemini_record.py`: log block, card-text
  quotes removed) and committed to `docs/gemini/` by the session; `RUN_ID` is exported
  to `RUN_CMD` by the entrypoint.

- 2026-12-14: Opponent pool and first ladder (§5, §6.8): real leaderboard decks from
  replays, Gemini-projected decks checked by code and the engine, a first-option pilot,
  `scripts/ladder.sh`. Gemini now also builds decks (§2).

- 2026-12-14: `scripts/rule_buildup.sh` fixed: it stopped before the last rule under
  `set -e`; it also takes `AGENT` (another folder, e.g. the v3 deck).
- 2026-12-14: `scripts/rule_buildup.sh`: plays v3 with all switchable rules off, each
  rule on by itself, then all on, against `agents/v2` (§6.2).

- 2026-12-14: `tools/strategy_review.py`: a Gemini strategy reviewer runs at the end of a
  Railway run, reads lost games and proposes rule changes (§6.6). New secret
  `GEMINI_API_KEY` on `eval-runs` (§4).

- 2026-12-14: `tools/kaggle_episodes.py` downloads a submission's leaderboard episodes
  (Kaggle CLI `competitions episodes/replay/logs`) on Railway and rebuilds them as
  replays for the viewer; see §6.5. First used on sub-v1 (ref 59849224) after its score
  fell from 600 to 485.

- 2026-12-14: First Kaggle submission, from Railway (run `20261214-060448_728c5bdc-e554-43`,
  ref 59849224, `main` commit `571991b`, agent v2). Logged in `evals/submissions.md`. The
  cloud session can't push git tags (proxy and API refuse), so `sub-vN` tags are the
  owner's to add.

- 2026-12-14: `tools/check_docs.py` added: CI fails a PR whose change skips its doc
  (deck -> docs/deck.md, runs/infra -> this file, agent -> evals/), and a Claude Code
  Stop hook asks the session to fix it before finishing. New sessions start from `main`,
  which had none of these docs; PR #1 and the v1 branch were merged so they do.

- 2026-12-14: Stage 3 passed on Railway for v1 (run `20261214-045537_c053b0b3-63b0-4e`):
  195–5 vs `first` (97.5% ± 2.2%; local runner 95.8% ± 1.8%), 200–0 vs `random`, 0 errors.
  `kaggle_env_match.py` now records replays rebuilt from Kaggle's step log.

- 2026-12-14: Stage 3 moved to Railway: the run image installs Kaggle's `cabt` environment
  (`kaggle-environments` 1.33.3, no extra dependencies) and `rsync` for
  `build_submission.sh`. `redeploy` with `commitSha` builds commits from any branch of the
  repo (v1 runs used `claude/admiring-hawking-q1hfck`). `tools/probe.py` prints the
  observation format from real games; `agents/v0` keeps v0 as a baseline opponent.

- 2026-12-14: Replay viewer ran on real games (run `20261214-035019`, 222 pages). Long mistake
  tags overflowed a phone screen and hid the step controls; fixed by wrapping them.
- 2026-12-14: Replay viewer: every game gets a phone page (decks, result, step-through), linked
  from a private index printed by each run. Replays now record both decks. The cloud
  session's environment allows the bucket hosts so Claude can open the pages.
- 2026-12-14: Second Railway run passed end to end on `51172c7`: stored data reused,
  bucket check OK, 200 matches vs `first` 21–179 (10.5% ± 4.2%; first run 6.5%, pooled
  8.5%, in line with the laptop's 7–8%), 0 errors, 0 fallbacks, 1.6 s on 8 CPUs, 370
  files uploaded in 9 s. Runs start with `redeploy` + `commitSha`.
- 2026-12-14: First Railway run: build, data download, real engine and 200 matches worked
  (13–187 vs `first`, 1.6 s on 8 CPUs); the upload hung. Added a bucket check before
  the run, short timeouts, parallel upload and a time limit.
- 2026-12-14: Added docs/lessons-learned.md alongside this file; both load in every session.
- 2026-12-14: Imported into CLAUDE.md and listed by the session-start hook, so every
  session loads it.
- 2026-12-14: Competition data kept on the `kaggle-data` volume and downloaded once;
  `REFRESH_DATA=1` forces a fresh download.
- 2026-12-14: First version. Parallel runner, Linux engine setup, Railway run image,
  bucket upload/fetch, Railway project created. Not yet run on Railway.
