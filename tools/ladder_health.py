"""Health check of a submission's leaderboard episodes: errors we might be missing.

Usage (after tools/kaggle_episodes.py <sub> in the same run, on Railway):
  python tools/ladder_health.py logs/kaggle_episodes/<sub>

Reads Kaggle's replay JSONs and our agent's logs as kaggle_episodes.py saved them and prints:
- each player's final status and any error text Kaggle recorded, per episode;
- our time: remaining overage at the start and end of each game, and the slowest move;
- episodes whose game count or game results look odd (a 0-0 result, a game with no decisions);
- every line in our agent's logs that looks like a problem (Traceback, Error, Exception,
  Warning), with counts per kind, and the log files' sizes.
Read-only. Our agent swallows search and leaf errors by design, so this only sees what reached
Kaggle's status, its error field, or the agent's own output.
"""

import collections
import json
import re
import sys
from pathlib import Path

PROBLEM = re.compile(r"traceback|error|exception|warning|timeout|invalid", re.IGNORECASE)


def our_records(raw: Path) -> dict:
    recs = {}
    p = raw / "episodes.jsonl"
    if p.exists():
        for ln in p.read_text().splitlines():
            if ln.strip():
                r = json.loads(ln)
                recs[str(r["episode"])] = r
    return recs


def time_profile(steps: list, seat: int) -> dict:
    """Remaining overage per round (game) for our seat, and the largest drop between two steps."""
    by_round: dict = {}
    worst = 0.0
    prev = None
    for step in steps:
        if seat >= len(step):
            continue
        a = step[seat]
        obs = a.get("observation") or {}
        left = obs.get("remainingOverageTime")
        if left is None:
            continue
        rnd = (obs.get("current") or {}).get("round") or (max(by_round) if by_round else 1)
        r = by_round.setdefault(rnd, [left, left])
        r[1] = left
        if prev is not None and prev - left > worst:
            worst = prev - left
        prev = left
    return {"rounds": {k: [round(v[0], 1), round(v[1], 1)] for k, v in sorted(by_round.items())},
            "max_drop_s": round(worst, 2)}


def main(raw_dir: str) -> int:
    raw = Path(raw_dir)
    recs = our_records(raw)
    replays = sorted(raw.glob("episode-*-replay.json"))
    print(f"ladder health: {len(replays)} replays in {raw}")
    statuses: collections.Counter = collections.Counter()
    odd = []
    for path in replays:
        ep = path.name.split("-")[1]
        rec = recs.get(ep, {})
        seat = rec.get("seat")
        try:
            replay = json.loads(path.read_text())
        except Exception as e:  # noqa: BLE001
            print(f"  episode {ep}: unreadable replay: {e}")
            continue
        steps = replay.get("steps") or []
        last = steps[-1] if steps else []
        sts = [a.get("status") for a in last]
        statuses.update((("ours" if i == seat else "opp"), s) for i, s in enumerate(sts))
        errors = []
        for si, step in enumerate(steps):
            for i, a in enumerate(step):
                if a.get("error"):
                    errors.append(f"step {si} seat {i}: {str(a['error'])[:200]}")
        winners = rec.get("game_winners")
        prof = time_profile(steps, seat) if seat is not None else {}
        flag = []
        if any(s != "DONE" for s in sts):
            flag.append(f"statuses {sts}")
        if winners is not None and (None in winners or not winners):
            flag.append(f"game winners {winners}")
        if errors:
            flag.append(f"{len(errors)} error fields")
        line = (f"  episode {ep} seat {seat} vs {rec.get('opponent', '?')}: {rec.get('result', '?')} "
                f"{rec.get('games', '?')}, steps {len(steps)}, rewards {replay.get('rewards')}, "
                f"time left per game {prof.get('rounds')}, slowest step {prof.get('max_drop_s')} s")
        print(line + (f"  <-- {'; '.join(flag)}" if flag else ""))
        for e in errors[:5]:
            print(f"      {e}")
        if flag:
            odd.append(ep)
    print(f"final statuses: {dict(statuses)}")
    print(f"episodes to look at: {odd or 'none'}")

    logs = [p for p in raw.iterdir() if p.is_file() and not p.name.endswith("-replay.json")
            and p.name != "episodes.jsonl"]
    kinds: collections.Counter = collections.Counter()
    shown = 0
    total = 0
    for p in sorted(logs):
        try:
            text = p.read_text(errors="replace")
        except Exception as e:  # noqa: BLE001
            print(f"  {p.name}: unreadable: {e}")
            continue
        total += len(text)
        for ln in text.splitlines():
            if PROBLEM.search(ln):
                kinds[re.sub(r"\d+", "N", ln.strip())[:120]] += 1
                if shown < 15:
                    print(f"  {p.name}: {ln.strip()[:200]}")
                    shown += 1
    print(f"agent logs: {len(logs)} files, {total} characters; problem-looking lines: {sum(kinds.values())}")
    for k, v in kinds.most_common(10):
        print(f"  {v:5d}  {k}")
    if logs and not total:
        print("  (logs are empty: our agent prints nothing on Kaggle)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "logs/kaggle_episodes"))
