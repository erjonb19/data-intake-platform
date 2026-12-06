"""22.1 end to end: the healthcare gold export from the files the E2E dropped into the
deployed platform (run after tests/e2e/run.py has loaded eligibility and claims through it).

  1. dbt builds the shareable gold tables (`--select tag:healthcare.gold_export`), with
     the dbt that DIP_DBT_BIN names (scripts/e2e.sh installs requirements/dbt.txt);
  2. `python -m dip extract build --package healthcare-gold --version 1.0.0`, twice: the
     second build must reproduce the first byte for byte;
  3. the package against the contract and its manifest (gold_export.check_package);
  4. the package against gold (gold_export.check_against_gold): every gold member and claim
     line is in it under its pseudonym, with year of birth and shifted dates recomputed
     here; no name, birth date, member id, patient_ref or source claim id from gold
     anywhere in its files.

Messages give counts and places, never values. The package is written to a temporary
directory and deleted.

    WAREHOUSE_DSN=... DIP_DBT_BIN=... python tests/e2e/gold_export.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from dip import gold_export  # noqa: E402
from dip.dbt_runner import run_dbt  # noqa: E402

VERSION = "1.0.0"


def dip_build(dsn: str, out: Path) -> str:
    cmd = [sys.executable, "-m", "dip", "extract", "build", "--package", gold_export.NAME,
           "--version", VERSION, "--out", str(out)]  # fmt: skip
    env = {**os.environ, "DIP_WAREHOUSE_DSN": dsn, "PYTHONUTF8": "1"}
    done = subprocess.run(cmd, cwd=REPO, env=env, capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise RuntimeError(f"dip extract build failed: {done.stderr.strip()[-1500:]}")
    return done.stdout.strip()


def main() -> int:
    dsn = os.environ["WAREHOUSE_DSN"]
    print(f"==> dbt build --select {gold_export.DBT_SELECT}", flush=True)
    if run_dbt(dsn, "build", "--select", gold_export.DBT_SELECT, check=False).returncode:
        print("FAIL: dbt could not build the shareable gold tables", file=sys.stderr)
        return 1
    out = Path(tempfile.mkdtemp(prefix="gold-export-"))
    failures = []
    try:
        first = dip_build(dsn, out)
        print(first)
        again = dip_build(dsn, out)
        print(again)
        if not again.startswith("reproduced the existing"):
            failures.append(f"a second build of {VERSION} did not reproduce the first")
        root = out / VERSION
        failures += gold_export.check_package(root)
        with psycopg.connect(dsn) as conn:
            failures += gold_export.check_against_gold(conn, root)
            with conn.cursor() as cur:
                cur.execute("select (select count(*) from gold.member_eligibility),"
                            " (select count(*) from gold.claim_line)")  # fmt: skip
                members, lines = cur.fetchone()
        if not members or not lines:
            failures.append(f"gold is empty ({members} members, {lines} claim lines):"
                            " the file-feed cases should have loaded both")  # fmt: skip
    finally:
        shutil.rmtree(out, ignore_errors=True)
    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    if not failures:
        print(f"PASS healthcare gold export {VERSION}: {members} members and {lines} claim lines,"
              " the contract, gold recomputed, no identifiers")  # fmt: skip
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
