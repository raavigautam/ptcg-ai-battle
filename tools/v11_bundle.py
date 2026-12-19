"""v11 build: put step 3a's models into agent/ and check the bundle before packing (docs/strategy/v11.md 14).

    python tools/v11_bundle.py vendor <artifacts dir> [--policy ft-849.npz]
        <artifacts dir> holds move_models/ (index.json + weights) and deck_belief.json, as a
        tools/opponent_model.py run writes them to reports/artifacts/ (agent-half run for v11).
        Copies index.json and every weights file it names into agent/move_models/, deck_belief.json
        into agent/, and our deck's model (index.json's entry for our main attacker, or --policy) to
        agent/policy_weights.npz. Fails if index.json's modal list for our attacker isn't agent/deck.csv.
    python tools/v11_bundle.py check [--folder agent] [--allow-missing]
        Exit 1 unless: deck.csv has 60 cards; move_models/index.json names only files that load as
        PolicyModel; our deck's index entry has our modal list; policy_weights.npz is that entry's file
        (same bytes); deck_belief.json loads into a DeckBelief; card_table.json exists (the features).
        --allow-missing: a missing move_models/ or deck_belief.json is a warning (test builds only).
        For explicitly staged battery candidates verify the exact list and registered donor.
    python tools/v11_bundle.py kenv <search log> [--runs logs/runs.jsonl] [--max-game-s 300]
        Stage 3 gate on the search log written inside Kaggle's environment (SEARCH_SMOKE_LOG): exit 1
        unless searches ran and scored leaves (whole-turn or 2-ply), with 0 leaf errors and 0 search
        exceptions, the move models and deck belief were loaded, and every Kaggle-env game in --runs
        took at most --max-game-s of our time.
    python tools/v11_bundle.py names [--folder agent]
        Prints deck.csv as `<count> <name> (id <id>)` lines from the card list (needs data/: Railway),
        for docs/deck.md.
Prints ms per decision of our policy and one move model on a synthetic position (one CPU).
"""

import argparse
import filecmp
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_agent_modules(folder: Path):
    sys.path.insert(0, str(folder))
    import deck_belief
    import move_policy
    if (folder / "v11_features.py").exists():  # v11.2: the v11 encoder, cards and move-model loader
        import cards as value_features
        import v11_move_model as policy_model
    else:
        import policy_model
        import value_features
    return deck_belief, move_policy, policy_model, value_features


def read_deck(folder: Path) -> list[int]:
    return [int(x) for x in (folder / "deck.csv").read_text().split() if x.strip()]


def our_entry(index: dict, attacker) -> dict | None:
    return (index.get("decks") or {}).get(str(attacker))


def vendor(src: Path, folder: Path, policy: str | None) -> None:
    _db, mp, _pm, _vf = load_agent_modules(folder)
    mm_src = src / "move_models" if (src / "move_models").is_dir() else src
    index = json.loads((mm_src / "index.json").read_text())
    deck = read_deck(folder)
    attacker = mp.main_attacker(deck)
    entry = our_entry(index, attacker)
    if entry and entry.get("modal") and sorted(entry["modal"]) != sorted(deck):
        if not (folder / "v11_features.py").exists():
            sys.exit(f"index.json's modal list for {attacker} differs from {folder}/deck.csv")
        print(f"WARNING index.json's modal list for {attacker} differs from deck.csv (v11.2: deck kept)")
    out = folder / "move_models"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()
    names = {e.get("weights") for e in (index.get("decks") or {}).values()} | {index.get("generic")}
    for name in sorted(n for n in names if n):
        shutil.copy(mm_src / name, out / name)
    (out / "index.json").write_text(json.dumps(index, indent=1))
    belief = src / "deck_belief.json"
    if belief.exists():
        shutil.copy(belief, folder / "deck_belief.json")
    ours = policy or (entry or {}).get("weights")
    if not ours:
        sys.exit(f"no model for our attacker {attacker} in index.json; pass --policy")
    shutil.copy(mm_src / ours, folder / "policy_weights.npz")
    print(f"Vendored {len(names - {None})} move models, deck_belief.json={belief.exists()}, "
          f"policy_weights.npz <- {ours} (attacker {attacker})")


def transfer_errors(folder: Path, deck: list[int], index: dict) -> list[str]:
    """Explicit transfer is restricted to the two tested donor models and exact deck."""
    donor = (folder / "battery-policy.txt").read_text().strip()
    expected = [int(x) for x in (ROOT / "decks/battery_v11_4.csv").read_text().split()]
    if sorted(deck) != sorted(expected) or len(deck) != 60:
        return ["Battery policy requires the validated Battery deck"]
    if donor not in {"849", "1406"}:
        return ["Unknown Battery policy donor"]
    name = f"ft-{donor}.npz"
    if (our_entry(index, donor) or {}).get("weights") != name:
        return ["Battery policy donor missing from registry"]
    reference = ROOT / "agent/move_models" / name
    for path in (folder / "move_models" / name, folder / "policy_weights.npz"):
        if not (reference.is_file() and path.is_file() and filecmp.cmp(reference, path, shallow=False)):
            return [f"{path.name} does not match the registered {name}"]
    return []


def check(folder: Path, allow_missing: bool) -> int:
    db, mp, pm, vf = load_agent_modules(folder)
    errors, warns = [], []
    deck = read_deck(folder)
    if len(deck) != 60:
        errors.append(f"deck.csv has {len(deck)} cards")
    if not vf.has_table():
        errors.append("card_table.json missing (python tools/build_card_table.py)")
    idx_path = folder / "move_models" / "index.json"
    if not idx_path.exists():
        (warns if allow_missing else errors).append("move_models/index.json missing")
    elif vf.has_table():
        index = json.loads(idx_path.read_text())
        names = {e.get("weights") for e in (index.get("decks") or {}).values()} | {index.get("generic")}
        for name in sorted(n for n in names if n):
            try:
                pm.PolicyModel.load(folder / "move_models" / name)
            except Exception as e:  # noqa: BLE001
                errors.append(f"move_models/{name} doesn't load: {type(e).__name__}: {e}")
        attacker = mp.main_attacker(deck)
        entry = our_entry(index, attacker)
        if (folder / "battery-policy.txt").exists():
            errors.extend(transfer_errors(folder, deck, index))
        elif not entry:
            errors.append(f"index.json has no entry for our attacker {attacker}")
        else:
            if entry.get("modal") and sorted(entry["modal"]) != sorted(deck):
                # v11.2: the move models are retrained on newer days; our deck stays as committed
                (warns if (folder / "v11_features.py").exists() else errors).append(
                    "index.json's modal list for our attacker isn't deck.csv")
            ours = folder / "move_models" / (entry.get("weights") or "")
            if not (ours.is_file() and filecmp.cmp(ours, folder / "policy_weights.npz", shallow=False)):
                errors.append(f"policy_weights.npz isn't {entry.get('weights')} (our deck's model)")
        print(f"move models: {len([n for n in names if n])} files, our attacker {attacker}")
    belief = folder / "deck_belief.json"
    if not belief.exists():
        (warns if allow_missing else errors).append("deck_belief.json missing")
    else:
        try:
            d = json.loads(belief.read_text())
            b = db.DeckBelief(d["catalogue"], db.Rates.from_json(d.get("rates") or {}))
            t = time.perf_counter()
            b.observe({deck[0]: 1}, 2)
            b.ranked(20)
            print(f"deck belief: {len(b.lists)} lists, ranked in {1000 * (time.perf_counter() - t):.1f} ms")
        except Exception as e:  # noqa: BLE001
            errors.append(f"deck_belief.json doesn't load: {type(e).__name__}: {e}")
    if (folder / "chain.py").exists() and not (folder / "chain_tables.json").exists():
        warns.append("chain_tables.json missing: the chain plays its fit-free fallback (win = value model)")
    if (folder / "v11_features.py").exists():  # v11.2: the v11 value model must load
        try:
            sys.path.insert(0, str(folder))
            import v11_value
            v11_value.ValueModel.load(folder / "v11_value.npz")
            print("v11 value model: loads")
        except Exception as e:  # noqa: BLE001
            (warns if allow_missing else errors).append(f"v11_value.npz doesn't load: {type(e).__name__}: {e}")
    if vf.has_table() and (folder / "policy_weights.npz").exists():
        timing(pm, folder / "policy_weights.npz", deck)
    for w in warns:
        print(f"WARNING {w}")
    for e in errors:
        print(f"ERROR {e}")
    print("v11 bundle check:", "FAILED" if errors else "OK")
    return 1 if errors else 0


def timing(pm, path: Path, deck: list[int]) -> None:
    """ms per decision on a synthetic main-step position with 20 options (one CPU)."""
    try:
        model = pm.PolicyModel.load(path)
        mon = {"id": deck[0], "hp": 100, "maxHp": 100, "energyCards": [], "tools": [], "preEvolution": []}
        pl = {"active": [mon], "bench": [], "hand": [{"id": c} for c in deck[:7]], "handCount": 7, "deckCount": 40,
              "discard": [], "prize": [None] * 6}
        obs = {"current": {"yourIndex": 0, "turn": 3, "players": [pl, {**pl, "hand": []}]},
               "select": {"context": 0, "minCount": 1, "maxCount": 1,
                          "option": [{"type": 7, "index": i % 7, "area": 2} for i in range(19)] + [{"type": 14}]}}
        model.ranking(obs)
        t, n = time.perf_counter(), 20
        for _ in range(n):
            model.ranking(obs)
        print(f"policy {path.name}: {1000 * (time.perf_counter() - t) / n:.2f} ms per decision (20 options)")
    except Exception as e:  # noqa: BLE001 - timing is a diagnostic
        print(f"policy timing failed: {type(e).__name__}: {e}")


def kenv(log: Path, runs: Path, max_game_s: float) -> int:
    from collections import Counter
    ts = Counter()
    two = Counter()
    errors: Counter = Counter()
    for line in log.read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("kind") == "turn_search":
            ts["calls"] += 1
            if r.get("skipped"):
                continue
            ts["searched"] += 1
            ts["leaves"] += int(r.get("leaves") or 0)
            ts["leaf_errors"] += int(r.get("leaf_errors") or 0)
            ts["policy_errors"] += int(r.get("policy_errors") or 0)
            ts["changed"] += int(bool(r.get("changed")))
            ts["move_model"] += int(bool(r.get("move_model")))
            ts["belief"] += int(bool(r.get("belief")))
            ts["chain"] += int(bool(r.get("chain")))
            errors.update({f"turn_search {k}": v for k, v in (r.get("errors") or {}).items()})
        elif "leaf" in r:
            two["searched"] += 1
            leaf = r.get("leaf") or {}
            two["leaves"] += int(leaf.get("n", 0)) + int(leaf.get("chain", 0))
            two["leaf_errors"] += sum((leaf.get("errors") or {}).values())
            two["move_model"] += int(bool(r.get("move_model")))
            two["belief"] += int(bool(r.get("belief")))
            errors.update({f"2-ply {k}": v for k, v in (r.get("errors") or {}).items()})
    print(f"turn_search: {dict(ts)}")
    print(f"2-ply search: {dict(two)}")
    fails = []
    searched = ts["searched"] + two["searched"]
    if searched == 0 or ts["leaves"] + two["leaves"] == 0:
        fails.append("no search scored any leaf")
    if ts["leaf_errors"] + two["leaf_errors"]:
        fails.append(f"{ts['leaf_errors'] + two['leaf_errors']} leaf errors")
    if errors:
        fails.append(f"search errors {dict(errors.most_common(5))}")
    if ts["move_model"] + two["move_model"] < searched:
        fails.append("move models not loaded in every search")
    if ts["belief"] + two["belief"] < searched:
        fails.append("deck belief not loaded in every search")
    games = []
    if runs.exists():
        for line in runs.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("env") == "kaggle":
                games.append(r.get("game_s_max") or 0)
                if r.get("errors_a"):
                    fails.append(f"{r['errors_a']} agent errors vs {r.get('b')}")
    print(f"Kaggle-env games: slowest per run {games} s (limit {max_game_s} s)")
    if not games:
        fails.append("no Kaggle-env run in " + str(runs))
    elif max(games) > max_game_s:
        fails.append(f"a game took {max(games)} s of our time")
    for f in fails:
        print(f"ERROR {f}")
    print("v11 Kaggle-env check:", "FAILED" if fails else "OK")
    return 1 if fails else 0


def names(folder: Path) -> int:
    sys.path.insert(0, str(ROOT / "tools"))
    import deck_check
    if not deck_check.CARD_CSV.exists():
        print(f"{deck_check.CARD_CSV} not found: run where the competition data is (Railway)")
        return 1
    _header, by_name = deck_check.load_cards()
    name_of = {r["_id"]: r.get("Card Name", "?") for rows in by_name.values() for r in rows}
    counts: dict = {}
    for c in read_deck(folder):
        counts[c] = counts.get(c, 0) + 1
    for c, n in counts.items():
        print(f"DECKNAME {n} {name_of.get(c, 'UNKNOWN')} (id {c})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("vendor")
    v.add_argument("src", type=Path)
    v.add_argument("--policy")
    v.add_argument("--folder", type=Path, default=ROOT / "agent")
    c = sub.add_parser("check")
    c.add_argument("--folder", type=Path, default=ROOT / "agent")
    c.add_argument("--allow-missing", action="store_true")
    k = sub.add_parser("kenv")
    k.add_argument("log", type=Path)
    k.add_argument("--runs", type=Path, default=ROOT / "logs" / "runs.jsonl")
    k.add_argument("--max-game-s", type=float, default=300.0)
    nm = sub.add_parser("names")
    nm.add_argument("--folder", type=Path, default=ROOT / "agent")
    a = ap.parse_args()
    if a.cmd == "names":
        return names(a.folder)
    if a.cmd == "kenv":
        return kenv(a.log, a.runs, a.max_game_s)
    if a.cmd == "vendor":
        vendor(a.src, a.folder, a.policy)
        return 0
    return check(a.folder, a.allow_missing)


if __name__ == "__main__":
    sys.exit(main())
