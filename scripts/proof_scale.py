"""19.3: the platform at volume, on a GitHub runner's kind cluster (never the laptop).

For each size (default 100k, then 1M members), on the stack scripts/up.sh brought up:
1. `dip.volume.generate` writes one full eligibility file and the claims files (19.1);
2. the eligibility file lands in MinIO and its intake DAG runs; then every claims file lands
   at once and the claims DAG runs (each DAG takes every file in its landing folder);
3. the warehouse is checked: every generated row is in gold (`gold.member_eligibility`,
   `gold.claim_line`) and nothing was quarantined;
4. it records, per feed: files, rows, the DAG run's wall time (landing to gold, since one run
   takes the whole batch), rows a second and files an hour.

A size that fails (a run that fails, or does not finish within --timeout) is recorded as such
with its partial numbers, and the next size is not run: the first bottleneck is the finding.
Peak memory comes from the workflow's sampler, not from here. Results go to OUT/results.md
and OUT/results.json. Synthetic data only; no model calls.

    WAREHOUSE_DSN=... MINIO_URL=... MINIO_USER=... MINIO_PASSWORD=... AIRFLOW_URL=...
    AIRFLOW_PASSWORD=... PYTHONPATH=.:tests/e2e python scripts/proof_scale.py OUT \
        [--sizes 100000 1000000]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

FEEDS = {"eligibility": "healthcare.eligibility", "claims": "healthcare.claims"}
DAGS = {"eligibility": "intake__healthcare__eligibility", "claims": "intake__healthcare__claims"}


def run_dag(token: str, dag_id: str, timeout: int) -> tuple[str, float]:
    """Trigger the DAG and wait; the final state and the run's wall time in seconds."""
    from smoke import AIRFLOW_URL, request, wait_for

    api = f"{AIRFLOW_URL}/api/v2"
    wait_for(f"DAG {dag_id} parsed",
             lambda: request("GET", f"{api}/dags/{dag_id}", token=token)[0] == 200)  # fmt: skip
    request("PATCH", f"{api}/dags/{dag_id}", {"is_paused": False}, token=token)
    started = time.monotonic()
    _, run = request("POST", f"{api}/dags/{dag_id}/dagRuns", {"logical_date": None}, token=token)

    def finished():
        _, b = request("GET", f"{api}/dags/{dag_id}/dagRuns/{run['dag_run_id']}", token=token)
        return b["state"] if b["state"] in ("success", "failed") else None

    try:
        state = wait_for(f"{dag_id} run to finish", finished, timeout=timeout, interval=15)
    except TimeoutError:
        state = "timed out"
    if state != "success":  # which task, and how it ended, for the report
        _, tis = request("GET", f"{api}/dags/{dag_id}/dagRuns/{run['dag_run_id']}"
                         "/taskInstances", token=token)  # fmt: skip
        bad = [f"{t['task_id']}={t.get('state')}" for t in tis.get("task_instances", [])
               if t.get("state") not in ("success", "skipped")]  # fmt: skip
        state = f"{state} ({', '.join(bad) or 'no task failed'})"
    return state, round(time.monotonic() - started, 1)


def counts(dsn: str) -> dict[str, int]:
    import psycopg

    out = {}
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        for name, sql in [("gold_members", "select count(*) from gold.member_eligibility"),
                          ("gold_claim_lines", "select count(*) from gold.claim_line"),
                          ("quarantined", "select count(*) from ops.quarantine"
                                          " where feed in ('healthcare.eligibility',"
                                          " 'healthcare.claims')")]:  # fmt: skip
            try:
                cur.execute(sql)
                out[name] = cur.fetchone()[0]
            except psycopg.Error:
                conn.rollback()
                out[name] = -1
    return out


def one_size(s3, token: str, members: int, timeout: int, work: Path) -> dict:
    from dip.volume import generate

    as_of = datetime.now(UTC).date()
    out = work / str(members)
    t0 = time.monotonic()
    made = generate(members, out, as_of)
    result: dict = {"members": members, **made, "generate_s": round(time.monotonic() - t0, 1)}
    before = counts(os.environ["WAREHOUSE_DSN"])
    for kind, pattern in (("eligibility", "elig_*.csv"), ("claims", "claims_*.csv")):
        files = sorted(out.glob(pattern))
        size = sum(f.stat().st_size for f in files)
        for f in files:
            s3.upload_file(str(f), "landing", f"{FEEDS[kind]}/{f.name}")
        state, secs = run_dag(token, DAGS[kind], timeout)
        rows = members if kind == "eligibility" else made["claim_lines"]
        per_s = round(rows / secs, 1) if secs else None
        per_h = round(len(files) * 3600 / secs, 1) if secs else None
        result[kind] = {"files": len(files), "bytes": size, "rows": rows, "state": state,
                        "seconds": secs, "rows_per_s": per_s, "files_per_hour": per_h}  # fmt: skip
        if not state.startswith("success"):
            result["ok"] = False
            result["warehouse"] = counts(os.environ["WAREHOUSE_DSN"])
            return result
    after = counts(os.environ["WAREHOUSE_DSN"])
    result["warehouse"] = after
    # Sizes run in ascending order with one seed, so a larger run's members and claim lines
    # include the smaller run's: gold (one row per member, one per claim line) then holds
    # exactly this size's numbers.
    result["ok"] = (after["gold_members"] == members
                    and after["gold_claim_lines"] == made["claim_lines"]
                    and after["quarantined"] == before["quarantined"])  # fmt: skip
    return result


def markdown(results: list[dict]) -> str:
    lines = ["# 19.3 scale run", "",
             "| Members | Feed | Files | MB | Rows | DAG run | Rows/s | Files/h | State |",
             "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in results:
        for kind in ("eligibility", "claims"):
            k = r.get(kind)
            if not k:
                continue
            lines.append(f"| {r['members']:,} | {kind} | {k['files']} | {k['bytes'] / 1e6:.1f} |"
                         f" {k['rows']:,} | {k['seconds']} s | {k['rows_per_s']} |"
                         f" {k['files_per_hour']} | {k['state']} |")  # fmt: skip
        lines.append(f"| {r['members']:,} | warehouse after | | | | | | |"
                     f" {r.get('warehouse')}, all rows in gold: {r.get('ok')} |")  # fmt: skip
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    import boto3
    from smoke import AIRFLOW_URL, PASSWORD, USER, request

    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("out", type=Path)
    p.add_argument("--sizes", type=int, nargs="+", default=[100_000, 1_000_000])
    p.add_argument("--timeout", type=int, default=3 * 3600, help="seconds per DAG run")
    args = p.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    s3 = boto3.client("s3", endpoint_url=os.environ["MINIO_URL"],
                      aws_access_key_id=os.environ["MINIO_USER"],
                      aws_secret_access_key=os.environ["MINIO_PASSWORD"],
                      region_name="us-east-1")  # fmt: skip
    results: list[dict] = []
    with tempfile.TemporaryDirectory() as work:
        for members in args.sizes:
            # A token per size: a long run outlives one.
            _, body = request("POST", f"{AIRFLOW_URL}/auth/token",
                              {"username": USER, "password": PASSWORD})  # fmt: skip
            r = one_size(s3, body["access_token"], members, args.timeout, Path(work))
            results.append(r)
            print(json.dumps(r), flush=True)
            (args.out / "results.json").write_text(json.dumps(results, indent=1), "utf-8")
            (args.out / "results.md").write_text(markdown(results), "utf-8")
            if not r["ok"]:
                break
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
