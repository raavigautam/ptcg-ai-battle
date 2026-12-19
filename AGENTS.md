# Working with Railway

Follow CLAUDE.md and docs/architecture.md for repository rules and evaluation gates.
Use Codex for code, research, lightweight tests and interpreting summaries. Run
replay processing, simulation, scoring and statistical analysis on Railway.

- Start with the relevant evals/README.md entry. Reuse completed runs by ID.
- For new analysis jobs, write a short logs/summary.md alongside private detailed
  artifacts. Include the run ID, code revision, data window, exclusions, baseline,
  sample sizes, metrics, uncertainty, runtime, decision and evidence paths.
  Mark incomplete jobs explicitly. Keep the summary under 500 words.
- Read the summary through Railway MCP at runs/<run-id>/logs/summary.md.
  For older runs use the existing aggregate report. Inspect targeted logs only
  when needed. Keep raw episodes and secrets on Railway.
- Record the run ID for asynchronous handoff. Avoid repeated polling. A running
  job can continue independently of this chat.
- Get explicit approval before deployment, Railway configuration changes or
  Kaggle submission. A one-run approval applies only to that job.
