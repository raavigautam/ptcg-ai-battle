"""List or download Railway runs from the storage bucket (see railway/upload_results.py).

  python tools/fetch_runs.py list            # run ids, newest last, with each run's summary
  python tools/fetch_runs.py get <run_id>    # into runs/<run_id>/ locally (git-ignored)
  python tools/fetch_runs.py get <run_id> logs replays/<folder>   # only these subfolders

Needs the same S3_* variables as railway/upload_results.py (copy them from the bucket's
Credentials tab in Railway). Downloaded replays work with tools/narrate.py and
tools/analyze_losses.py.
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import boto3
from botocore.config import Config

ROOT = Path(__file__).resolve().parents[1]
# Short timeouts and parallel transfers: the bucket can be in another region than the caller.
CONFIG = Config(connect_timeout=10, read_timeout=60, retries={"max_attempts": 3, "mode": "standard"},
                max_pool_connections=16)


def client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("S3_REGION") or "auto",
        config=CONFIG,
    )


def keys(s3, bucket, prefix):
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            yield obj["Key"]


def list_runs(s3, bucket):
    for key in sorted(k for k in keys(s3, bucket, "runs/") if k.endswith("/logs/runs.jsonl")):
        run_id = key.split("/")[1]
        lines = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode().splitlines()
        for line in lines:
            s = json.loads(line)
            print(f"{run_id}  {s['a']} vs {s['b']}  {s['match_w']}-{s['match_l']}-{s['match_d']}"
                  f"  win {s['match_win_rate']:.1%}  errors A/B {s['errors_a']}/{s['errors_b']}"
                  f"  workers {s.get('workers', 1)}  {s['seconds']}s")


def get_run(s3, bucket, run_id, subdirs=(), dest_root=ROOT / "runs", attempts=4):
    """Download a run (or only `subdirs` of it). Each file is retried `attempts` times, so one
    slow request (the bucket answered HTTP 408 once, 2026-12-15) doesn't fail a whole fetch."""
    prefix = f"runs/{run_id}/"
    prefixes = [prefix + d.strip("/") + "/" for d in subdirs] or [prefix]
    todo = [k for p in prefixes for k in keys(s3, bucket, p)]

    def get(key: str) -> None:
        dest = dest_root / run_id / key[len(prefix):]
        dest.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(attempts):
            try:
                s3.download_file(bucket, key, str(dest))
                return
            except Exception:  # retried, then re-raised
                if attempt == attempts - 1:
                    raise
                time.sleep(2 * (attempt + 1))

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(get, todo))  # re-raises a file's last failure
    n = len(todo)
    print(f"Downloaded {n} files to {(dest_root / run_id).relative_to(ROOT)}/")


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("list", "get") or (sys.argv[1] == "get" and len(sys.argv) < 3):
        sys.exit(__doc__)
    s3, bucket = client(), os.environ["S3_BUCKET"]
    if sys.argv[1] == "list":
        list_runs(s3, bucket)
    else:
        get_run(s3, bucket, sys.argv[2], sys.argv[3:])


if __name__ == "__main__":
    main()
