# Gemini outputs

Every answer Gemini gives this project is kept here, one file per call, so no session
loses its context. Newest last by file name (`<date>_<time>_<kind>_<model>.md`).

| Kind | Tool | What it is |
|---|---|---|
| `strategy-review` | `tools/strategy_review.py` | Loss causes from lost games and proposed rule changes |
| `opponent-builder` | `tools/opponent_builder.py` | Proposed opponent decks, each with the code/engine verdict |
| `strategy-review-<label>` | `tools/strategy_review.py --label` | Analyst (Flash) review that also checks our documented findings |
| `manager-review` | `tools/manager_review.py` | Manager (Hydrogen): verdict on each analyst and doc finding, next steps, owner decisions |

**How a record gets here.** The tools run on Railway (they need the card data and the
Gemini key) and can't push to git. Each prints its record in the run log between
`===== GEMINI RECORD docs/gemini/<name>.md =====` and `===== END GEMINI RECORD =====`
(also saved to `reports/gemini/` in the bucket). **The Claude session that started the
run copies each block into this folder and commits it in the same session**, before
acting on it, and links it from the record that uses it (`evals/...`).

**Card text stays out.** The card list is licensed. `tools/gemini_record.py` replaces any
card-text sentence Gemini quotes word for word with `[card text omitted: <card>]`. Card
names and paraphrased effects are fine, as elsewhere in the docs.

**Advice, not truth.** Gemini can be confidently wrong. Each claim is checked against the
games and the card text before it becomes a rule, a test or a pool deck, and every rule
still passes the eval stages. Where a record was checked, the record that used it says
what held up (e.g. the reviews below vs the hand-read analysis).

## Index

| File | Kind | Model | Used in |
|---|---|---|---|
| [2026-12-14_074406_strategy-review_gemini-flash-latest.md](2026-12-14_074406_strategy-review_gemini-flash-latest.md) | Strategy review of sub-v1's leaderboard losses (backfilled from run `20261214-064354_afc400ca-0bbc-4e`) | gemini-flash-latest | [v3](../../evals/2026-12-14_v3-run.md) |
| [2026-12-14_074406_strategy-review_gemini-4-hydrogen.md](2026-12-14_074406_strategy-review_gemini-4-hydrogen.md) | Strategy review of sub-v1's leaderboard losses (backfilled from run `20261214-064906_271816bb-f852-4e`) | gemini-4-hydrogen | [v3](../../evals/2026-12-14_v3-run.md) |
| [2026-12-14_074707_opponent-builder_gemini-flash-latest.md](2026-12-14_074707_opponent-builder_gemini-flash-latest.md) | Opponent builder: 6 projected decks, all added to `decks/pool/` | gemini-flash-latest | [v3 ladder](../../evals/2026-12-14_v3-run.md) |
| [2026-12-14_133212_strategy-review-sub-v2_gemini-flash-latest.md](2026-12-14_133212_strategy-review-sub-v2_gemini-flash-latest.md) | Analyst: 30 sub-v2 ladder losses, checks the ladder-check doc | gemini-flash-latest | [ladder check](../../evals/error_analysis/2026-12-14_sub-v1-v2-ladder-check.md) |
| [2026-12-14_133939_strategy-review-sub-v1_gemini-flash-latest.md](2026-12-14_133939_strategy-review-sub-v1_gemini-flash-latest.md) | Analyst: 30 sub-v1 ladder losses, checks the ladder-check doc | gemini-flash-latest | [ladder check](../../evals/error_analysis/2026-12-14_sub-v1-v2-ladder-check.md) |
| [2026-12-14_134831_manager-review_gemini-4-hydrogen.md](2026-12-14_134831_manager-review_gemini-4-hydrogen.md) | Manager: verdicts on both analyst records and our doc, next steps, owner decisions | gemini-4-hydrogen | [ladder check](../../evals/error_analysis/2026-12-14_sub-v1-v2-ladder-check.md) |
| [../strategy/v4.md](../strategy/v4.md) | v4 strategy and deck spec, from the review doc "PTCG AI Battle agent: versions, rules and decks" (brought back by the owner; kept as v4's strategy doc) | Gemini (owner's session) | [v4 strategy](../strategy/v4.md) |
