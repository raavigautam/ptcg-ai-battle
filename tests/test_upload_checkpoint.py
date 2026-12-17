"""railway/upload_results.py checkpoint: uploads only new or changed files in logs/ and reports/,
and links new artifacts, so a run stopped part-way keeps what it had made."""
import importlib.util
import os
from pathlib import Path

import pytest

pytest.importorskip("boto3")
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("upload_results", ROOT / "railway" / "upload_results.py")
up = importlib.util.module_from_spec(spec)
spec.loader.exec_module(up)


def test_checkpoint_uploads_only_changes(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setenv("S3_BUCKET", "b")
    monkeypatch.setattr(up, "client", lambda: object())
    monkeypatch.setattr(up, "put_all", lambda s3, bucket, run_id, files, root: sent.extend(files))
    monkeypatch.setattr(up, "private_link", lambda s3, bucket, key: "https://link/" + key)
    (tmp_path / "logs").mkdir()
    (tmp_path / "reports" / "artifacts").mkdir(parents=True)
    (tmp_path / "replays").mkdir()
    (tmp_path / "logs" / "runs.jsonl").write_text("a\n")
    (tmp_path / "reports" / "artifacts" / "value_weights.npz").write_bytes(b"w")
    (tmp_path / "replays" / "game.jsonl").write_text("x")

    n, links = up.checkpoint("RUN", tmp_path)
    assert n == 2 and {p.name for p in sent} == {"runs.jsonl", "value_weights.npz"}
    assert links == [("value_weights.npz", "https://link/runs/RUN/reports/artifacts/value_weights.npz")]

    sent.clear()
    assert up.checkpoint("RUN", tmp_path) == (0, [])  # nothing changed

    f = tmp_path / "logs" / "runs.jsonl"
    f.write_text("a\nb\n")
    os.utime(f, (f.stat().st_atime, f.stat().st_mtime + 5))
    n, links = up.checkpoint("RUN", tmp_path)
    assert n == 1 and [p.name for p in sent] == ["runs.jsonl"] and links == []
