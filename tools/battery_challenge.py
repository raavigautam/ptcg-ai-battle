"""Stage the playbook as a separate agent and run a paired transfer check."""

import gzip
import json
import random
import shutil
import sys
from collections import Counter
from pathlib import Path

import battery_pilot

PILOT = "20261219-152801_9ae597d1-c454-4f"


SEED = 11405


def direct_damage(logs, attack, target):
    """Require a complete attack window ending at the turn boundary."""
    if target is None:
        return False
    hit = ended = False
    for event in reversed(logs or []):
        kind = event.get("type")
        if kind == 3:
            if ended:
                return False
            ended = True
        elif kind == 15:
            return (
                ended
                and hit
                and event.get("cardId") == 747
                and event.get("attackId") == attack
            )
        elif ended and kind == 16 and event.get("cardId") == target:
            hit |= (event.get("value") or 0) < 0
    return False


def observe_attacks(lines):
    """Infer an ID only from an observed change before the opponent's first main action."""
    pending = None
    for line in lines:
        if line["event"] not in ("final", "decision"):
            continue
        obs = line["obs"]
        sel = obs.get("select") or {}
        if sel.get("context") != 0 and line["event"] != "final":
            continue
        st = obs["current"]
        if pending:
            attack, seat, before, hp, serial, target_id = pending
            after = st["players"][seat]
            delta = (
                sum(
                    (m.get("energies") or []).count(5) for m in after.get("bench") or []
                )
                - before
            )
            target = (st["players"][1 - seat].get("active") or [{}])[0] or {}
            if delta >= 2:
                yield "spread", attack
            elif (
                serial is not None
                and target.get("serial") == serial
                and target.get("hp", hp) < hp
                and target.get("id") == target_id
                and direct_damage(obs.get("logs"), attack, target_id)
            ):
                yield "damage", attack
            pending = None
        if line["event"] == "final":
            continue
        seat = line["player"]
        pl = st["players"][seat]
        if (pl.get("active") or [{}])[0].get("id") != 747:
            continue
        for i in line["choice"]:
            o = sel["option"][i]
            if o["type"] == 13 and isinstance(o.get("attackId"), int):
                target = (st["players"][1 - seat].get("active") or [{}])[0] or {}
                pending = (
                    o["attackId"],
                    seat,
                    sum(
                        (m.get("energies") or []).count(5)
                        for m in pl.get("bench") or []
                    ),
                    target.get("hp", 0),
                    target.get("serial"),
                    target.get("id"),
                )


def identify(counts):
    mapping = {}
    for effect in ("spread", "damage"):
        ids = {k for (e, k), v in counts.items() if e == effect and v}
        if len(ids) == 1:
            key = next(iter(ids))
            if counts[effect, key] >= 2 and not any(
                k == key and e != effect for e, k in counts
            ):
                mapping[effect] = key
    return mapping


def learn_ids():
    import os

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from railway.upload_results import client

    s3 = client()
    bucket = os.environ["S3_BUCKET"]
    counts = Counter()
    for page in s3.get_paginator("list_objects_v2").paginate(
        Bucket=bucket, Prefix=f"runs/{PILOT}/replays/"
    ):
        for obj in page.get("Contents", []):
            if not obj["Key"].endswith(".jsonl.gz"):
                continue
            body = s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"]
            try:
                with gzip.GzipFile(fileobj=body) as f:
                    counts.update(observe_attacks(json.loads(x) for x in f))
            finally:
                body.close()
    print("Gardevoir evidence", dict(counts), flush=True)
    return identify(counts)


HOOK = """
import battery_plan
_donor_choice = policy_choice
_BATTERY_IDS = MAP_PLACEHOLDER

def policy_choice(obs):
    choice, reason = _donor_choice(obs)
    if policy_features is None:
        return choice, reason
    sel = obs["select"]
    order = list(choice) + [i for i in range(len(sel["option"])) if i not in choice]
    proposed = battery_plan.proposal(obs, order, policy_features, _BATTERY_IDS)
    if proposed is not None and is_valid(proposed[0], sel):
        return proposed[0], "battery policy: " + proposed[1]
    return choice, reason

"""


def install(folder, ids):
    shutil.copyfile("agents/battery/battery_plan.py", folder / "battery_plan.py")
    main = folder / "main.py"
    source = main.read_text()
    anchor = "def agent(obs: dict, configuration=None)"
    if source.count(anchor) != 1 or "_donor_choice" in source:
        raise ValueError("Unexpected baseline entrypoint")
    main.write_text(
        source.replace(anchor, HOOK.replace("MAP_PLACEHOLDER", repr(ids)) + anchor)
    )


def blank_loss(lines, game):
    """One descriptive stage per loss plus independently observed milestones."""
    if "blank" not in game["flags"]:
        return None
    seat = lines[-1]["a_seat"]
    offered = chosen = None
    step = -1
    for row in lines:
        if row["event"] not in ("decision", "final"):
            continue
        step += 1
        if row["event"] != "decision" or row["player"] != seat:
            continue
        sel = row["obs"]["select"]
        if sel["context"] != 0:
            continue
        for i, option in enumerate(sel["option"]):
            if option["type"] == 13:
                if offered is None:
                    offered = step
                if i in row["choice"] and chosen is None:
                    chosen = step
    stage = (
        "attack_selected"
        if chosen is not None
        else "offered_never_selected"
        if offered is not None
        else "never_offered"
    )
    return {
        "stage": stage,
        "first_offer": offered,
        "first_attack": chosen,
        "milestones": game["flags"],
        "unused_options": game["misses"],
    }


def audit():
    # One block is both seats for a given engine seed, across both arms.
    from dashboard.playbook import aggregate, inspect_game

    blocks = []
    result = {}
    losses = {}
    for arm in json.loads(Path("logs/battery-pilot.json").read_text()):
        outcomes = {}
        blanks = losses[arm["arm"]] = {}
        games = []
        for path in sorted(Path(arm["summary"]["replays"]).glob("*.jsonl.gz")):
            with gzip.open(path, "rt") as stream:
                lines = [json.loads(line) for line in stream]
            match = int(path.name.split("_")[0][1:])
            row = lines[-1]
            value = (
                0 if row["winner"] == 2 else 1 if row["winner"] == row["a_seat"] else -1
            )
            outcomes[match] = outcomes.get(match, 0) + value
            stem = path.name.split(".")[0]
            game = inspect_game(lines)
            games.append((stem, game))
            loss = blank_loss(lines, game)
            if loss:
                blanks[stem] = loss
        if set(outcomes) != set(range(24)):
            raise ValueError("missing paired matches")
        scores = [
            1 if outcomes[k] > 0 else 0.5 if outcomes[k] == 0 else 0 for k in range(24)
        ]
        blocks.append([(scores[i] + scores[i + 1]) / 2 for i in range(0, 24, 2)])
        result[arm["arm"]] = aggregate(games)["counts"]
        result[arm["arm"]]["blank_stages"] = dict(
            Counter(x["stage"] for x in blanks.values())
        )
    Path("logs/zero-prize.json").write_text(json.dumps(losses))
    differences = [b - a for a, b in zip(*blocks, strict=True)]
    rng = random.Random(SEED)
    samples = sorted(sum(rng.choices(differences, k=12)) / 12 for _ in range(10000))
    result["paired_delta"] = {
        "mean": sum(differences) / 12,
        "bootstrap95": [samples[249], samples[9749]],
        "blocks": differences,
    }
    Path("logs/playbook-check.json").write_text(json.dumps(result))
    print("PLAYBOOK", json.dumps(result), flush=True)


def main():
    ids = learn_ids()
    print("Verified attack mapping", ids, flush=True)

    def stage(folder, name):
        battery_pilot.prepare(folder, False)
        if name == "battery-playbook":
            install(folder, ids)

    battery_pilot.main(
        plan=[
            (name, 24, SEED, 0.025) for name in ("battery-original", "battery-playbook")
        ],
        stage=stage,
    )


if __name__ == "__main__":
    main()
    audit()
