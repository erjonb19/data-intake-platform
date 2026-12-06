"""24.38 (part 2): MinIO encrypts what it stores (SSE-S3, with MinIO's KMS key).

Every bucket's default encryption is SSE-S3; an object written here without asking for
encryption is stored encrypted and reads back the same; and the newest task log Airflow's
own MinIO user wrote during this run reports SSE too. Objects stored before the buckets
were set to encrypt (an upgraded cluster) stay as they were, so only the newest is checked
(not raw/: its keys are content hashes, written once, so after an upgrade its newest object
can predate it).

    MINIO_URL=... MINIO_USER=... MINIO_PASSWORD=... python tests/e2e/minio_sse.py
"""

from __future__ import annotations

import os
import sys

import boto3
from botocore.exceptions import ClientError

BUCKETS = ("landing", "raw", "quarantine", "airflow-logs", "backups")  # var.minio_buckets
PROBE_BUCKET, PROBE_KEY = "airflow-logs", "_e2e/sse-probe.txt"  # nothing reads it; deleted
WRITTEN_BY_THE_PLATFORM = ("airflow-logs",)


def default_algorithm(s3, bucket: str) -> str:
    try:
        cfg = s3.get_bucket_encryption(Bucket=bucket)["ServerSideEncryptionConfiguration"]
    except ClientError as e:
        return f"none ({e.response.get('Error', {}).get('Code')})"
    algs = [r.get("ApplyServerSideEncryptionByDefault", {}).get("SSEAlgorithm")
            for r in cfg.get("Rules", [])]  # fmt: skip
    return ",".join(a or "?" for a in algs) or "none"


def newest(s3, bucket: str) -> str | None:
    last = None
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        for o in page.get("Contents", []):
            if o["Key"] != PROBE_KEY and (last is None or o["LastModified"] > last["LastModified"]):
                last = o
    return last["Key"] if last else None


def main() -> int:
    s3 = boto3.client("s3", endpoint_url=os.environ["MINIO_URL"],
                      aws_access_key_id=os.environ["MINIO_USER"],
                      aws_secret_access_key=os.environ["MINIO_PASSWORD"],
                      region_name="us-east-1")  # fmt: skip
    failures = []
    for bucket in BUCKETS:
        if (alg := default_algorithm(s3, bucket)) != "AES256":
            failures.append(f"{bucket}: default encryption is {alg}, not SSE-S3 (AES256)")

    body = b"24.38: stored encrypted, read back in the clear\n"
    s3.put_object(Bucket=PROBE_BUCKET, Key=PROBE_KEY, Body=body)  # no encryption asked for
    try:
        sse = s3.head_object(Bucket=PROBE_BUCKET, Key=PROBE_KEY).get("ServerSideEncryption")
        if sse != "AES256":
            failures.append(f"an object written without asking reports SSE {sse!r}, not AES256")
        if s3.get_object(Bucket=PROBE_BUCKET, Key=PROBE_KEY)["Body"].read() != body:
            failures.append("the encrypted object did not read back the same")
    finally:
        s3.delete_object(Bucket=PROBE_BUCKET, Key=PROBE_KEY)

    for bucket in WRITTEN_BY_THE_PLATFORM:
        key = newest(s3, bucket)
        if key is None:
            failures.append(f"{bucket}: empty after the E2E run (nothing to check)")
            continue
        sse = s3.head_object(Bucket=bucket, Key=key).get("ServerSideEncryption")
        if sse != "AES256":
            failures.append(f"{bucket}/{key}, written during this run, reports SSE {sse!r}")

    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    if not failures:
        print(f"PASS MinIO SSE: {len(BUCKETS)} buckets default to SSE-S3; a new object and the"
              f" newest in {', '.join(WRITTEN_BY_THE_PLATFORM)} are stored encrypted")  # fmt: skip
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
