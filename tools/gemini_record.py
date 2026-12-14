"""Record every Gemini answer so it can be committed to docs/gemini/ and never lost.

Each tool that calls Gemini (strategy_review.py, opponent_builder.py) passes its answer
here. It writes reports/gemini/<name>.md (uploaded to the bucket with the run) and prints
the same file between markers in the run log:

  ===== GEMINI RECORD docs/gemini/<name>.md =====
  ...
  ===== END GEMINI RECORD =====

A Claude session copies that block into docs/gemini/<name>.md and commits it (the run
can't push to git). Card text is licensed and stays out of git, so any sentence of the
card list that the answer quotes word for word is replaced by "[card text omitted: <card>]".
"""

import datetime as dt
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIN_QUOTE = 30  # card-text sentences shorter than this are too generic to count as quotes


def card_sentences(cards: dict[int, dict]) -> dict[str, str]:
    """Every sentence of card text in the card list -> the card's name."""
    out: dict[str, str] = {}
    for row in cards.values():
        name = row.get("Card Name", "?")
        for value in row.values():
            if not isinstance(value, str) or len(value) < MIN_QUOTE:
                continue
            for s in re.split(r"(?<=[.!?])\s+", value):
                s = s.strip()
                if len(s) >= MIN_QUOTE:
                    out.setdefault(s, name)
    return out


def redact(text: str, cards: dict[int, dict]) -> tuple[str, int]:
    """Replace card-text sentences quoted word for word. Returns (text, count replaced)."""
    n = 0
    for sentence, name in sorted(card_sentences(cards).items(), key=lambda kv: -len(kv[0])):
        if sentence in text:
            n += text.count(sentence)
            text = text.replace(sentence, f"[card text omitted: {name}]")
    return text, n


def record(kind: str, model: str, body: str, cards: dict[int, dict], source: str = "",
           usage: dict | None = None) -> Path:
    """Write and print one Gemini answer as a markdown record. Returns the reports/ path."""
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    name = f"{stamp}_{kind}_{re.sub(r'[^a-z0-9]+', '-', model.lower()).strip('-')}"
    body, n = redact(body, cards)
    usage = usage or {}
    lines = [f"# Gemini {kind.replace('-', ' ')}: {stamp.replace('_', ' ')} UTC", "",
             f"- Run: `{os.environ.get('RUN_ID', 'local')}`",
             f"- Model: `{model}`",
             f"- Input: {source}" if source else "",
             f"- Tokens in/out: {usage.get('promptTokenCount')}/{usage.get('candidatesTokenCount')}",
             f"- Card-text quotes removed: {n}",
             "- Advice only: each proposal is checked against the games and card text, then needs a",
             "  saved-position test and an A/B before it ships.",
             "", "---", "", body.strip(), ""]
    text = "\n".join(x for x in lines if x is not None)
    out = ROOT / "reports" / "gemini" / f"{name}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    print(f"\n===== GEMINI RECORD docs/gemini/{name}.md =====\n{text}\n===== END GEMINI RECORD =====")
    return out


def main():
    """Re-record an older Gemini answer (e.g. a reports/strategy/*.md from a past run):
    python tools/gemini_record.py <file.md> --kind strategy-review --model gemini-x --source "..."
    """
    import argparse

    from strategy_review import load_cards

    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--kind", default="strategy-review")
    ap.add_argument("--model", default="?")
    ap.add_argument("--source", default="")
    args = ap.parse_args()
    cards = load_cards()
    for f in args.files:
        record(args.kind, args.model, Path(f).read_text(), cards, source=args.source or f"backfilled from {f}")


if __name__ == "__main__":
    main()
