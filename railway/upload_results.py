"""Upload a finished run's logs/ and replays/ to the Railway storage bucket.

Runs at the end of railway/entrypoint.sh. Files go under runs/<run_id>/ in the bucket,
keeping their paths (logs/runs.jsonl, replays/<run>/...). Fetch them back with
tools/fetch_runs.py.

Bucket settings come from the environment (Railway reference variables to the bucket):
S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY, S3_REGION (default "auto").

Usage: python railway/upload_results.py <run_id>
"""

import os
import sys
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]


def client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("S3_REGION") or "auto",
    )


def upload(run_id: str, root: Path = ROOT) -> int:
    s3, bucket = client(), os.environ["S3_BUCKET"]
    n = 0
    for folder in ("logs", "replays"):
        for path in sorted((root / folder).rglob("*")):
            if path.is_file():
                s3.upload_file(str(path), bucket, f"runs/{run_id}/{path.relative_to(root).as_posix()}")
                n += 1
    return n


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(f"Uploaded {upload(sys.argv[1])} files to runs/{sys.argv[1]}/")
