"""Private Railway replay comparison. Isolate staged imports per arm."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

import battery_damage
import battery_review as review


def worker(tmp, arm):
    review.run_matches.load_engine()
    raw = json.loads((tmp / f"episode-{review.EP}-replay.json").read_text())
    _, rebuilt = review.k.episode_record(review.EP, raw, 0, keep_input=True)
    games = [g["lines"] for g in rebuilt]
    stages = {
        "A": review.battery_guard.stage,
        "B": review.battery_expert.stage,
        "C": battery_damage.stage,
    }
    rows = review.compare(tmp / arm, games, stages[arm])
    report = {}
    for g, cases in enumerate(review.CASES):
        for j in sorted({idx for idx, _ in cases.values()}):
            row = rows[g][j]
            item = {k: v for k, v in row.items() if k not in ("options", "played")}
            report[f"{g}.{j}"] = item
            info = item.get("diagnostics", {})
            print(
                "AUDIT",
                arm,
                g,
                j,
                info.get("objective", "base"),
                info.get("worlds"),
                info.get("fresh_pairs"),
                info.get("guard", {}).get("reason"),
                info.get("skipped"),
                info.get("errors"),
                info.get("policy_errors"),
                info.get("leaf_errors"),
                info.get("invalid"),
            )
            if info.get("damage_arms"):
                print(
                    "DAMAGE",
                    g,
                    j,
                    [
                        (i, d.get("effective_damage"), d.get("utility"))
                        for i, d in info["damage_arms"].items()
                    ],
                    info["cands"],
                )
    Path(f"logs/damage-{arm}.json").write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        worker(Path(sys.argv[1]), sys.argv[2])
    else:
        Path("logs").mkdir(exist_ok=True)
        subprocess.run([sys.executable, "tools/build_card_table.py"], check=True)
        with tempfile.TemporaryDirectory() as tmp:
            review.k.kaggle("replay", review.EP, "-p", tmp)
            for arm in "ABC":
                subprocess.run([sys.executable, "-u", __file__, tmp, arm], check=True)
