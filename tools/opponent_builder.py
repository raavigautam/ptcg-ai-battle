"""Opponent builder: Gemini proposes leaderboard-style decks for the ladder's opponent pool.

Gemini gets the decks real opponents played (decks/pool/, from tools/opponent_pool.py),
full card text for every card in them, and a short line for every other card in the
competition's card list. It returns decks as JSON: variants of the archetypes we've met
(the cards a player would likely add) and other strong archetypes the pool allows.

Nothing Gemini says is trusted: every deck must resolve to 60 known cards with at most 4
copies of a card (tools/deck_check.py rules), and the engine must accept and play it
(agents/pilot vs `first`, 0 errors). Only then is it added to decks/pool/ as source
"gemini". Run on Railway (needs data/ and GEMINI_API_KEY):

  python tools/opponent_builder.py [--decks 6] [--print] [--dry-run]

The prompt and raw answer are saved under logs/opponent_builder/<stamp>/ (trace).
"""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deck_check
import gemini_record
import opponent_pool
from strategy_review import (
    DEFAULT_MODEL,
    answer_text,
    ask_gemini,
    list_models,
    load_cards,
)

ROOT = Path(__file__).resolve().parents[1]
SHORT = 60  # card-list columns longer than this are left out of the one-line summaries

INSTRUCTIONS = """You build opponent decks for testing a Pokémon TCG agent on the Kaggle "cabt" engine
(standard 60-card rules: at most 4 copies of a card except Basic Energy, at least one Basic Pokémon).
Below are the decks real players used against us on the leaderboard, the full text of every card in
them, and one line for every other card in this competition's card list. Only cards in that list exist.

Propose {n} decks that a strong player could bring to this leaderboard:
- About half: the archetypes we've met, completed the way a good player would (likely tech cards,
  better consistency), so they're "projections" of what those opponents may play next.
- The rest: other strong archetypes this card list allows that we haven't met yet. Spread them over
  different plans (big Stage 2 attackers, single-prize swarms, spread damage, item or ability lock,
  walls, fast Basics).
Use the exact card names from the card list. Each deck must total exactly 60 cards.

Answer with JSON only, no prose: a list of objects
{{"name": "...", "archetype": "...", "plan": "one sentence: how it wins",
  "cards": [{{"count": 4, "name": "exact card name"}}, ...]}}
"""


def short_line(row: dict) -> str:
    return "; ".join(f"{k}: {v}" for k, v in row.items() if v not in (None, "") and len(str(v)) <= SHORT)


def build_prompt(n: int, cards: dict[int, dict]) -> str:
    pool = opponent_pool.load_pool()
    seen_ids: set[int] = set()
    parts = [INSTRUCTIONS.format(n=n), "\n===== Decks real opponents played =====\n"]
    for d in pool["decks"]:
        if not d["source"].startswith("ladder"):
            continue
        ids = [int(x) for x in (opponent_pool.POOL / d["file"]).read_text().split()]
        seen_ids.update(ids)
        counts: dict[int, int] = {}
        for c in ids:
            counts[c] = counts.get(c, 0) + 1
        listing = ", ".join(f"{k} {cards.get(c, {}).get('Card Name', c)}" for c, k in counts.items())
        parts.append(f"- {d['name']}: {listing}")
    parts.append("\n===== Full card text: cards in those decks =====")
    for cid in sorted(seen_ids):
        row = cards.get(cid)
        if row:
            parts.append("; ".join(f"{k}: {v}" for k, v in row.items() if v not in (None, "")))
    parts.append("\n===== Every other card (short columns only) =====")
    done: set[str] = set()
    for cid, row in sorted(cards.items()):
        name = row.get("Card Name", "")
        if cid in seen_ids or name in done:
            continue
        done.add(name)
        parts.append(short_line(row))
    return "\n".join(parts)


def parse_decks(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        decks = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [d for d in decks if isinstance(d, dict) and isinstance(d.get("cards"), list)]


def resolve(deck: dict, header: list[str], by_name: dict) -> list[int] | None:
    """60 card IDs if the deck passes deck_check's rules, else None."""
    entries = []
    for c in deck["cards"]:
        try:
            entries.append({"count": int(c["count"]), "name": str(c["name"]), "set": None, "number": None,
                            "alt": False})
        except (KeyError, TypeError, ValueError):
            return None
    ids, ok = deck_check.check(entries, header, by_name)
    return ids if ok else None  # Basic Pokémon and other engine rules: engine_ok() checks them


def engine_ok(ids: list[int], games: int = 4) -> bool:
    """The engine accepts the deck and plays it: agents/pilot with it vs `first`, 0 errors."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "candidate"
        folder.mkdir()
        shutil.copy(ROOT / "agents" / "pilot" / "main.py", folder / "main.py")
        (folder / "deck.csv").write_text("\n".join(map(str, ids)) + "\n")
        r = subprocess.run([sys.executable, "tools/run_matches.py", str(folder), "first", "-n", str(games),
                            "--replays", "none"], cwd=ROOT, capture_output=True, text=True, timeout=600,
                           check=False)
        if r.returncode != 0:
            print(r.stdout[-500:], r.stderr[-500:])
            return False
    runs = (ROOT / "logs" / "runs.jsonl").read_text().splitlines()
    last = json.loads(runs[-1]) if runs else {}
    return last.get("errors_a", 1) == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--decks", type=int, default=6, help="how many decks to ask for")
    ap.add_argument("--print", action="store_true", help="print each added deck's card IDs on one line")
    ap.add_argument("--dry-run", action="store_true", help="build the prompt, don't call Gemini")
    args = ap.parse_args()

    if not deck_check.CARD_CSV.exists():
        sys.exit("data/ card list not found (run on Railway).")
    cards = load_cards()
    prompt = build_prompt(args.decks, cards)
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%d-%H%M%S")
    trace = ROOT / "logs" / "opponent_builder" / stamp
    trace.mkdir(parents=True, exist_ok=True)
    (trace / "prompt.txt").write_text(prompt)
    print(f"Prompt: {len(prompt):,} characters (~{len(prompt) // 4:,} tokens), saved to {trace}/prompt.txt")
    if args.dry_run:
        return

    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("GEMINI_API_KEY is not set.")
    model = os.environ.get("GEMINI_MODEL_BUILDER") or DEFAULT_MODEL
    try:
        resp = ask_gemini(prompt, model, key)
    except urllib.error.HTTPError as e:
        print(f"Gemini error {e.code}: {e.read()[:500]!r}")
        if e.code == 404:
            print("Models this key can use:", ", ".join(list_models(key)))
        sys.exit(1)
    (trace / "response.json").write_text(json.dumps(resp, indent=1))
    decks = parse_decks(answer_text(resp))
    print(f"Gemini ({model}) proposed {len(decks)} decks")

    header, by_name = deck_check.load_cards()
    pool = opponent_pool.load_pool()
    added = 0
    verdicts = []
    for d in decks:
        name = str(d.get("name") or d.get("archetype") or "gemini deck")
        print(f"\n== {name}: {d.get('archetype', '')} | {d.get('plan', '')}")
        ids = resolve(d, header, by_name)
        if ids is None:
            print("REJECTED: not a legal 60-card list from the card list")
            verdicts.append((d, "rejected: not a legal 60-card list from the card list"))
            continue
        if not engine_ok(ids):
            print("REJECTED: the engine refused or errored with it")
            verdicts.append((d, "rejected: the engine refused or errored with it"))
            continue
        note = f"{d.get('archetype', '')}: {d.get('plan', '')}"[:200]
        if opponent_pool.add_deck(pool, f"gemini {name}", ids, f"gemini ({model})", note):
            added += 1
            print(f"ADDED {pool['decks'][-1]['file']}")
            verdicts.append((d, f"added as `decks/pool/{pool['decks'][-1]['file']}`"))
            if args.print:
                print(f"DECK {pool['decks'][-1]['file']} {' '.join(map(str, ids))}")
        else:
            print("SKIPPED: already in the pool")
            verdicts.append((d, "skipped: already in the pool"))
    opponent_pool.save_pool(pool)
    print(f"\n{added} of {len(decks)} Gemini decks added; pool now {len(pool['decks'])} decks")
    parts = [f"{added} of {len(decks)} proposed decks added to the pool (checked by code and the engine)."]
    for d, verdict in verdicts:
        parts.append(f"\n## {d.get('name', '?')} ({d.get('archetype', '')})\n\n**Plan:** {d.get('plan', '')}\n\n"
                     f"**Verdict:** {verdict}\n")
        parts += [f"- {c.get('count')} {c.get('name')}" for c in d.get("cards", []) if isinstance(c, dict)]
    if not decks:
        parts.append("\nNo decks could be read from the answer. Raw answer:\n\n" + answer_text(resp))
    gemini_record.record("opponent-builder", model, "\n".join(parts), load_cards(),
                         source=f"{len(pool['decks'])} pool decks", usage=resp.get("usageMetadata"))


if __name__ == "__main__":
    main()
