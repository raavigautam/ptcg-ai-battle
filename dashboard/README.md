# Personal Trainer Desk

One authenticated owner, phone or desktop. Browse private Railway artifacts,
select a run, inspect a replay flag, compare the recorded action to its legal
options and save a preferred line for later evaluation. Keep agent behavior,
submission and training independent of feedback. Show coverage gaps explicitly.

Use a separate Railway service built from dashboard/Dockerfile, manual deployments,
HTTPS only. Set DASH_PASSWORD to a long random password (at least 6 characters, preferably longer)
and share only the eval-results S3 variables from eval-runs. Login as trainer.
No Kaggle credentials. The service reads runs/ and reads/writes experiments/battery-v1/ and reviews/v1/
in that bucket. Use prefix-scoped permissions where available. Keep the bucket
private. Saved reviews overwrite by decision. Export /feedback.json privately.
Open /runs to refresh the run list. Replays must include games.json and game pages.
The app extracts embedded JSON and never serves bucket HTML. Browser sign-out
requires clearing HTTP Basic credentials or closing a private session.
Five failed logins in 60 seconds temporarily pause access for all clients on the single worker. Restarting clears this counter.

## Experiments

Open /experiments to run a playbook check on either the 113 matched games
or the 127 pilot games. Refreshing and closing the browser do not cancel
the work. Reopening a metric links to the first occurrence in a game.
A skipped option is counted only when that card's action was offered and
never used that turn. Confirm resource availability in the replay. An
ability selection does not establish its effect resolved. The deck's
matchup notes against other opponents cannot be checked from these games.
The worker writes experiment progress and results under experiments/battery-v1/
and never launches training, deploys services or submits to Kaggle.
