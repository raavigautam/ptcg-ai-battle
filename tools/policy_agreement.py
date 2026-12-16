"""Did the learned policy play these games? Compare each of our moves with the policy's pick.

Kaggle's leaderboard replays carry no move reasons (Kaggle runs the agent itself), so a
silently missing policy (no numpy, wrong weights) would look like an ordinary game. This
replays every one of our decisions through the given agent folder's policy and its generic
fallback and counts how often the move actually played equals each:

  single picks: chosen == policy top-1, chosen == fallback
  multi picks:  chosen set == policy top-k (k = cards chosen), chosen set == fallback set

If the policy ran, agreement with the policy should be far above agreement with the
fallback (the search overrides some picks, so not 100%). Needs numpy and the agent folder's
weights + card table (on Railway: `cp agent/card_table.json agents/v9/`).

Usage: python tools/policy_agreement.py replays/<run> [--agent agents/v9]
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_matches import load_like_kaggle


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("replays", nargs="+")
    ap.add_argument("--agent", default="agents/v9")
    args = ap.parse_args()
    ns = load_like_kaggle(str(Path(args.agent) / "main.py"))
    model = ns["policy"]()
    print(f"policy loaded from {args.agent}: {model is not None}")
    if model is None:
        return 1
    pf = ns["policy_features"]
    stats: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    files = [p for d in args.replays for p in sorted(Path(d).rglob("*.jsonl.gz"))]
    for path in files:
        with gzip.open(path, "rt") as fh:
            lines = [json.loads(x) for x in fh if x.strip()]
        a = lines[-1].get("a_seat")
        won = lines[-1].get("winner") == a
        for ln in lines:
            if ln.get("event") != "decision" or ln.get("player") != a or ln.get("choice") is None:
                continue
            obs, chosen = ln["obs"], list(ln["choice"])
            try:
                single, multi = pf.learnable(obs), pf.multi_pick(obs)
                if not (single or multi):
                    continue
                order = model.ranking(obs)
                base = ns["fallback"](obs)
            except Exception as e:  # noqa: BLE001 - count, keep going
                stats["errors"][type(e).__name__] += 1
                continue
            kind = "single" if single else "multi"
            for key in (kind, f"{kind} {'won' if won else 'lost'}"):
                s = stats[key]
                s["n"] += 1
                if single:
                    s["policy"] += chosen[:1] == order[:1]
                    s["fallback"] += chosen[:1] == base[:1]
                else:
                    s["policy"] += set(chosen) == set(order[: len(chosen)])
                    s["fallback"] += set(chosen) == set(base)
    print(f"{len(files)} replay files")
    for key in sorted(stats):
        s = stats[key]
        if key == "errors":
            print(f"errors: {dict(s)}")
            continue
        n = max(s["n"], 1)
        print(f"{key:12s} n={s['n']:6d}  = policy {100 * s['policy'] / n:5.1f}%   = fallback {100 * s['fallback'] / n:5.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
