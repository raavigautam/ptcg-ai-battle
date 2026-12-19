# Heavy eval runs on Railway

Long runs (SPRT, ladder) run as a run-once job on Railway, billed only while it runs.

## What's set up

Railway project `ptcg-ai-battle`, environment `production`:

| Resource       | What it is                                                            |
|----------------|-----------------------------------------------------------------------|
| `eval-runs`    | Service built from `railway/Dockerfile` (repo root as build context)  |
| `eval-results` | Storage bucket (S3-compatible) holding each run's logs and replays    |
| `kaggle-data`  | 1 GB volume mounted at `/app/data` on `eval-runs`: competition data, downloaded once |

`eval-runs` settings:
- Restart policy **Never**: when the run ends the container stops and billing stops.
- Watch pattern `__no_auto_deploy__`: pushes to the branch don't start runs. A run starts
  only on an explicit deploy or redeploy.
- No public domain, no healthcheck.

`eval-runs` variables:

| Variable          | Value                                                         |
|-------------------|---------------------------------------------------------------|
| `RUN_CMD`         | The command to run, e.g. `python tools/run_matches.py agent first -n 2000 --workers 0` |
| `KAGGLE_API_TOKEN` | Kaggle API token (or `KAGGLE_USERNAME` + `KAGGLE_KEY`). Set in the Railway dashboard, sealed. Never in git or chat. |
| `REFRESH_DATA`    | Set to `1` for one run after Kaggle updates the data, then delete it |
| `S3_*`            | References to the `eval-results` bucket's own variables       |

## What a run does (`railway/entrypoint.sh`)

1. Uses the competition data on the `kaggle-data` volume. The first time, or with
   `REFRESH_DATA=1`, it downloads it from Kaggle (`scripts/download_data.sh`) and notes
   the time in `data/.downloaded_at`. Credentials are checked for presence only, never
   printed. The data is never in the image or the bucket.
2. Sets up the engine (`scripts/build_engine.sh` copies the official Linux `libcg.so` and
   compiles the engine seed shim for `run_matches.py --engine-seed`, local evals only).
3. Runs `RUN_CMD`, saving its output to `logs/console.log`.
4. Uploads `logs/` and `replays/` to `runs/<UTC time>_<deployment id>/` in the bucket.
5. Exits with `RUN_CMD`'s exit code (or 1 if the upload failed).

## Starting a run

From a Claude session with the Railway connector: ask for the run. Claude sets `RUN_CMD`
and redeploys `eval-runs`, then follows the logs. From the Railway app: edit `RUN_CMD`
in the service's Variables and press Deploy.

Use `--workers 0` so every vCPU the service is given is used. Raise the service's
vCPU limit for big runs; cost scales with vCPU × minutes.

## Viewing games

Each run's log ends with `Replay viewer (private link, valid 7 days): <url>`: every game
the run saved (use `--replays all` for wins too), each with both decks and a step-through.
The link works without a login, so share it only with people allowed to see the
competition data.

## Getting results back

```bash
export S3_ENDPOINT=... S3_BUCKET=... S3_ACCESS_KEY_ID=... S3_SECRET_ACCESS_KEY=...   # bucket's Credentials tab
python tools/fetch_runs.py list
python tools/fetch_runs.py get <run_id>            # -> runs/<run_id>/ (git-ignored)
python tools/analyze_losses.py runs/<run_id>/replays/<run>
```

## Reading a completed run

Read `runs/<RUN_ID>/logs/summary.md` first. Match jobs use runs.jsonl and saved
replay indexes. Battery coverage scans use battery-audit.json. Other jobs get
status and runtime only. Per-run metrics.json preserves match rows and replay
flag counts. Check the final upload status separately. Interrupted checkpoints
can lack reports, especially before the command starts. The viewer's saved
loss buttons open a filtered game list. Choose a game to inspect the decision.
