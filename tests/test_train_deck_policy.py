"""v9 step 2 (docs/strategy/v9.md): the policy training pipeline on synthetic data."""

import gzip
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))
import policy_features as pf
import policy_model as pm
import test_policy_model as tpm
import train_deck_policy as tdp
import value_features as vf


def setup_function():
    tpm.setup_function()


def teardown_function():
    tpm.teardown_function()


def args(**kw):
    base = {"hidden": "16", "epochs": 30, "batch": 32, "lr": 3e-3, "l2": 0.0, "patience": 30, "val_frac": 0.25,
            "seed": 0, "temp": 100.0, "count_hidden": "8"}
    return SimpleNamespace(**{**base, **kw})


def synthetic(n=300, seed=0):
    """Positions whose options are shuffled; the 'expert' always attaches to the Active."""
    rng = random.Random(seed)
    rows = []
    for k in range(n):
        o = tpm.position()
        opts = o["select"]["option"]
        rng.shuffle(opts)
        label = next(i for i, x in enumerate(opts) if x.get("type") == pf.T_ATTACH and x.get("inPlayArea") == pf.A_ACTIVE)
        rows.append(tdp.record(o, label, None, 0, tdp.SRC_KAGGLE, k))
    return rows


def test_trainer_learns_a_simple_expert_and_the_export_matches_the_shipped_model(tmp_path, monkeypatch):
    monkeypatch.setattr(tdp, "OUT", tmp_path)
    path = tdp.fit(synthetic(), args(), [1] * 60, "test")
    rep = json.loads((tmp_path / "policy_report.json").read_text())["held_out"]["all"]
    assert rep["top1"] > 0.9 and rep["base_n"] == rep["n"]
    m = pm.PolicyModel.load(path)
    o = tpm.position()
    assert m.ranking(o)[0] == 0  # attach to the Active
    assert (tmp_path / "policy_report.md").read_text().startswith("# v9/v10 policy training report")


def test_softmax_target_puts_mass_on_searched_options_only():
    t = tdp.softmax_target([2, 0, 5], {"2": 100.0, "0": 0.0, "5": -50.0}, 6, 100.0)
    assert abs(sum(t) - 1) < 1e-9 and t[1] == t[3] == t[4] == 0 and t[2] > t[0] > t[5]
    assert tdp.softmax_target([2], {"2": 1.0}, 6, 100.0) is None


def test_mode_b_reads_search_records_from_replays(tmp_path):
    o = tpm.position()
    lines = [{"event": "start", "decks": [[1] * 60, [2] * 60]},
             {"event": "decision", "player": 0, "choice": [6], "obs": o,
              "search": {"cands": [6, 0, 7], "means": {"6": 10.0, "0": 300.0, "7": -900.0}, "v6": 6, "worlds": 5}},
             {"event": "decision", "player": 0, "choice": [6], "obs": o},  # not searched: no teacher
             {"event": "decision", "player": 0, "choice": [6], "obs": o,
              "search": {"cands": [6, 0], "means": {"6": 1.0, "0": 2.0}, "v6": 6, "worlds": 1}}]  # too few worlds
    d = tmp_path / "run"
    d.mkdir()
    with gzip.open(d / "m0001_g0_aseat0.jsonl.gz", "wt") as f:
        for ln in lines:
            f.write(json.dumps(ln) + "\n")
    rows = tdp.mode_b_replays([d], 100.0, 2)
    assert len(rows) == 1 and rows[0]["label"] == 0 and rows[0]["base"] == 6 and rows[0]["src"] == tdp.SRC_SELFPLAY


def kaggle_replay(our_deck, other_deck, names=("Them", "Other")):
    """Two seats; seat 0 plays `our_deck`. One decision by seat 0, then the game ends."""
    o = tpm.position()
    o["current"]["round"] = 1
    final = {"current": {**o["current"], "result": 0}, "logs": []}
    steps = [[{"status": "ACTIVE", "observation": {"visualize": [final]}, "action": None},
              {"status": "INACTIVE", "observation": {}, "action": None}],
             [{"status": "ACTIVE", "observation": o, "action": list(our_deck)},
              {"status": "INACTIVE", "observation": {}, "action": list(other_deck)}],
             [{"status": "DONE", "observation": {}, "action": [0]}, {"status": "DONE", "observation": {}, "action": None}]]
    return {"statuses": ["DONE", "DONE"], "info": {"TeamNames": list(names)}, "steps": steps}


def test_mode_a_keeps_only_seats_piloting_our_deck_and_not_our_team(monkeypatch):
    monkeypatch.setattr(tdp, "base_choice", lambda obs, deck: 3)
    ours, other = [1] * 50 + [2] * 10, [9] * 60
    rows, info = tdp.kaggle_decisions(kaggle_replay(ours, other), ours, 45, set(), 7)
    assert info["overlaps"] == [60, 0] and len(rows) == 1
    assert rows[0]["label"] == 0 and rows[0]["base"] == 3 and rows[0]["ep"] == 7
    rows, _ = tdp.kaggle_decisions(kaggle_replay(ours, other, names=("Bridgerunners", "x")), ours, 45, {"Bridgerunners"}, 7)
    assert rows == []
    rows, _ = tdp.kaggle_decisions(kaggle_replay(other, ours), ours, 45, set(), 7)
    assert rows == []  # seat 1 pilots our deck but made no decision here


def test_overlap_counts_copies():
    assert tdp.overlap([1, 1, 2, 3], [1, 2, 2, 4]) == 2


def test_featurize_drops_bad_records():
    rows = synthetic(3)
    rows.append({**rows[0], "label": 99})
    S, O, _seg, T, _meta = tdp.featurize(rows)
    assert len(S) == 3 and len(O) == 24 and T.sum() == 3 and vf.has_table()


def test_listwise_gradient_matches_finite_differences():
    rng = np.random.default_rng(3)
    net = tdp.Net([5, 4, 1], rng)
    X = rng.normal(size=(7, 5))
    local = np.array([0, 0, 0, 1, 1, 1, 1])
    T = np.array([0, 1, 0, 0.2, 0.8, 0, 0])
    w = np.array([1.0, 2.0])
    hs, p, _ = tdp.loss_and_probs(net, X, local, T, w, 2)
    dz = w[local] * (p * np.bincount(local, weights=T, minlength=2)[local] - T) / w.sum()
    gW, _ = net.grads(hs, dz)
    eps = 1e-6
    for layer in range(2):
        i, j = 1, 0
        net.W[layer][i, j] += eps
        up = tdp.loss_and_probs(net, X, local, T, w, 2)[2]
        net.W[layer][i, j] -= 2 * eps
        down = tdp.loss_and_probs(net, X, local, T, w, 2)[2]
        net.W[layer][i, j] += eps
        assert abs((up - down) / (2 * eps) - gW[layer][i, j]) < 1e-5


def test_anchors_match_our_line_without_the_whole_list():
    ours = [6] * 3 + [1] * 2 + [3] * 55  # card 1: a 2-prize Basic (stage 0 in TABLE), 6: a 1-prize Stage 1
    assert tdp.auto_anchors(ours) == [1]  # no evolved 2-prize line: the deck's Basic ex anchor it
    vf.table()[7] = [0, 280, 2, 2, 2, 250, 3, 3, 8, -1, -1, 0, 0, 0, 0, 0, -1]  # a Stage 2 ex
    ours = [7, 7] + ours[2:]
    assert tdp.auto_anchors(ours) == [7]
    variant = [7, 7] + [4] * 58  # same attacker, different everything else
    assert tdp.pilots(variant, ours, [7], 0) and not tdp.pilots([4] * 60, ours, [7], 0)
    assert not tdp.pilots(variant, ours, [7], 45)


def test_mode_a_records_are_compact_and_round_trip(tmp_path, monkeypatch):
    full = synthetic(20)
    small = [c for c in map(tdp.compact, full) if c is not None]
    assert small and all("obs" not in c and c["s"].dtype == np.float32 for c in small)
    a, b = tdp.featurize(full), tdp.featurize(small)
    assert np.allclose(a[0], b[0]) and np.allclose(a[1], b[1]) and (a[2] == b[2]).all()
    monkeypatch.setattr(tdp, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tdp, "ROOT", tmp_path)
    back = tdp.load([tdp.save(small, "x")])
    assert len(back) == len(small) and np.allclose(back[0]["o"], small[0]["o"])


def test_mode_a_learns_multi_card_picks_as_a_spread_target(monkeypatch):
    monkeypatch.setattr(tdp, "base_picks", lambda obs: [0, 1])
    ours, other = [1] * 50 + [2] * 10, [9] * 60
    rep = kaggle_replay(ours, other)
    o = rep["steps"][1][0]["observation"]
    o["select"].update(maxCount=3, minCount=0, context=5)
    rep["steps"][2][0]["action"] = [4, 1]
    rows, _ = tdp.kaggle_decisions(rep, ours, 45, set(), 7)
    assert [r.get("kind") for r in rows] == [None, "count"]
    r, c = rows
    assert c["k"] == 2 and c["label"] == 2 and c["base"] == 2  # counts 0..3: the player and the fallback took 2
    assert r["picks"] == [1, 4] and r["base_picks"] == [0, 1] and r["base"] is None
    assert r["target"][1] == r["target"][4] == 0.5 and sum(r["target"]) == 1.0
    rep["steps"][2][0]["action"] = [1, 1]  # duplicates: not a valid answer, dropped
    assert tdp.kaggle_decisions(rep, ours, 45, set(), 7)[0] == []
    rep["steps"][2][0]["action"] = []  # "pick none" teaches the count model only
    rows, _ = tdp.kaggle_decisions(rep, ours, 45, set(), 7)
    assert [(r.get("kind"), r["k"]) for r in rows] == [("count", 0)]


def test_multi_card_picks_are_scored_as_sets():
    o = tpm.position()
    o["select"].update(maxCount=3, minCount=0, context=5)
    rows = [tdp.compact({**tdp.record(o, 1, [0.0, 0.5, 0.0, 0.5, 0, 0, 0, 0], None, tdp.SRC_KAGGLE, 1),
                         "picks": [1, 3], "base_picks": [0, 1]})]
    S, O, seg, _T, meta = tdp.featurize(rows)

    class Model:
        def logits(self, s, opts):
            return -np.arange(len(opts), dtype=float) + np.array([0, 5, 0, 5, 0, 0, 0, 0])

    res = tdp.evaluate(Model(), S, O, seg, meta, [0])
    m = res["multi all"]
    assert m["n"] == 1 and m["set_true_k"] == 1.0 and m["set_play"] == 1.0 and m["base_set"] == 0.0
    assert res["multi take-many (bench, search)"]["n"] == 1 and "multi ctx 5 to Bench" in res
    for w in ("player", "policy", "base"):
        assert 0.0 <= m[f"ex_{w}"] <= 1.0
    assert "all" not in res  # single-pick metrics skip multi-card picks
    assert "Multi-card picks" in tdp.report(res, {})


def test_discard_report_counts_pokemon_ex_picked():
    o = tpm.position()
    # options: a 2-prize Pokémon, a 1-prize Pokémon and an Item from hand (cards 1, 2, 3)
    o["select"].update(maxCount=2, minCount=1, context=8,
                       option=[{"type": pf.T_CARD, "area": pf.A_HAND, "index": i} for i in range(3)])
    o["current"]["players"][0]["hand"] = [{"id": 1}, {"id": 2}, {"id": 3}]
    rows = [tdp.compact({**tdp.record(o, 2, [0.0, 0.0, 1.0], None, tdp.SRC_KAGGLE, 1),
                         "picks": [2], "base_picks": [0]})]
    S, O, seg, _T, meta = tdp.featurize(rows)
    assert list(tdp.big_mons(O)) == [True, False, False]

    class Model:  # keeps the Pokémon ex, throws the Item
        def logits(self, s, opts):
            return np.array([0.0, 1.0, 2.0])

    m = tdp.evaluate(Model(), S, O, seg, meta, [0])["multi ctx 8 discard"]
    assert m["set_play"] == 1.0 and m["base_set"] == 0.0
    assert m["ex_player"] == 0.0 and m["ex_policy"] == 0.0 and m["ex_base"] == 1.0


def test_count_model_learns_how_many_and_ships_in_the_weights(tmp_path, monkeypatch):
    """Players bench exactly one card when 2 are allowed; the count model must learn it and beat
    the fallback's take-all, and the shipped PolicyModel must read the c_* arrays."""
    monkeypatch.setattr(tdp, "OUT", tmp_path)
    monkeypatch.setattr(tdp, "base_picks", lambda obs: list(range(obs["select"]["maxCount"])))
    rows = []
    for ep in range(240):
        o = tpm.position()
        o["select"].update(minCount=0, maxCount=1 + ep % 3, context=5)
        rows.append(tdp.compact(tdp.count_record(o, 1, tdp.SRC_KAGGLE, ep)))
        rows.append(tdp.compact(tdp.record(o if ep % 2 else tpm.position(), 0, None, 0, tdp.SRC_KAGGLE, ep)))
    path = tdp.fit([r for r in rows if r], args(epochs=40), [1] * 60, "test")
    m = pm.PolicyModel.load(path)
    o = tpm.position()
    o["select"].update(minCount=0, maxCount=3, context=5)
    assert m.count(o) == 1
    text = (tmp_path / "policy_report.md").read_text()
    assert "v10 pick count" in text
    res = json.loads((tmp_path / "policy_report.json").read_text())["held_out"]
    assert res["count all"]["model"] > res["count all"]["fallback"]
