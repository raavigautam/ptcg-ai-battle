"""v12 stages 1-2 on fake mounted daily datasets, and the notebook builder (docs/strategy/v12.md 5)."""

import base64
import csv
import io
import json
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import extract_value_features as evf
import test_opponent_model_main as tom
import test_positions as tp
import v12_kaggle_input as ki
import v12_notebook as nb
import v12_stage


def setup_function():
    tom.setup_function()
    tp._serial = iter(range(1000, 100000))  # fake days use ~30k card serials each; the shared counter runs out


def teardown_function():
    tom.teardown_function()
    ki._folders.clear()


def mounted_days(tmp_path, monkeypatch) -> list[dict]:
    """The test module's fake daily zips, unpacked as Kaggle mounts datasets (<root>/<slug>/...)."""
    tom.fake_days(tmp_path, monkeypatch)
    days = []
    for d in ("2026-12-16", "2026-12-15", "2026-12-14"):
        slug = f"ptcg-episodes-{d}"
        folder = tmp_path / "input" / "datasets" / "kaggle" / slug
        with zipfile.ZipFile(tmp_path / f"{d}.zip") as z:
            z.extractall(folder)
            eps = [Path(n).stem for n in z.namelist()]
        with open(folder / "manifest.csv", "w", newline="") as f:
            w = csv.DictWriter(f, ["episode_id", "avg_score"])
            w.writeheader()
            w.writerows({"episode_id": e, "avg_score": "1000"} for e in eps)
        days.append({"date": d, "daily_dataset_slug": slug})
    return days


def test_adapter_reads_mounted_folders(tmp_path, monkeypatch):
    days = mounted_days(tmp_path, monkeypatch)
    found = ki.install(days + [{"date": "2026-12-01", "daily_dataset_slug": "missing"}], str(tmp_path / "input"))
    assert sorted(found) == sorted(d["daily_dataset_slug"] for d in days)
    assert evf.csv_file(evf.INDEX, "manifest.csv")[0]["date"] == "2026-12-16"
    ref = f"kaggle/{days[0]['daily_dataset_slug']}"
    rows = evf.csv_file(ref, "manifest.csv")
    assert len(rows) == 30
    folder = evf.day_zip(ref)
    assert json.loads(evf.zip_member(str(folder), f"{rows[0]['episode_id']}.json"))["statuses"] == ["DONE", "DONE"]
    with pytest.raises(RuntimeError, match="not found"):
        evf.day_zip("kaggle/missing")
    with pytest.raises(KeyError):
        evf.zip_member(str(folder), "nope.json")


def test_stage1_counts_one_day(tmp_path, monkeypatch):
    days = mounted_days(tmp_path, monkeypatch)
    cfg = {"stage": 1, "commit": "abc", "days": days[:1], "input": str(tmp_path / "input"), "out": str(tmp_path / "out"),
           "day": "2026-12-16", "workers": 2, "expect": {"test_seats": 60}}
    (tmp_path / "c.json").write_text(json.dumps(cfg))
    monkeypatch.setattr(sys, "argv", ["v12_stage.py", str(tmp_path / "c.json")])
    assert v12_stage.main() == 0
    res = json.loads((tmp_path / "out" / "stage1.json").read_text())
    assert res["ok"] and res["done"] and res["manifest_episodes"] == 30 and res["seats"] == 60
    assert res["decisions"]["picks"] > 0 and res["checks"]["seats"]["ok"]
    cfg["expect"]["test_seats"] = 61
    (tmp_path / "c.json").write_text(json.dumps(cfg))
    assert v12_stage.main() == 1


def test_stage2_trains_generalist_and_checks(tmp_path, monkeypatch):
    days = mounted_days(tmp_path, monkeypatch)
    args = ["--days", "3", "--workers", "2", "--train-seats", "0", "--test-seats", "0", "--held-out", "2",
            "--min-share", "0.0", "--gen-seats", "60", "--gen-test-seats", "30", "--gen-hidden", "16;32,16",
            "--gen-epochs", "2", "--stats-episodes", "10", "--eval-episodes", "5"]
    cfg = {"stage": 2, "commit": "abc", "days": days, "input": str(tmp_path / "input"), "out": str(tmp_path / "out"),
           "work": str(tmp_path / "work"), "args": args, "expect": {"tol": 1.0, "models": {"gen-0": {"val_top1": 0.0}, "gen-1": {"val_top1": 0.0}}}}
    (tmp_path / "c.json").write_text(json.dumps(cfg))
    monkeypatch.setattr(sys, "argv", ["v12_stage.py", str(tmp_path / "c.json")])
    assert v12_stage.main() == 0
    res = json.loads((tmp_path / "out" / "stage2.json").read_text())
    assert res["ok"] and set(res["models"]) >= {"gen-0", "gen-1", "generic"}
    assert res["models"]["gen-1"]["train_decisions"] > 0 and res["models"]["gen-1"]["test_every_n"] > 0
    assert not any(n.startswith("arch-") for n in res["models"])  # --train-seats 0: generalists only
    assert res["summary"]["test_day"] == "2026-12-16"


def test_build_writes_private_kernel(tmp_path, monkeypatch):
    rows = [{"date": f"2026-12-{d:02d}", "daily_dataset_slug": f"day-{d}"} for d in range(1, 18)]
    (tmp_path / "days.json").write_text(json.dumps(rows))
    table = ROOT / "agent" / "card_table.json"
    if not table.exists():
        monkeypatch.setattr(nb, "bundle", lambda: base64.b64encode(b"x").decode())
    monkeypatch.setattr(nb, "BUILD", tmp_path / "build")
    for stage, n in ((1, 1), (2, 15)):
        monkeypatch.setattr(sys, "argv", ["v12_notebook.py", "build", "--stage", str(stage), "--days-json",
                                          str(tmp_path / "days.json"), "--user", "someone"])
        assert nb.main() == 0
        out = tmp_path / "build" / f"stage{stage}"
        meta = json.loads((out / "kernel-metadata.json").read_text())
        assert meta["id"] == f"someone/ptcg-v12-stage{stage}" and meta["is_private"] is True
        assert not meta["enable_internet"] and not meta["enable_gpu"] and meta["competition_sources"] == []
        assert len(meta["dataset_sources"]) == n and meta["dataset_sources"][0] == "kaggle/day-16"
        src = (out / "kernel.py").read_text()
        assert "__BUNDLE__" not in src and "__CONFIG__" not in src
        compile(src, "kernel.py", "exec")
        cfg = json.loads(src.split("r'''", 1)[1].split("'''", 1)[0])
        assert cfg["stage"] == stage and cfg["days"][0]["date"] == "2026-12-16"
        assert (cfg["day"] == "2026-12-16") if stage == 1 else (cfg["days"][-1]["date"] == "2026-12-02")


def test_bundle_holds_code_and_table_only(tmp_path, monkeypatch):
    table = ROOT / "agent" / "card_table.json"
    if not table.exists():
        pytest.skip("no agent/card_table.json (built on Railway)")
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(nb.bundle())), mode="r:gz") as tar:
        names = tar.getnames()
    assert "tools/opponent_model.py" in names and "tools/v12_stage.py" in names and "agent/card_table.json" in names
    assert all(n.endswith((".py", "card_table.json")) for n in names)


def test_stage2_expect_merges_per_model(tmp_path, monkeypatch):
    rows = [{"date": f"2026-12-{d:02d}", "daily_dataset_slug": f"day-{d}"} for d in range(1, 18)]
    (tmp_path / "days.json").write_text(json.dumps(rows))
    monkeypatch.setattr(nb, "bundle", lambda: base64.b64encode(b"x").decode())
    monkeypatch.setattr(nb, "BUILD", tmp_path / "build")
    monkeypatch.setattr(sys, "argv", ["v12_notebook.py", "build", "--stage", "2", "--days-json", str(tmp_path / "days.json"),
                                      "--user", "someone", "--expect", '{"gen-1": {"test_every_top1": 0.55}}'])
    assert nb.main() == 0
    src = (tmp_path / "build" / "stage2" / "kernel.py").read_text()
    cfg = json.loads(src.split("r'''", 1)[1].split("'''", 1)[0])
    assert cfg["expect"]["models"]["gen-1"] == {"val_top1": 0.5462, "train_decisions": 324223, "test_every_top1": 0.55}
    assert "--episode-half" in cfg["args"] and cfg["args"][cfg["args"].index("--gen-hidden") + 1] == "256,128,64;128,64"
