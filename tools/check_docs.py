"""Check that changes come with the doc updates the project's rules ask for.

Rules (CLAUDE.md, docs/architecture.md §9, docs/deck.md): a change that touches the
paths on the left must also touch the doc on the right.

  agent/deck.csv, decks/                               -> docs/deck.md
  railway/, scripts/, requirements.txt, the runner,
  the Kaggle-env check, the upload/fetch tools,
  .github/workflows/                                   -> docs/architecture.md
  agent/main.py                                        -> a file under evals/

Strategy docs (owner's rule, docs/strategy/README.md): every agent version has one.
  agent/ (builds the next version, highest agents/vN + 1)  -> docs/strategy/v<N+1>.md exists
  agents/vN/ (freezes version N)                           -> docs/strategy/vN.md exists
The waiver below does not cover strategy docs.

A change that really needs no doc update says so in one of its commit messages with
"docs: none needed".

Usage:
  python tools/check_docs.py --base origin/main     # CI: the branch's commits vs main
  python tools/check_docs.py --hook                 # Claude Code Stop hook (reads JSON on stdin)

The hook first fetches origin/main (a stale local copy would count merged work as
new), compares committed and uncommitted changes against it and, once per stop, asks Claude to update the missing docs before finishing.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

WAIVER = "docs: none needed"

RULES = [
    (("agent/deck.csv", "decks/"), "docs/deck.md", "the deck changed"),
    (("railway/", "scripts/", "requirements.txt", "tools/run_matches.py", "tools/kaggle_env_match.py",
      "tools/upload_results.py", "tools/fetch_runs.py", ".github/workflows/"),
     "docs/architecture.md", "how runs are built or run changed"),
    (("agent/main.py",), "evals/", "the agent changed (record the eval run that supports it)"),
]


def missing_docs(changed: list[str], messages: list[str]) -> list[str]:
    """Problems with this change set, one line each (empty = fine)."""
    if any(WAIVER in m.lower() for m in messages):
        return []
    problems = []
    for triggers, doc, why in RULES:
        hits = [f for f in changed if f.startswith(triggers)]
        if hits and not any(f.startswith(doc) for f in changed):
            problems.append(f"{why} ({', '.join(sorted(hits)[:3])}) but {doc} was not updated")
    return problems


def next_version(root: Path = ROOT) -> int:
    """The version `agent/` is building: the highest frozen agents/vN, plus one."""
    frozen = [int(m.group(1)) for d in (root / "agents").glob("v*")
              if d.is_dir() and (m := re.fullmatch(r"v(\d+)", d.name))]
    return max(frozen, default=0) + 1


def missing_strategy(changed: list[str], root: Path = ROOT) -> list[str]:
    """Agent versions this change works on that have no docs/strategy/vN.md (no waiver)."""
    versions = set()
    if any(f.startswith("agent/") for f in changed):
        versions.add(next_version(root))
    for f in changed:
        if m := re.match(r"agents/v(\d+)/", f):
            versions.add(int(m.group(1)))
    return [f"agent v{v} has no strategy doc: add docs/strategy/v{v}.md (owner's rule, "
            f"docs/strategy/README.md) before building this version"
            for v in sorted(versions) if not (root / "docs" / "strategy" / f"v{v}.md").exists()]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def refresh_base(base: str, timeout: float = 15) -> None:
    """Fetch the base branch so a stale local copy doesn't count merged work as new.

    A cloud session's clone can hold an old origin/main; then every commit merged since
    shows up as this session's change (lessons-learned, 2026-12-14). Offline or slow:
    keep the copy we have.
    """
    remote, _, branch = base.partition("/")
    if not branch:
        return
    try:
        subprocess.run(["git", "fetch", "-q", remote, branch], capture_output=True,
                       timeout=timeout, check=False)
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass


def changes_since(base: str, include_worktree: bool) -> tuple[list[str], list[str]]:
    merge_base = git("merge-base", base, "HEAD").strip()
    files = set(git("diff", "--name-only", f"{merge_base}...HEAD").split())
    if include_worktree:
        files |= set(git("diff", "--name-only", "HEAD").split())
        files |= set(git("ls-files", "--others", "--exclude-standard").split())
    messages = git("log", "--format=%B%x00", f"{merge_base}..HEAD").split("\x00")
    return sorted(files), messages


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="origin/main", help="branch to compare against (default origin/main)")
    ap.add_argument("--hook", action="store_true", help="run as a Claude Code Stop hook")
    args = ap.parse_args()

    if args.hook:
        try:
            event = json.load(sys.stdin)
        except (json.JSONDecodeError, ValueError):
            event = {}
        if event.get("stop_hook_active"):
            return 0  # already asked once this stop; never loop
        refresh_base(args.base)
        try:
            changed, messages = changes_since(args.base, include_worktree=True)
            problems = missing_strategy(changed) + missing_docs(changed, messages)
        except (subprocess.CalledProcessError, FileNotFoundError):
            return 0  # no git or no base branch: nothing to check
        if problems:
            reason = ("Doc check (tools/check_docs.py): " + "; ".join(problems) +
                      ". Update those docs in the same commit, or add 'docs: none needed' to the "
                      "commit message if no doc change is right.")
            print(json.dumps({"decision": "block", "reason": reason}))
        return 0

    changed, messages = changes_since(args.base, include_worktree=False)
    problems = missing_strategy(changed) + missing_docs(changed, messages)
    for p in problems:
        print(f"Missing doc update: {p}")
    if problems:
        print(f"Fix: update the doc in this branch, or put '{WAIVER}' in a commit message.")
        return 1
    print("Doc check: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
