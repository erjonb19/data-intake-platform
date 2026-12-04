"""24.41: one lifecycle rule, on airflow-logs only, 30 days by default (owner, 2026-12-03)."""

from __future__ import annotations

import re
from pathlib import Path

TF = Path(__file__).resolve().parents[2] / "infra" / "terraform"


def test_the_rule_expires_airflow_logs_only():
    minio = (TF / "minio.tf").read_text("utf-8")
    jobs = re.findall(r'args = \["ilm", [^\]]*\]', minio, re.S)
    assert len(jobs) == 1, jobs
    assert '"local/airflow-logs"' in jobs[0] and '"--expire-days"' in jobs[0]
    for other in ("landing", "raw", "quarantine", "backups"):
        assert f'"local/{other}"' not in jobs[0]


def test_thirty_days_by_default():
    variables = (TF / "variables.tf").read_text("utf-8")
    block = re.search(r'variable "airflow_log_retention_days" \{.*?\n\}', variables, re.S)
    assert block and "default     = 30" in block.group(0)
