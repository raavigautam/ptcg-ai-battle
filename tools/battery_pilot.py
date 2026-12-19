"""Build disposable V11.4 candidates and measure transfer on Railway."""

import gzip
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

DECK = Path("decks/battery_v11_4.csv")
PLAN = (
    ("battery-original", 24, 11401, 0),
    ("battery-excadrill", 24, 11401, 0),
    ("battery-search", 4, 11402, 0.025),
)


def prepare(folder, excadrill):
    source = Path("agent")
    shutil.copytree(source, folder, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(DECK, folder / "deck.csv")
    (folder / "battery-policy.txt").write_text("1406" if excadrill else "849")
    if excadrill:
        shutil.copyfile(
            source / "move_models/ft-1406.npz", folder / "policy_weights.npz"
        )


def observe(lines):
    seat = lines[-1]["a_seat"]
    turns = set()
    stats = Counter(games=1)
    first = None
    for row in lines:
        if row["event"] == "final":
            prizes = row["obs"]["current"]["players"][seat]["prize"]
            if lines[-1]["winner"] == 1 - seat:
                stats["losses"] += 1
                stats["blank"] += int(len(prizes) == 6)
        if row["event"] != "decision":
            continue
        obs = row["obs"]
        sel = obs["select"]
        if sel["context"] != 0:
            continue
        turn = obs["current"]["turn"]
        if first is None:
            first = row["player"]
        if row["player"] != seat:
            continue
        turns.add(turn)
        pl = obs["current"]["players"][seat]
        mons = (pl.get("active") or []) + (pl.get("bench") or [])
        ids = {m["id"] for m in mons}
        if 641 in ids:
            stats["metagross"] = 1
            if len(turns) <= 2:
                stats["early"] = 1
        stats["gardevoir"] = int(bool(stats["gardevoir"] or 747 in ids))
        stats["excadrill"] = int(bool(stats["excadrill"] or 1406 in ids))
        if any(
            m["id"] == 1406
            and len(m.get("energies") or []) >= 5
            and (m.get("energies") or []).count(8) >= 3
            for m in mons
        ):
            stats["loaded"] = 1
        if any(sel["option"][i]["type"] == 13 for i in row["choice"]):
            stats["attacked"] = 1
            if len(turns) <= 2:
                stats["early_attack"] = 1
        if "battery policy:" in row["reason"]:
            stats["proposals"] += 1
            if row["reason"].startswith("battery policy:"):
                stats["retained"] += 1
        stats["main"] += 1
        stats["policy"] += int("policy" in row["reason"])
        stats["search"] += int("turn search" in row["reason"])
        stats["search_failure"] += int("search failed" in row["reason"])
    if first is not None:
        stats["went_first" if first == seat else "went_second"] = 1
    stats["two_turns"] = int(len(turns) >= 2)
    return stats


def measure(path):
    stats = Counter()
    for f in sorted(path.glob("*.jsonl.gz")):
        with gzip.open(f, "rt") as stream:
            stats.update(observe([json.loads(x) for x in stream]))
    return stats


def main(plan=None, stage=None):
    if plan is None:
        plan = PLAN
    subprocess.run([sys.executable, "tools/build_card_table.py"], check=True)
    pilot = []
    for name, n, seed, scale in plan:
        folder = Path("dist") / name
        if stage:
            stage(folder, name)
        else:
            prepare(folder, name != "battery-original")
        env = dict(
            os.environ,
            AGENT_OFF="" if scale else "turn_search",
            SEARCH_BUDGET_SCALE=str(scale),
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
        )
        subprocess.run(
            [
                sys.executable,
                "tools/run_matches.py",
                str(folder),
                "agent",
                "-n",
                str(n),
                "--workers",
                "4",
                "--seed",
                str(seed),
                "--engine-seed",
                str(seed),
                "--replays",
                "all",
            ],
            env=env,
            check=True,
        )
        result = json.loads(Path("logs/runs.jsonl").read_text().splitlines()[-1])
        stats = measure(Path(result["replays"]))
        pilot.append({"arm": name, "summary": result, "stats": stats})
        Path("logs/battery-pilot.json").write_text(json.dumps(pilot))
        print("BATTERY", name, dict(stats), flush=True)
        if (
            any(
                result[k]
                for k in ("errors_a", "errors_b", "fallbacks_a", "fallbacks_b")
            )
            or stats["search_failure"]
            or not stats["policy"]
            or stats["games"] != sum(result[k] for k in ("game_w", "game_l", "game_d"))
        ):
            raise RuntimeError("pilot health check failed")
        if name == "battery-playbook" and not stats["proposals"]:
            raise RuntimeError("playbook inactive")
        if scale and not stats["search"]:
            raise RuntimeError("no search decisions observed")


if __name__ == "__main__":
    main()
