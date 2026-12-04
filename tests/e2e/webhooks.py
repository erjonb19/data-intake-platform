"""16.2 in the cluster: a vendor's signed "file ready" call is accepted, the same call again is
refused as a replay, a call with a bad signature is refused; then sftp_sync audits all three
into ops.audit_log (one row each, principal vendor:healthcare) and leaves nothing behind.

    INTAKE_API_URL=... INTAKE_API_KEYS=... INTAKE_WEBHOOK_KEYS=... WAREHOUSE_DSN=...
    MINIO_URL=... MINIO_USER=... MINIO_PASSWORD=... AIRFLOW_URL=... AIRFLOW_PASSWORD=...
    python tests/e2e/webhooks.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from dip.webhooks import PREFIX, SEEN, TOOL, sign  # noqa: E402

FEED = "healthcare.eligibility"
DAG = "intake__healthcare__eligibility"
ACCOUNT = "healthcare"


def post(body: bytes, ts: str, sig: str) -> int:
    req = urllib.request.Request(f"{os.environ['INTAKE_API_URL']}/v1/feeds/{FEED}/ready",
                                 data=body, method="POST")  # fmt: skip
    req.add_header("Authorization", f"Bearer {json.loads(os.environ['INTAKE_API_KEYS'])[ACCOUNT]}")
    req.add_header("X-DIP-Timestamp", ts)
    req.add_header("X-DIP-Signature", sig)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except urllib.error.URLError as exc:  # the API unreachable: a failure, not a crash
        print(f"intake API unreachable: {exc}", file=sys.stderr)
        return 0


def main() -> int:
    import boto3
    import psycopg
    from run import trigger_and_wait
    from smoke import AIRFLOW_URL, PASSWORD, USER, request, wait_for

    key = json.loads(os.environ["INTAKE_WEBHOOK_KEYS"])[ACCOUNT]
    failures: list[str] = []
    with psycopg.connect(os.environ["WAREHOUSE_DSN"]) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from ops.audit_log where tool = %s", (TOOL,))
        before = cur.fetchone()[0]
    body = json.dumps({"filename": "elig_webhook_check.csv"}).encode()
    ts = str(int(time.time()))
    good = sign(key, ts, FEED, body)
    calls = (("signed call", post(body, ts, good), 202), ("replay", post(body, ts, good), 409),
             ("bad signature", post(body, ts, sign("wrong", ts, FEED, body)), 401))  # fmt: skip
    for what, got, want in calls:
        if got != want:
            failures.append(f"webhook {what}: HTTP {got}, expected {want}")
    _, auth = request("POST", f"{AIRFLOW_URL}/auth/token", {"username": USER, "password": PASSWORD})
    token = auth["access_token"]
    api = f"{AIRFLOW_URL}/api/v2/dags/{DAG}/dagRuns"
    _, before_runs = request("GET", f"{api}?limit=100", token=token)
    seen = {r["dag_run_id"] for r in before_runs.get("dag_runs", [])}
    trigger_and_wait(token, "sftp_sync", failures)

    # The accepted call names the feed, so sftp_sync triggered its intake DAG. Wait for that
    # run to end, so it is no feed's "latest run" still running when later steps look.
    def triggered():
        _, b = request("GET", f"{api}?limit=100", token=token)
        new = [r for r in b.get("dag_runs", []) if r["dag_run_id"] not in seen]
        if new and all(r["state"] in ("success", "failed") for r in new):
            return [r["state"] for r in new]
        return None

    try:
        states = wait_for(f"the {DAG} run the webhook triggered", triggered, timeout=600)
        if any(st != "success" for st in states):
            failures.append(f"the {DAG} run the webhook triggered ended {states}")
    except TimeoutError:
        failures.append(f"no finished {DAG} run after the accepted webhook call")
    with psycopg.connect(os.environ["WAREHOUSE_DSN"]) as conn, conn.cursor() as cur:
        cur.execute("select decision, count(*) from ops.audit_log where tool = %s"
                    " and principal = %s group by 1", (TOOL, f"vendor:{ACCOUNT}"))  # fmt: skip
        got = dict(cur.fetchall())
        cur.execute("select count(*) from ops.audit_log where tool = %s", (TOOL,))
        after = cur.fetchone()[0]
    if after - before != 3 or got.get("allowed", 0) < 1 or got.get("denied", 0) < 2:
        failures.append(f"audit rows: {after - before} new, by decision {got}; expected 3")
    s3 = boto3.client("s3", endpoint_url=os.environ["MINIO_URL"],
                      aws_access_key_id=os.environ["MINIO_USER"],
                      aws_secret_access_key=os.environ["MINIO_PASSWORD"],
                      region_name="us-east-1")  # fmt: skip
    keys = [
        o["Key"] for o in s3.list_objects_v2(Bucket="landing", Prefix=PREFIX).get("Contents", [])
    ]
    left = [k for k in keys if not k.startswith(SEEN)]
    if left:
        failures.append(f"{len(left)} webhook record(s) left in landing/{PREFIX} after sftp_sync")
    if not any(k.startswith(SEEN) for k in keys):  # the replay guard outlives the audit
        failures.append(f"no replay guard under landing/{SEEN} after the audit")
    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    if not failures:
        print("PASS webhooks: accepted once, replay and bad signature refused, all three audited")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
