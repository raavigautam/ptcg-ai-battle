"""SessionStart hook: point every session at the project docs and the working method.

Prints the JSON Claude Code expects. Never fails the session: any error falls back to
the plain reminder.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

lines = [
    "This project follows the llm-product-builder skill, adapted to this game in CLAUDE.md.",
    "Run /llm-product-builder:llm-product-builder before starting a new feature, agent "
    "version, deck change or eval-infrastructure change.",
    "Project docs every session follows: CLAUDE.md (working rules, eval stages), "
    "docs/architecture.md (how code is built, run and evaluated: cloud session, GitHub, "
    "Railway eval runs, data and secrets, the agent playbook; imported into CLAUDE.md), "
    "docs/lessons-learned.md (surprises and mistakes so far; imported into CLAUDE.md), "
    "docs/strategy/ (one strategy doc per agent version; no doc for the version, no new agent code), "
    "docs/game-rules.md (game and match rules), docs/deck.md (current and candidate decks, deck strategy), railway/README.md (Railway setup), "
    "evals/README.md (index of versions, decks, A/B results, submissions), "
    "evals/error_analysis/ (past analyses).",
    "Keep them current: update docs/architecture.md in the same commit as any change to "
    "what runs where, Railway settings, data, secrets, eval stages or costs; add to "
    "docs/lessons-learned.md whenever something surprising costs time.",
]
try:
    arch = (ROOT / "docs" / "architecture.md").read_text()
    m = re.search(r"^Last updated: .*$", arch, re.M)
    if m:
        lines.append(f"docs/architecture.md {m.group(0)}")
    open_items = re.findall(r"^\| ([^|]+?) \| \*\*([^*]+)\*\*", arch, re.M)
    open_items += [(a, "open") for a, b in re.findall(r"^\| ([^|]+?) \| (Open|Not built|Not done)\b", arch, re.M)]
    if open_items:
        lines.append("Open items in docs/architecture.md section 8: "
                     + "; ".join(f"{a.strip()} ({b.strip()})" for a, b in open_items) + ".")
except Exception:  # noqa: BLE001 - a hook must never break session start
    pass

print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                         "additionalContext": " ".join(lines)}}))
