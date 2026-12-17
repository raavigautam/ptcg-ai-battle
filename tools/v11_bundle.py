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
        sys.exit(f"index.json's modal list for {attacker} differs from {folder}/deck.csv")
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
        if not entry:
            errors.append(f"index.json has no entry for our attacker {attacker}")
        else:
            if entry.get("modal") and sorted(entry["modal"]) != sorted(deck):
                errors.append("index.json's modal list for our attacker isn't deck.csv")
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
    nm = sub.add_parser("names")
    nm.add_argument("--folder", type=Path, default=ROOT / "agent")
    a = ap.parse_args()
    if a.cmd == "names":
        return names(a.folder)
    if a.cmd == "vendor":
        vendor(a.src, a.folder, a.policy)
        return 0
    return check(a.folder, a.allow_missing)


if __name__ == "__main__":
    sys.exit(main())
