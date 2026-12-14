"""Manager review: a second Gemini model checks the analysts' findings and sets next steps.

Division of labour (owner's design, 2026-12-14):
- Analyst (tools/strategy_review.py, default gemini-flash-latest): reads every lost game,
  the card text and our documented findings, and writes the detailed review.
- Manager (this tool, default gemini-4-hydrogen): reads the analysts' records and our docs,
  spot-checks the games the analysts cite most, says which findings hold up, and ranks the
  next steps against the project's spec and eval stages. Its prompt stays small (records,
  docs and a few games, no card list), so a slower model answers in time.

Advice only, like every Gemini answer: a Claude session or the owner checks it against the
games, and every change still passes the eval stages.

Usage (Railway; needs GEMINI_API_KEY, and data/ for card names in the spot-checked games):
  python tools/manager_review.py --records reports/gemini/*strategy-review* \\
      --replays replays/*kaggle-ladder-* --docs evals/error_analysis/<file>.md [--spot-check 4]

Writes its record like the other tools (tools/gemini_record.py: GEMINI RECORD block in the
log and reports/gemini/<stamp>_manager-review_<model>.md), and the prompt and raw response
to logs/manager_review/<stamp>/.
"""

import argparse
import collections
import datetime as dt
import json
import os
import re
import sys
import urllib.error
from pathlib import Path

import gemini_record  # tools/ is on sys.path when this file runs as a script
import strategy_review as sr

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODEL = "gemini-4-hydrogen"
TIMEOUT = 900
ALWAYS_DOCS = ["evals/submissions.md", "evals/README.md", "docs/deck.md"]
CITE = re.compile(r"ep\d+_g\d+")

INSTRUCTIONS = """You are the engineering manager of a small team building a rule-based agent for the
Pokémon Trading Card Game Kaggle competition (best-of-3 matches; an illegal move or a crash
loses the match; Kaggle rates submissions against each other). Your analysts (another
model) read our lost leaderboard games and wrote the review records below. You also get
our own documented findings, the project's working rules (spec and eval stages), and the
turn-by-turn narration of a few games the analysts cite, so you can spot-check them.

You do not write code or docs. Your job is to decide what the team believes and what it
does next.

Rules for your answer:
- For every finding (from the analysts' records and from our docs), give a verdict:
  confirmed (you checked a cited game and it shows it), plausible (consistent with the
  counts but not checked), rejected (a cited game or a count contradicts it), or needs
  evidence (no citation, or the citation doesn't show it). Cite the game and turn you
  checked, or the count, for every verdict.
- Watch for the mistakes the team has made before: causes claimed from a dozen games,
  patterns that are just as common in wins, rules that fix one game and cost ordinary play,
  card effects claimed from memory. Call them out.
- Next steps must follow the working rules: error analysis on 50+ games before new rules,
  one change per A/B, saved-position tests first, no regression shipped. Each step names
  who does it (Claude session, owner, Railway run, Gemini analyst), the eval stage, and the
  check that says it worked.
- Be brief. Prefer few, decisive steps.

Answer in Markdown with exactly these sections:
## Verdicts
A table: finding | source (record or doc) | verdict | evidence checked.
## What the analysis gets wrong or misses
## Next steps
Numbered, most valuable first: step | who | eval stage | success check.
## Decisions for the owner
Only what the owner must decide (e.g. which submissions stay active), with your
recommendation.
"""


def cited_games(records: list[Path]) -> list[str]:
    """Game ids cited in the records, most cited first."""
    counts = collections.Counter()
    for r in records:
        counts.update(CITE.findall(r.read_text()))
    return [g for g, _ in counts.most_common()]


def find_replay(game: str, folders: list[Path]) -> Path | None:
    for f in folders:
        hits = sorted(f.glob(f"{game}_*.jsonl.gz"))
        if hits:
            return hits[0]
    return None


def build_prompt(records: list[Path], docs: list[Path], games: list[Path]) -> str:
    parts = [INSTRUCTIONS]
    claude = (ROOT / "CLAUDE.md").read_text()
    spec = claude[claude.find("## Spec"):claude.find("## Coding rules")] if "## Spec" in claude else claude
    parts.append(f"\n===== Working rules (CLAUDE.md: spec, error analysis, eval stages) =====\n{spec}")
    parts.append(f"\n===== docs/lessons-learned.md =====\n{(ROOT / 'docs/lessons-learned.md').read_text()}")
    for d in docs:
        parts.append(f"\n===== Our doc: {d.relative_to(ROOT) if d.is_relative_to(ROOT) else d} =====\n{d.read_text()}")
    for r in records:
        parts.append(f"\n===== Analyst record: {r.name} =====\n{r.read_text()}")
    for g in games:
        parts.append(f"\n===== Spot-check game {g.name} (we are the seat marked (A)) =====\n"
                     + sr.run([sys.executable, "tools/narrate.py", str(g)]))
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--records", nargs="+", required=True, help="analyst records (reports/gemini/*.md)")
    ap.add_argument("--replays", nargs="*", default=[], help="replay folders holding the cited games")
    ap.add_argument("--docs", nargs="*", default=[], help="our documented findings")
    ap.add_argument("--spot-check", type=int, default=4, help="most-cited games to include (0 = none)")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL_MANAGER", DEFAULT_MODEL))
    ap.add_argument("--timeout", type=int, default=TIMEOUT)
    ap.add_argument("--dry-run", action="store_true", help="build and save the prompt, don't call Gemini")
    args = ap.parse_args()

    records = [Path(r) for r in args.records if Path(r).is_file()]
    if not records:
        sys.exit(f"Manager review: no analyst records found in {args.records}")
    docs = [ROOT / d for d in [*ALWAYS_DOCS, *args.docs] if (ROOT / d).is_file()]
    folders = [Path(f) for f in args.replays if Path(f).is_dir()]
    games = []
    for g in cited_games(records):
        if len(games) >= args.spot_check:
            break
        p = find_replay(g, folders)
        if p:
            games.append(p)

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    trace = ROOT / "logs" / "manager_review" / stamp
    trace.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(records, docs, games)
    (trace / "prompt.txt").write_text(prompt)
    print(f"Manager review: {len(records)} analyst records, {len(docs)} docs, "
          f"{len(games)} spot-check games ({', '.join(g.name for g in games)}), "
          f"prompt {len(prompt):,} chars (~{len(prompt) // 4:,} tokens), model {args.model}")
    if args.dry_run:
        print(f"Dry run: prompt saved to {trace / 'prompt.txt'}")
        return

    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        sys.exit("Manager review: GEMINI_API_KEY is not set (add it on Railway's eval-runs service).")
    try:
        resp = sr.ask_gemini(prompt, args.model, key, args.timeout)
    except TimeoutError:
        sys.exit(f"Manager review: {args.model} gave no answer within {args.timeout} s. "
                 "Try --spot-check 2 or another model.")
    except urllib.error.HTTPError as e:
        sys.exit(f"Manager review: Gemini returned HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")
    (trace / "response.json").write_text(json.dumps(resp, indent=1))
    gemini_record.record("manager-review", args.model, sr.answer_text(resp), sr.load_cards(),
                         source=(f"analyst records {', '.join(r.name for r in records)}; docs "
                                 f"{', '.join(d.name for d in docs)}; spot-checked "
                                 f"{', '.join(g.name for g in games) or 'none'}"),
                         usage=resp.get("usageMetadata", {}))


if __name__ == "__main__":
    main()
