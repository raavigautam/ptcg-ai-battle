"""agents/move_pilot (v11 step 0's pilots): loads like a Kaggle agent, picks its deck's model, never errs."""

import json
import shutil
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))
import policy_features as pf
import test_policy_model as tpm
import train_deck_policy as tdp
from run_matches import load_like_kaggle

SRC = ROOT / "agents" / "move_pilot"
HELPERS = ("policy_model.py", "policy_features.py", "value_features.py", "value_model.py", "search_core.py")


def setup_function():
    tpm.setup_function()


def teardown_function():
    tpm.teardown_function()


def test_helpers_match_agent_copies():
    """The models are trained on agent/policy_features.py: the pilot must compute the same features."""
    for name in HELPERS:
        assert (SRC / name).read_bytes() == (ROOT / "agent" / name).read_bytes(), f"re-copy agent/{name}"


def make_folder(tmp_path, deck, with_models=True):
    """A pilot folder as field_check.sh builds it: this pilot, a deck, the card table and move_models/."""
    d = tmp_path / "pilot"
    shutil.copytree(SRC, d, ignore=shutil.ignore_patterns("deck.csv", "__pycache__", "value_weights.npz"))
    (d / "deck.csv").write_text("\n".join(map(str, deck)) + "\n")
    (d / "card_table.json").write_text(json.dumps({"cards": {str(k): v for k, v in tpm.TABLE.items()},
                                                   "attacks": {str(k): v for k, v in tpm.ATTACKS.items()}}))
    if with_models:
        mm = d / "move_models"
        mm.mkdir()
        np.savez(mm / "arch-1.npz", **expert(seed=0))
        np.savez(mm / "generic.npz", **expert(seed=1, anti=True))
        (mm / "index.json").write_text(json.dumps({"generic": "generic.npz", "decks": {
            "1": {"weights": "arch-1.npz", "own_model": True}, "2": {"weights": "generic.npz", "own_model": False}}}))
    return d


def expert(seed, anti=False):
    """A small policy trained to attach to the Active (anti: to the bench), so the file used shows."""
    import random
    from types import SimpleNamespace
    rng = random.Random(seed)
    rows = []
    for k in range(200):
        o = tpm.position()
        opts = o["select"]["option"]
        rng.shuffle(opts)
        area = pf.A_BENCH if anti else pf.A_ACTIVE
        label = next(i for i, x in enumerate(opts) if x.get("type") == pf.T_ATTACH and x.get("inPlayArea") == area)
        rows.append(tdp.record(o, label, None, 0, tdp.SRC_KAGGLE, k))
    S, O, seg, T, meta = tdp.featurize(rows)
    args = SimpleNamespace(hidden="16", epochs=30, batch=32, lr=3e-3, l2=0.0, patience=30, seed=seed)
    idx = np.arange(len(S))
    net, norms = tdp.train(S, O, seg, T, meta["w"], idx, idx[:20], args, np.random.default_rng(seed))
    return tdp.export(net, norms, [1] * 60)


def load(d):
    env = load_like_kaggle(str(d / "main.py"))
    assert env["__agent__"].__name__ == "agent"
    return env


def attach_target(o, choice):
    return o["select"]["option"][choice[0]].get("inPlayArea")


def test_plays_its_attackers_model(tmp_path):
    d = make_folder(tmp_path, [1] * 4 + [3] * 56)  # main attacker 1 (2 prizes)
    env = load(d)
    cfg = {"__raw_path__": str(d / "main.py")}
    assert env["agent"]({"select": None}, cfg) == [1] * 4 + [3] * 56
    o = tpm.position()
    choice = env["agent"](o, cfg)
    assert attach_target(o, choice) == pf.A_ACTIVE and env["LAST_REASON"] == "model arch-1"


def test_unknown_or_held_out_deck_plays_generic(tmp_path):
    d = make_folder(tmp_path, [6] * 4 + [3] * 56)  # attacker 6: not in the index
    env = load(d)
    cfg = {"__raw_path__": str(d / "main.py")}
    o = tpm.position()
    choice = env["agent"](o, cfg)
    assert attach_target(o, choice) == pf.A_BENCH and env["LAST_REASON"] == "model generic"


def test_without_models_falls_back_and_stays_legal(tmp_path):
    d = make_folder(tmp_path, [1] * 4 + [3] * 56, with_models=False)
    env = load(d)
    cfg = {"__raw_path__": str(d / "main.py")}
    o = tpm.position()
    choice = env["agent"](o, cfg)
    assert env["is_valid"](choice, o["select"]) and env["LAST_REASON"].startswith("generic fallback")


def test_multi_pick_uses_a_legal_count(tmp_path):
    d = make_folder(tmp_path, [1] * 4 + [3] * 56)
    env = load(d)
    cfg = {"__raw_path__": str(d / "main.py")}
    o = tpm.position()
    o["select"].update(minCount=0, maxCount=3, context=8)
    choice = env["agent"](o, cfg)
    assert env["is_valid"](choice, o["select"]) and "multi" in env["LAST_REASON"]


def test_go_first_and_broken_input_never_error(tmp_path):
    d = make_folder(tmp_path, [1] * 4 + [3] * 56)
    env = load(d)
    cfg = {"__raw_path__": str(d / "main.py")}
    sel = {"option": [{"type": 2}, {"type": 1}], "minCount": 1, "maxCount": 1, "context": 41}
    assert env["agent"]({"select": sel, "current": {"turn": 0}}, cfg) == [1]
    bad = {"select": {"option": [{}, {}], "minCount": 1, "maxCount": 1, "context": 0}, "current": None}
    assert env["agent"](bad, cfg) == [0]


@pytest.mark.skip(reason="v11.2: agent/move_policy.py loads v11 move models only; this test trains v9-format ones")
def test_move_policy_hook_for_rollouts(tmp_path):
    """tools/move_policy.py: the same model choice as the pilot, for step 1's turn_regret rollouts."""
    import move_policy
    d = make_folder(tmp_path, [1] * 4 + [3] * 56)
    import cards
    import value_features as vf
    vf._table = dict(tpm.TABLE)
    cards._table = dict(tpm.TABLE)  # v11.2: agent/move_policy.py reads cards through agent/cards.py
    mp = move_policy.MovePolicy(d / "move_models")
    assert mp.file_for([1] * 4 + [3] * 56) == "arch-1.npz" and mp.file_for([6] * 4 + [3] * 56) == "generic.npz"
    o = tpm.position()
    assert attach_target(o, mp.choose(o, [1] * 4 + [3] * 56)) == pf.A_ACTIVE
    assert attach_target(o, mp.policy_for([6] * 4 + [3] * 56)(o)) == pf.A_BENCH
    o["select"].update(minCount=0, maxCount=3, context=8)
    c = mp.choose(o, [1] * 4 + [3] * 56)
    assert len(c) <= 3 and len(set(c)) == len(c)
