"""Private Railway comparison on the owner's first reviewed Battery match."""

import gzip
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import battery_expert
import battery_guard
import kaggle_episodes as k
import narrate
import run_matches

RUN = "20261220-044602_da9aeebd-38c4-4a"
GROUP = "20261220-044602_kaggle-ladder-60139876"
EP = "131215265"
# note index -> decision index, intent. Interpretations, not literal owner labels.
CASES = [
    {
        27: (27, "find Metang"),
        29: (28, "evolve Benched Beldum"),
        33: (33, "avoid second Drilbur"),
        42: (42, "defer second Mega"),
        48: (48, "play Boss"),
        72: (72, "gust Meganium"),
        76: (75, "find Gardevoir"),
    },
    {
        6: (2, "lead Heatran"),
        10: (2, "lead Heatran"),
        49: (48, "avoid two Drilbur"),
        66: (65, "find Lillie"),
        75: (65, "find Switch"),
        81: (81, "play Boss"),
        88: (87, "promote Excadrill"),
        101: (87, "promote Excadrill"),
        102: (101, "use Maximum Drilling"),
    },
]
ATTACKS = {
    1747: "Undermine",
    1748: "Maximum Drilling",
    1078: "Overflowing Wishes",
    1079: "Mega Symphonia",
    928: "Metal Stomp",
    1715: "Call for Family",
    149: "Steel Burst",
}


def labels(obs, features):
    sel = obs["select"]
    st = obs["current"]
    me = st["yourIndex"]

    def name(area, index, seat):
        c = features.card_at(obs, area, index, seat)
        return narrate.name(c["id"]) if c and c.get("id") else None

    result = []
    for o in sel["option"]:
        owner = o.get("playerIndex")
        owner = me if owner is None else owner
        try:
            text = narrate.describe_option(o, st, me)
        except (TypeError, IndexError, KeyError):
            text = narrate.OPTION.get(o["type"], "Choice")
        kind = o["type"]
        if kind in (3, 5, 10) and owner == me:
            label = name(o.get("area"), o.get("index"), me)
            if label:
                text = (
                    narrate.OPTION[kind]
                    + " "
                    + label
                    + " ("
                    + narrate.AREA.get(o.get("area"), "?")
                    + ")"
                )
        if kind in (8, 9):
            target = (
                name(o.get("inPlayArea"), o.get("inPlayIndex"), me)
                if o.get("inPlayArea") in (4, 5)
                else None
            )
            if kind == 9:
                src = name(2, o.get("index"), me) if sel["context"] == 0 else None
                text = (
                    "EVOLVE "
                    + (src or "")
                    + " → "
                    + narrate.AREA.get(o.get("inPlayArea"), "?")
                )
            if target:
                text += " · " + target
        if kind == 13 and o.get("attackId") in ATTACKS:
            text = "ATTACK " + ATTACKS[o["attackId"]]
        result.append(text)
    return result


def compare(folder, games, stage):
    stage(folder)
    path = str(folder / "main.py")
    ns = run_matches.load_like_kaggle(path)
    agent = ns["__agent__"]
    cfg = {"__raw_path__": path}
    agent({"select": None}, cfg)
    ns["agent_folder"](cfg)
    result = {}
    for game, rows in enumerate(games):
        if game:
            ns["start_game"]()
        targets = {idx for idx, _ in CASES[game].values()}
        detail = {}
        for j, row in enumerate(x for x in rows if x["event"] == "decision"):
            if row["player"] != 0:
                continue
            obs = row["obs"]
            # Keep history aligned with the observed game. Only search reviewed roots.
            if j in targets:
                choice, reason = ns["choose"](obs)
            else:
                ns["new_game"](obs)
            ns["note_seen"](obs)
            opts = labels(obs, ns["policy_features"])
            detail[j] = {"options": opts, "played": row["choice"]}
            if j not in targets:
                continue

            def desc(picks, opts=opts):
                return " + ".join(opts[i] for i in picks) or "No selection"

            item = detail[j]
            item.update(default=desc(choice), reason=reason, actual=desc(row["choice"]))
            if ns["turn_searchable"](obs):
                found, info = ns["run_turn_search"](obs, cfg, choice, 4)
                item["diagnostics"] = {
                    key: info[key]
                    for key in (
                        "objective",
                        "damage_arms",
                        "cands",
                        "means",
                        "worlds",
                        "fresh_pairs",
                        "guard",
                        "ms",
                        "skipped",
                        "errors",
                        "leaf_errors",
                        "policy_errors",
                        "invalid",
                        "confirmation",
                    )
                    if key in info
                }
                if (
                    not (
                        info.get("errors")
                        or info.get("leaf_errors")
                        or info.get("policy_errors")
                        or info.get("skipped")
                    )
                    and found is not None
                ):
                    item.update(search=desc(found), worlds=info.get("worlds"))
            print(
                "CHOICE",
                folder.name,
                game,
                j,
                item["actual"],
                item["default"],
                item.get("search"),
                item.get("worlds"),
            )
            print("LEGAL", game, j, opts) if folder.name == "candidate" else None
        result[game] = detail
    return result


def main():
    from railway.upload_results import client

    s3 = client()
    bucket = os.environ["S3_BUCKET"]
    subprocess.run([sys.executable, "tools/build_card_table.py"], check=True)
    run_matches.load_engine()
    stems = [f"ep{EP}_g{i}_aseat0" for i in range(2)]

    def read(key):
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read()

    saved = [
        [
            json.loads(line)
            for line in gzip.decompress(
                read(f"runs/{RUN}/replays/{GROUP}/{stem}.jsonl.gz")
            ).splitlines()
        ]
        for stem in stems
    ]
    games = saved
    with tempfile.TemporaryDirectory() as tmp:
        try:
            k.kaggle("replay", EP, "-p", tmp)
            raw = json.loads(Path(tmp, f"episode-{EP}-replay.json").read_text())
            _, rebuilt = k.episode_record(EP, raw, 0, keep_input=True)
            candidate = [g["lines"] for g in rebuilt]

            def history(game):
                return [
                    (r["player"], r["choice"], r["obs"]["select"])
                    for r in game
                    if r["event"] == "decision"
                ]

            if list(map(history, candidate)) == list(map(history, saved)):
                games = candidate
        except Exception as exc:  # noqa: BLE001 - saved positions remain available
            print("REPLAY_INPUT_UNAVAILABLE", type(exc).__name__)
        print("REBUILT", games is not saved)
        baseline = compare(Path(tmp) / "control", games, battery_guard.stage)
        expert = compare(Path(tmp) / "candidate", games, battery_expert.stage)
    for g, stem in enumerate(stems):
        notes = {}
        for j, (idx, goal) in CASES[g].items():
            note = json.loads(read(f"reviews/v1/{RUN}/{GROUP}/{stem}/{j}.json"))
            if note["played"] != expert[g][j]["played"]:
                raise ValueError("Review mismatch")
            notes[j] = {"start": idx, "goal": goal}
        report = {
            "steps": expert[g],
            "control": {i: baseline[g][i] for i, _ in CASES[g].values()},
            "notes": notes,
        }
        body = json.dumps(report).encode()
        Path("logs", stem + ".json").write_bytes(body)
        s3.put_object(
            Bucket=bucket,
            Key=f"review-audits/v116/{RUN}/{GROUP}/{stem}.json",
            Body=body,
            ContentType="application/json",
        )
        print("AUDIT", stem, len(notes), len(report["control"]))


if __name__ == "__main__":
    main()
