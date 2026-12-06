"""24.38 (part 2): MinIO encrypts at rest: its KMS key made by Terraform (never in git),
every bucket's default encryption SSE-S3, and no MinIO user made before that is set."""

from __future__ import annotations

import re
from pathlib import Path

TF = Path(__file__).resolve().parents[2] / "infra" / "terraform"


def block(text: str, kind: str, name: str) -> str:
    m = re.search(rf'resource "{kind}" "{name}" \{{', text)
    assert m, name
    depth, i = 1, m.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    return text[m.end() : i]


def test_the_kms_key_is_generated_not_written_down():
    minio = (TF / "minio.tf").read_text("utf-8")
    assert "length = 32" in block(minio, "random_bytes", "minio_kms")
    secret = block(minio, "kubernetes_secret_v1", "minio")
    assert 'MINIO_KMS_SECRET_KEY = "dip-minio-key:${random_bytes.minio_kms.base64}"' in secret


def test_minio_restarts_when_its_secret_changes():
    deployment = block((TF / "minio.tf").read_text("utf-8"), "kubernetes_deployment_v1", "minio")
    assert '"dip/config-sha" = sha256(jsonencode(kubernetes_secret_v1.minio.data))' in deployment


def test_every_bucket_defaults_to_sse_s3():
    job = block((TF / "minio.tf").read_text("utf-8"), "kubernetes_job_v1", "minio_encryption")
    assert "for_each = local.minio_sse_buckets" in job
    assert 'args = ["encrypt", "set", "sse-s3", "local/${init_container.value}"]' in job
    assert "random_bytes" not in job  # nothing of the key in the Job's name or spec
    locals_ = (TF / "minio.tf").read_text("utf-8")
    assert "minio_sse_buckets = { for i, b in var.minio_buckets :" in locals_


def test_no_minio_user_is_made_before_sse_is_on():
    for f, job in (("airflow.tf", "airflow_minio_user"), ("intake_api.tf", "intake_api_minio_user"),
                   ("mcp.tf", "mcp_minio_user"), ("backups.tf", "backup_minio_user")):  # fmt: skip
        body = block((TF / f).read_text("utf-8"), "kubernetes_job_v1", job)
        assert "kubernetes_job_v1.minio_encryption" in body, job
