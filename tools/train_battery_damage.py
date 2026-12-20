"""Railway only. Fit a private Battery root prior on paired search utilities."""

import json
import random
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import battery_shared
import kaggle_episodes as k
import run_matches

SUB = "60139876"
TEAMS = ["Bridgerunners", "Gautam Reddy"]
OUT = Path("logs")


def targets(ns, cfg, obs, choice, seed, counts):
    ts = ns["turn_search"]
    ctx = ns["make_ctx"](obs, cfg, choice, 2)
    choices = ts.candidates(obs, ctx, choice)
    for route in ts.release_search.winning_routes(obs, ts.v11_features.cards):
        if route not in choices:
            choices.append(route)
    if len(choices) < 2:
        counts["single"] += 1
        return None
    start = time.perf_counter()
    _, info = ts._run(
        obs, ctx, choices, start, start + 1.6, random.Random(seed), {"errors": {}}
    )
    for key in ("errors", "policy_errors", "leaf_errors", "invalid", "refused"):
        if info.get(key):
            counts[key] += 1
            return None
    if info.get("worlds", 0) < 4:
        counts["thin"] += 1
        return None
    arms = info["damage_arms"]
    rows = ns["utility_policy"].encode(obs, choices, ns["policy_features"])
    return {
        "x": rows,
        "y": [arms[str(i)]["utility"] for i in range(len(rows))],
        "worlds": info["worlds"],
        "context": obs["select"]["context"],
        "choices": choices,
        "arms": arms,
    }


def collect(ns, cfg, episode, seat, games, counts):
    ns["__agent__"]({"select": None}, cfg)
    examples = []
    rng = random.Random(episode)
    for game, g in enumerate(games):
        if game:
            ns["start_game"]()
        rows = [
            r for r in g["lines"] if r["event"] == "decision" and r["player"] == seat
        ]
        eligible = [
            j
            for j, r in enumerate(rows)
            if ns["turn_searchable"](r["obs"])
            and ns["turn_search"].searchable(r["obs"]) is None
        ]
        sample = set(rng.sample(eligible, min(10, len(eligible))))
        for j, r in enumerate(rows):
            obs = r["obs"]
            choice, _ = ns["choose"](obs)
            ns["note_seen"](obs)
            if j not in sample:
                continue
            try:
                item = targets(ns, cfg, obs, choice, rng.getrandbits(64), counts)
            except Exception as exc:  # noqa: BLE001 - reject this example and record the error
                counts[type(exc).__name__] += 1
                if counts[type(exc).__name__] == 1:
                    print("TARGET_ERROR", type(exc).__name__, str(exc)[:90])
                continue
            if item:
                examples.append(dict(item, episode=episode, game=game, index=j))
    return examples


def split(data):
    ids = sorted({r["episode"] for r in data})
    if len(ids) < 6:
        raise ValueError("Need six independent matches")
    random.Random(116).shuffle(ids)
    held = set(ids[: max(2, len(ids) // 4)])
    return [r for r in data if r["episode"] not in held], [
        r for r in data if r["episode"] in held
    ]


def train(data, folder):
    import numpy as np

    train_rows, test = split(data)
    if len(train_rows) < 40 or len(test) < 10:
        raise ValueError("Insufficient paired decision coverage")
    x = np.array([row for r in train_rows for row in r["x"]], dtype=float)
    y = np.array([v for r in train_rows for v in r["y"]])
    scale = np.array([len(r["y"]) ** -0.5 for r in train_rows for _ in r["y"]])
    x *= scale[:, None]
    penalty = np.eye(x.shape[1]) * 5
    penalty[0, 0] = 0
    w = np.linalg.solve(x.T @ x + penalty, x.T @ (y * scale))
    if not np.isfinite(w).all():
        raise ValueError("Nonfinite model")
    model = {"objective": "effective_damage_4", "weights": w.tolist()}
    path = OUT / "battery-utility.json"
    path.write_text(json.dumps(model, allow_nan=False))
    (folder / path.name).write_bytes(path.read_bytes())
    loaded = run_matches.load_like_kaggle(str(folder / "main.py"))["utility_policy"]
    if loaded.model != model:
        raise ValueError("Staged model mismatch")
    values = []
    for r in test:
        forecast = loaded.predict(r["x"], loaded.model["weights"])
        y = r["y"]
        best = max(range(len(y)), key=forecast.__getitem__)
        values.append(
            [
                max(y) - y[0],
                max(y) - y[best],
                float(y[0] == max(y)),
                float(y[best] == max(y)),
                float(best != 0),
                np.mean(np.abs(np.array(y) - forecast)),
            ]
        )
    metrics = dict(
        zip(
            [
                "expert_regret",
                "prior_regret",
                "expert_agreement",
                "prior_agreement",
                "changed",
                "mae",
            ],
            np.mean(values, axis=0).tolist(),
            strict=True,
        )
    )
    report = {
        "train": len(train_rows),
        "holdout": len(test),
        "held_matches": sorted({r["episode"] for r in test}),
        "metrics": metrics,
        "contexts": Counter(r["context"] for r in data),
    }
    (OUT / "battery-validation.json").write_text(json.dumps(report, indent=2))
    print("VALIDATION", json.dumps(report))


def main():
    deadline = time.monotonic() + 2320
    OUT.mkdir(exist_ok=True)
    subprocess.run([sys.executable, "tools/build_card_table.py"], check=True)
    run_matches.load_engine()
    counts = Counter()
    data = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "shared"
        battery_shared.stage(folder)
        path = str(folder / "main.py")
        ns = run_matches.load_like_kaggle(path)
        cfg = {"__raw_path__": path}
        ns["agent_folder"](cfg)
        k.TIMEOUT = 45
        matches = 0
        episodes = k.list_episodes(SUB)
        print("LISTED", len(episodes))
        for e in episodes[:45]:
            ep = e["id"]
            if matches >= 14 or time.monotonic() > deadline:
                break
            if ep == "131215265" or ep in {r["episode"] for r in data}:
                continue
            try:
                k.kaggle("replay", ep, "-p", tmp)
                replay = json.loads(Path(tmp, f"episode-{ep}-replay.json").read_text())
                seat = k.our_seat(replay, SUB, TEAMS)
                if seat is None:
                    continue
                record, games = k.episode_record(ep, replay, seat, keep_input=True)
                if record["opponent"] in TEAMS or record["our_status"] != "DONE":
                    continue
            except Exception as exc:  # noqa: BLE001 - reject this example and record the error
                print("SKIP", ep, type(exc).__name__)
                continue
            batch = collect(ns, cfg, ep, seat, games, counts)
            if batch:
                matches += 1
                data.extend(batch)
                with (OUT / "battery-targets.jsonl").open("a") as f:
                    for item in batch:
                        print(json.dumps(item, allow_nan=False), file=f)
            print("TARGETS", matches, len(batch), len(data), dict(counts))
        train(data, folder)


if __name__ == "__main__":
    main()
