"""Check the Railway storage bucket, or upload a finished run's logs/ and replays/ to it.

Runs from railway/entrypoint.sh: `check` before RUN_CMD (so a long run can't fail only at
the end), `upload <run_id>` after it. Files go under runs/<run_id>/ in the bucket, keeping
their paths (logs/runs.jsonl, replays/<run>/...). Fetch them back with tools/fetch_runs.py.

Bucket settings come from the environment (Railway reference variables to the bucket):
S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY, S3_REGION (default "auto").
Only the endpoint host and bucket name are ever printed, never the keys.

Usage: python railway/upload_results.py check
       python railway/upload_results.py upload <run_id>
"""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import boto3
from botocore.config import Config

ROOT = Path(__file__).resolve().parents[1]
# Fail in seconds, not hours: botocore's defaults (60 s timeouts, several retries per
# file) let one bad connection stall a run for a very long time.
CONFIG = Config(connect_timeout=10, read_timeout=60, retries={"max_attempts": 3, "mode": "standard"},
                max_pool_connections=16)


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


def upload(run_id: str, root: Path = ROOT) -> int:
    s3, bucket = client(), os.environ["S3_BUCKET"]
    files = [p for folder in ("logs", "replays") for p in sorted((root / folder).rglob("*")) if p.is_file()]

    def put(path: Path) -> None:
        s3.upload_file(str(path), bucket, f"runs/{run_id}/{path.relative_to(root).as_posix()}")

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(put, files))  # re-raises the first failure
    return len(files)


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"] and len(sys.argv) == 2:
        try:
            check()
        except Exception as e:  # noqa: BLE001 - report any failure plainly and exit non-zero
            sys.exit(f"Bucket check failed: {type(e).__name__}: {e}")
    elif sys.argv[1:2] == ["upload"] and len(sys.argv) == 3:
        print(f"Uploaded {upload(sys.argv[2])} files to runs/{sys.argv[2]}/", flush=True)
    else:
        sys.exit(__doc__)
