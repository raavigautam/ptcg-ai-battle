# Trainer Desk

Open the private HTML file in a current browser. It contains replay data.
Keep it and exported notes private. No server, third-party scripts or network
access are needed. If a chat preview disables scripts, download and open the
HTML in a browser.

- Start in Scorecard to compare public match rates and open a group of games.
  The calculation assumes a complete best-of-three replay set with decisive matches.
- In Review desk, filter by version, signal, result, episode or opponent.
  A signal is an invitation to review. Check the same signal in wins.
  Selecting a sibling game scopes the queue to that match.
- Select a turn to open its first flagged decision or first step. Arrow keys
  step through recorded actions. The board is shown before the decision.
  The prize panel counts changes from that step to the next turn boundary
  and then through the following turn. Setup and terminal states may lack data.
- The tree shows engine options and the recorded pick. Option numbers start at
  one. Some replay descriptions are identical or show only an attack ID.
  Search rankings, simulation results and the agent's rationale are unavailable.
  Mark preferred options and describe subsequent plays in the note. Picks are
  annotations on a single decision and are not validated as a legal combination.
- Save reviews and export JSON from My notes. Storage belongs to this browser
  and can vary by file location. Export before moving or replacing the HTML.
  Exported option indices and playedIndices are zero-based. Step and game
  numbers are one-based. The stem retains the original zero-based game ID.

## Rebuilding privately

From the repo root run `python tools/review/build.py /path/to/run` on a private
copy of a complete Railway run. It needs reports/*_kaggle-ladder-*/games.json,
the matching games/*.html pages and logs/kaggle_episodes/<submission>/episodes.jsonl.
Use one run with one folder per submission. The version map in desk.html targets
60086775, 60076607 and 60057220. Only public episodes are included. The output
defaults to git-ignored reports/review.html. The builder drops the other
player's hand cards. Avoid committing generated files or private links.

The Dec 19 snapshot was assembled from the embedded game data in Railway's
report pages and public episode IDs in its console output. See the
[scorecard](../../docs/strategy/v11-review.md) for the run and denominators.

## Railway audit

The [Dec 19 audit](../../evals/error_analysis/2026-12-19_sub-v11.3-audit.md)
records the run ID, commands, denominators and exact review positions.
For future Railway analysis use `python tools/review/audit.py /path/to/run`
with the same private inputs as the desk. Use `--out logs/v11-audit.jsonl`
to retain one observation per public game. Keep individual records private.
The printed comparisons assume complete decisive matches. A deck can appear
in several named cohorts. Attack counts refer to selections, regardless of damage.
