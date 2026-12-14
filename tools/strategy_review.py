"""Ask Gemini to review lost games and propose rule changes (offline advisor, Railway only).

It reads the lost games in one or more replay folders (narrated turn by turn with
tools/narrate.py), the mistake tags from tools/analyze_losses.py, the text of every card
in both decks, our rules (agent/main.py) and docs (deck, game rules), and asks Gemini for
loss causes tied to game and turn, and rule changes ranked by how many games they'd save.

It never edits the agent and never runs during a Kaggle game. Proposals go through the
usual eval stages (saved-position test, A/B, Kaggle env check) before anything ships.

Usage (needs data/ for card text and GEMINI_API_KEY; on Railway):
  python tools/strategy_review.py replays/<run> [replays/<run2> ...] [--max-games 10]
      [--docs evals/error_analysis/<file>.md ...] [--label sub-v2]

--docs adds our documented findings so far; the answer then also says, game by game,
which of them hold up. Its record is what tools/manager_review.py (the manager) reviews.

Writes reports/strategy/<stamp>.md (uploaded with the run) and the full prompt and raw
response to logs/strategy_review/<stamp>/ (trace). Model: --model or GEMINI_MODEL.
"""

import argparse
import csv
import datetime as dt
import gzip
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import gemini_record  # tools/ is on sys.path when this file runs as a script

ROOT = Path(__file__).resolve().parents[1]
API = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-flash-latest"  # alias; the free tier allows no Pro requests, pinned names get retired
TIMEOUT = 600  # seconds for one generateContent call

INSTRUCTIONS = """You are the strategy coach for a rule-based agent that plays the Pokémon Trading Card
Game in a Kaggle competition (best-of-3 matches, engine-enforced rules). Below are: our
agent's source code (hand-written rules), our deck notes, the game rules as the engine
implements them, the text of every card in both decks, automatic mistake tags, and
turn-by-turn narrations of games our agent (seat marked (A)) LOST.

Your job: find why we lost and propose concrete changes to the rules in agent/main.py.

Rules for your answer:
- Every claim must cite game file and turn, e.g. "ep130537424_g0 T9". No citation, no claim.
- Check card effects against the card text given; don't rely on memory of the real game.
- Check whether a pattern also appears in games we would still have lost anyway; say so.
- Prefer few, high-impact changes over many small ones.
- Each proposal must be implementable as a rule (a condition on the visible game state and
  an action), name the function in agent/main.py it changes, and describe one saved
  position (game, turn, the correct move) that would test it.
- Say what could go wrong with each proposal (cases where the new rule would be worse).

Answer in Markdown with exactly these sections:
## Loss causes
A table: cause | games and turns | how many games it decided | confidence (high/med/low).
## Proposed rule changes
Numbered, most impactful first. For each: rule, function, test position, risk.
## Deck observations
Optional, short: cards that never helped or that we lacked, with evidence.
## Opponent strategies
One line per distinct opponent deck: its plan and how our rules should answer it.
"""

DOCS_INSTRUCTIONS = """
Our documented findings so far are included below (section "Documented findings"). Add a
section to your answer:
## Documented findings checked
A table: finding (quote its short name) | games and turns you checked | holds / partly /
doesn't hold / can't tell from these games | why. Check each one against the games here.
"""


def load_cards() -> dict[int, dict]:
    path = ROOT / "data" / "EN_Card_Data_R2_full.csv"
    cards: dict[int, dict] = {}
    if path.exists():
        with open(path, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    cards.setdefault(int(row["Card ID"]), row)
                except ValueError:
                    continue
    return cards


def read_replay(path: Path) -> list[dict]:
    with gzip.open(path, "rt") as f:
        return [json.loads(x) for x in f]


def lost(lines: list[dict]) -> bool:
    res = lines[-1] if lines else {}
    w, a = res.get("winner"), res.get("a_seat")
    return res.get("event") == "result" and w is not None and a is not None and w not in (a, 2)


def lost_games(folders: list[Path], max_games: int) -> list[tuple[Path, list[dict]]]:
    out = []
    for folder in folders:
        for p in sorted(folder.glob("*.jsonl.gz")):
            lines = read_replay(p)
            if lost(lines):
                out.append((p, lines))
    return out[:max_games] if max_games else out


def card_text(cards: dict[int, dict], ids: set[int]) -> str:
    rows = []
    for cid in sorted(ids):
        row = cards.get(cid)
        if row:
            rows.append("; ".join(f"{k}: {v}" for k, v in row.items() if v not in (None, "")))
        else:
            rows.append(f"Card ID: {cid} (no data)")
    return "\n".join(rows)


def run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, cwd=ROOT, check=False)
    return r.stdout + (f"\n[stderr] {r.stderr.strip()}" if r.returncode else "")


def build_prompt(games: list[tuple[Path, list[dict]]], folders: list[Path], cards: dict[int, dict],
                 docs: list[Path] | None = None) -> str:
    ids: set[int] = set()
    for _, lines in games:
        start = next((ln for ln in lines if ln.get("event") == "start"), {})
        for deck in start.get("decks") or []:
            ids.update(deck)
    parts = [INSTRUCTIONS + (DOCS_INSTRUCTIONS if docs else "")]
    for doc in ("agent/main.py", "docs/deck.md", "docs/game-rules.md"):
        parts.append(f"\n===== {doc} =====\n{(ROOT / doc).read_text()}")
    for doc in docs or []:
        parts.append(f"\n===== Documented findings: {doc} =====\n{doc.read_text()}")
    parts.append(f"\n===== Card text (every card in either deck) =====\n{card_text(cards, ids)}")
    for folder in folders:
        parts.append(f"\n===== Mistake tags: {folder.name} =====\n"
                     + run([sys.executable, "tools/analyze_losses.py", str(folder)]))
    for path, lines in games:
        start = next((ln for ln in lines if ln.get("event") == "start"), {})
        res = lines[-1]
        head = (f"\n===== LOST GAME {path.name} (we are seat {res.get('a_seat')}, agents "
                f"{res.get('agents')}) =====\n")
        decks = start.get("decks") or []
        if len(decks) == 2:
            opp = decks[1 - (res.get("a_seat") or 0)]
            head += "Opponent deck: " + ", ".join(
                f"{opp.count(c)}x {cards.get(c, {}).get('Card Name', c)}" for c in sorted(set(opp))) + "\n"
        parts.append(head + run([sys.executable, "tools/narrate.py", str(path)]))
    return "\n".join(parts)


RETRY_CODES = (429, 500, 503)  # quota per minute, overloaded model: both pass within a minute or two
RETRY_WAITS = (65, 130)  # seconds; the free tier's input-token quota is per minute


def ask_gemini(prompt: str, model: str, key: str, timeout: int = TIMEOUT, sleep=time.sleep) -> dict:
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                       "generationConfig": {"temperature": 0.2}}).encode()
    for attempt in range(len(RETRY_WAITS) + 1):
        req = urllib.request.Request(f"{API}/models/{model}:generateContent", data=body, method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_CODES or attempt == len(RETRY_WAITS):
                raise
            print(f"Gemini {model}: HTTP {e.code}, retrying in {RETRY_WAITS[attempt]} s", flush=True)
            sleep(RETRY_WAITS[attempt])
    raise AssertionError("unreachable")


def list_models(key: str) -> list[str]:
    req = urllib.request.Request(f"{API}/models?pageSize=200", headers={"x-goog-api-key": key})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [m["name"].removeprefix("models/") for m in json.loads(r.read()).get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])]


def answer_text(resp: dict) -> str:
    cands = resp.get("candidates") or []
    if not cands:
        return f"(no answer; promptFeedback: {resp.get('promptFeedback')})"
    return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+", help="replay folders (replays/<run>)")
    ap.add_argument("--max-games", type=int, default=12, help="lost games to include (0 = all)")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL))
    ap.add_argument("--docs", nargs="*", default=[], help="documented findings to check against the games")
    ap.add_argument("--label", default="", help="short name for the record, e.g. sub-v2")
    ap.add_argument("--timeout", type=int, default=TIMEOUT, help="seconds to wait for Gemini")
    ap.add_argument("--dry-run", action="store_true", help="build and save the prompt, don't call Gemini")
    args = ap.parse_args()

    folders = [Path(f) for f in args.folders if Path(f).is_dir()]
    games = lost_games(folders, args.max_games)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    trace = ROOT / "logs" / "strategy_review" / stamp
    trace.mkdir(parents=True, exist_ok=True)
    if not games:
        print("Strategy review: no lost games in", [str(f) for f in folders])
        return
    cards = load_cards()
    if not cards:
        print("Strategy review: data/ card list not found; card names and text will be missing.")
    docs = [ROOT / d for d in args.docs]
    missing = [str(d) for d in docs if not d.exists()]
    if missing:
        sys.exit(f"Strategy review: --docs not found: {missing}")
    prompt = build_prompt(games, folders, cards, docs)
    (trace / "prompt.txt").write_text(prompt)
    print(f"Strategy review: {len(games)} lost games, prompt {len(prompt):,} chars "
          f"(~{len(prompt) // 4:,} tokens), model {args.model}")
    if args.dry_run:
        print(f"Dry run: prompt saved to {trace / 'prompt.txt'}")
        return

    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        sys.exit("Strategy review: GEMINI_API_KEY is not set (add it on Railway's eval-runs service).")
    try:
        resp = ask_gemini(prompt, args.model, key, args.timeout)
    except TimeoutError:
        sys.exit(f"Strategy review: {args.model} gave no answer within {args.timeout} s "
                 f"(prompt ~{len(prompt) // 4:,} tokens). Try fewer games or a faster model.")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:500]
        print(f"Strategy review: Gemini returned HTTP {e.code}: {detail}")
        if e.code == 404:
            try:
                print("Models available for generateContent:", ", ".join(list_models(key)))
            except Exception as ex:  # noqa: BLE001
                print(f"(could not list models: {ex})")
        sys.exit(1)
    (trace / "response.json").write_text(json.dumps(resp, indent=1))
    text = answer_text(resp)
    usage = resp.get("usageMetadata", {})
    out = ROOT / "reports" / "strategy" / f"{stamp}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    header = (f"# Strategy review {stamp}\n\nModel `{args.model}` · {len(games)} lost games from "
              f"{', '.join(f.name for f in folders)} · tokens in/out "
              f"{usage.get('promptTokenCount')}/{usage.get('candidatesTokenCount')}\n\n"
              "Advice only: every proposal needs a saved-position test and an A/B before it ships.\n\n")
    out.write_text(header + text)
    kind = "strategy-review" + (f"-{args.label}" if args.label else "")
    gemini_record.record(kind, args.model, text, cards,
                         source=f"{len(games)} lost games from {', '.join(f.name for f in folders)}", usage=usage)


if __name__ == "__main__":
    main()
