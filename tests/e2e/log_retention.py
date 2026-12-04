"""24.41: the bucket airflow-logs expires objects after 30 days, and no other bucket has a
lifecycle rule (landing, raw, quarantine and backups keep what they hold).

    MINIO_URL=... MINIO_USER=... MINIO_PASSWORD=... python tests/e2e/log_retention.py
"""

from __future__ import annotations

import os
import sys

import boto3
from botocore.exceptions import ClientError

DAYS = int(os.environ.get("AIRFLOW_LOG_RETENTION_DAYS", "30"))
OTHER_BUCKETS = ("landing", "raw", "quarantine", "backups")


def rules(s3, bucket: str) -> list[dict]:
    try:
        return s3.get_bucket_lifecycle_configuration(Bucket=bucket).get("Rules", [])
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "NoSuchLifecycleConfiguration":
            return []
        raise


def main() -> int:
    s3 = boto3.client("s3", endpoint_url=os.environ["MINIO_URL"],
                      aws_access_key_id=os.environ["MINIO_USER"],
                      aws_secret_access_key=os.environ["MINIO_PASSWORD"],
                      region_name="us-east-1")  # fmt: skip
    failures = []
    logs = rules(s3, "airflow-logs")
    days = [r.get("Expiration", {}).get("Days") for r in logs if r.get("Status") == "Enabled"]
    if DAYS not in days:
        failures.append(f"airflow-logs: no enabled rule expiring after {DAYS} days ({logs})")
    for bucket in OTHER_BUCKETS:
        try:
            if found := rules(s3, bucket):
                failures.append(f"{bucket}: a lifecycle rule it must not have ({found})")
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "NoSuchBucket":
                raise
    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    if not failures:
        print(f"PASS log retention: airflow-logs expires after {DAYS} days; no other bucket"
              " expires anything")  # fmt: skip
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
