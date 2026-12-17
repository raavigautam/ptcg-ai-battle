"""Check the Railway storage bucket, or upload a finished run's logs/ and replays/ to it.

Runs from railway/entrypoint.sh: `check` before RUN_CMD (so a long run can't fail only at
the end), `upload <run_id>` after it. Files go under runs/<run_id>/ in the bucket, keeping
their paths (logs/runs.jsonl, replays/<run>/..., reports/<run>/...). Fetch them back with
tools/fetch_runs.py.

For each replay viewer in reports/<run>/ (tools/replay_pages.py), it also uploads
index-private.html, whose game links are private links valid for 7 days, and prints a
private link to it. Those links work in any browser without a login; anyone holding one
can open that page until it expires, so share them only with people allowed to see the
competition data.

Bucket settings come from the environment (Railway reference variables to the bucket):
S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY, S3_REGION (default "auto").
Only the endpoint host and bucket name are ever printed, never the keys.

After uploading it also prints a private link to each Gemini record (reports/gemini/*.md),
so a Claude session can download it exactly and commit it to docs/gemini/.

Usage: python railway/upload_results.py check
       python railway/upload_results.py upload <run_id>
       python railway/upload_results.py gemini-links <run_id>   # links for an earlier run
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import boto3
from botocore.config import Config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
LINK_SECONDS = 7 * 24 * 3600  # the longest S3 allows for a private link
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json", ".jsonl": "application/json"}
# Fail in seconds, not hours: botocore's defaults (60 s timeouts, several retries per
# file) let one bad connection stall a run for a very long time.
CONFIG = Config(connect_timeout=10, read_timeout=60, retries={"max_attempts": 3, "mode": "standard"},
                max_pool_connections=16, signature_version="s3v4", s3={"addressing_style": "virtual"})


def describe() -> str:
    endpoint = os.environ.get("S3_ENDPOINT", "")
    keys = all(os.environ.get(k) for k in ("S3_ACCESS_KEY_ID", "S3_SECRET_ACCESS_KEY"))
    return (f"bucket {os.environ.get('S3_BUCKET') or '(empty)'!r} at "
            f"{urlparse(endpoint).netloc or endpoint or '(empty endpoint)'!r}, "
            f"region {os.environ.get('S3_REGION') or 'auto'!r}, keys {'set' if keys else 'MISSING'}")


def client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("S3_REGION") or "auto",
        config=CONFIG,
    )


def check() -> None:
    print(f"Bucket check: {describe()}", flush=True)
    client().head_bucket(Bucket=os.environ["S3_BUCKET"])
    print("Bucket check: OK", flush=True)


def key_for(run_id: str, path: Path, root: Path) -> str:
    return f"runs/{run_id}/{path.relative_to(root).as_posix()}"


def put_all(s3, bucket: str, run_id: str, files: list[Path], root: Path) -> None:
    def put(path: Path) -> None:
        ctype = CONTENT_TYPES.get(path.suffix)
        extra = {"ContentType": ctype} if ctype else None
        s3.upload_file(str(path), bucket, key_for(run_id, path, root), ExtraArgs=extra)

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(put, files))  # re-raises the first failure


def private_link(s3, bucket: str, key: str) -> str:
    return s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=LINK_SECONDS)


def upload(run_id: str, root: Path = ROOT) -> tuple[int, list[str]]:
    """Upload logs/, replays/ and reports/; return (files uploaded, private viewer links)."""
    s3, bucket = client(), os.environ["S3_BUCKET"]
    files = [p for folder in ("logs", "replays", "reports") for p in sorted((root / folder).rglob("*"))
             if p.is_file() and p.name != "index-private.html"]
    put_all(s3, bucket, run_id, files, root)
    viewers = []
    for meta in sorted((root / "reports").glob("*/games.json")):
        import replay_pages  # tools/; only needed when there are pages

        out = meta.parent
        games = json.loads(meta.read_text(encoding="utf-8"))["games"]
        links = {g["stem"]: private_link(s3, bucket, key_for(run_id, out / "games" / f"{g['stem']}.html", root))
                 for g in games}
        index = replay_pages.write_index(out, links, name="index-private.html")
        put_all(s3, bucket, run_id, [index], root)
        viewers.append(private_link(s3, bucket, key_for(run_id, index, root)))
    return len(files) + len(viewers), viewers


CHECKPOINT_STATE = "logs/.checkpoint_state.json"


def checkpoint(run_id: str, root: Path = ROOT) -> tuple[int, list[tuple[str, str]]]:
    """Upload what changed in logs/ and reports/ since the last checkpoint (replays wait for the end:
    thousands of files). Returns (files uploaded, private links to new or changed artifacts). Runs in
    the background every few minutes and from scripts right after a step that produces something
    worth keeping (trained weights, a report), so a run stopped part-way loses at most minutes."""
    s3, bucket = client(), os.environ["S3_BUCKET"]
    state_path = root / CHECKPOINT_STATE
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    changed = []
    for folder in ("logs", "reports"):
        for p in sorted((root / folder).rglob("*")):
            if not p.is_file() or p == state_path or p.name == "index-private.html":
                continue
            st = p.stat()
            sig = [st.st_size, int(st.st_mtime)]
            rel = p.relative_to(root).as_posix()
            if state.get(rel) != sig:
                changed.append((p, rel, sig))
    put_all(s3, bucket, run_id, [p for p, _, _ in changed], root)
    for _, rel, sig in changed:
        state[rel] = sig
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state), encoding="utf-8")
    links = [(p.name, private_link(s3, bucket, key_for(run_id, p, root))) for p, rel, _ in changed
             if rel.startswith("reports/artifacts/")]
    return len(changed), links


def run_links(run_id: str, folder: str) -> list[tuple[str, str]]:
    """Private links to every file an earlier run left under <folder> in the bucket (checkpoints
    included), so a session can bank on a stopped run's outputs."""
    s3, bucket = client(), os.environ["S3_BUCKET"]
    prefix = f"runs/{run_id}/{folder.strip('/')}/"
    out, token = [], None
    while True:
        kw = {"Bucket": bucket, "Prefix": prefix, **({"ContinuationToken": token} if token else {})}
        resp = s3.list_objects_v2(**kw)
        out += [(o["Key"][len(prefix):], private_link(s3, bucket, o["Key"])) for o in resp.get("Contents", [])]
        if not resp.get("IsTruncated"):
            return out
        token = resp.get("NextContinuationToken")


def gemini_links(run_id: str, root: Path = ROOT) -> list[tuple[str, str]]:
    """Private links to this run's Gemini records (reports/gemini/*.md), so a Claude session
    can download them exactly and commit them to docs/gemini/ (the log reorders lines)."""
    s3, bucket = client(), os.environ["S3_BUCKET"]
    return [(p.name, private_link(s3, bucket, key_for(run_id, p, root)))
            for p in sorted((root / "reports" / "gemini").glob("*.md"))]


def artifact_links(run_id: str, root: Path = ROOT) -> list[tuple[str, str]]:
    """Private links to files a run left in reports/artifacts/ (e.g. v8's value_weights.npz),
    so a Claude session can download them exactly and commit what belongs in git."""
    s3, bucket = client(), os.environ["S3_BUCKET"]
    return [(p.name, private_link(s3, bucket, key_for(run_id, p, root)))
            for p in sorted((root / "reports" / "artifacts").glob("*")) if p.is_file()]


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"] and len(sys.argv) == 2:
        try:
            check()
        except Exception as e:  # noqa: BLE001 - report any failure plainly and exit non-zero
            sys.exit(f"Bucket check failed: {type(e).__name__}: {e}")
    elif sys.argv[1:2] == ["upload"] and len(sys.argv) == 3:
        n, viewers = upload(sys.argv[2])
        print(f"Uploaded {n} files to runs/{sys.argv[2]}/", flush=True)
        for url in viewers:
            print(f"Replay viewer (private link, valid 7 days): {url}", flush=True)
        for name, url in gemini_links(sys.argv[2]):
            print(f"Gemini record {name} (private link, valid 7 days): {url}", flush=True)
        for name, url in artifact_links(sys.argv[2]):
            print(f"Artifact {name} (private link, valid 7 days): {url}", flush=True)
    elif sys.argv[1:2] == ["checkpoint"] and len(sys.argv) == 3:
        n, links = checkpoint(sys.argv[2])
        print(f"Checkpoint: {n} new or changed files uploaded to runs/{sys.argv[2]}/", flush=True)
        for name, url in links:
            print(f"Artifact {name} (private link, valid 7 days): {url}", flush=True)
    elif sys.argv[1:2] == ["links"] and len(sys.argv) in (3, 4):
        # Links to an earlier (or stopped) run's files: links <run id> [folder, default reports/artifacts]
        folder = sys.argv[3] if len(sys.argv) == 4 else "reports/artifacts"
        for name, url in run_links(sys.argv[2], folder):
            print(f"{folder}/{name} (private link, valid 7 days): {url}", flush=True)
    elif sys.argv[1:2] == ["gemini-links"] and len(sys.argv) == 3:
        # Links to an earlier run's Gemini records, straight from the bucket.
        s3, bucket = client(), os.environ["S3_BUCKET"]
        prefix = f"runs/{sys.argv[2]}/reports/gemini/"
        for obj in s3.list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", []):
            name = obj["Key"].rsplit("/", 1)[-1]
            print(f"Gemini record {name} (private link, valid 7 days): {private_link(s3, bucket, obj['Key'])}",
                  flush=True)
    else:
        sys.exit(__doc__)
