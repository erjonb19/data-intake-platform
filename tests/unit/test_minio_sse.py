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


def test_minio_restarts_with_the_key_on_an_existing_cluster():
    """The pod template carries the key's version, a value known at plan time. A hash of
    the Secret's data is unknown while random_bytes is created, and the kubernetes provider
    then planned no change for the Deployment: on PR #215's upgrade run MinIO kept its old
    pod, without the key, and the SSE Job failed."""
    minio = (TF / "minio.tf").read_text("utf-8")
    deployment = block(minio, "kubernetes_deployment_v1", "minio")
    assert '"dip/minio-kms-key" = local.minio_kms_key_version' in deployment
    annotations = re.search(r"annotations = \{(.*?)\}", deployment, re.S).group(1)
    for unknown_at_plan in ("random_bytes", "kubernetes_secret_v1", ".data"):
        assert unknown_at_plan not in annotations
    assert re.search(r'minio_kms_key_version = "[^"]+"', minio)
    assert "keepers" not in block(minio, "random_bytes", "minio_kms")  # never a silent new key


def test_the_sse_job_waits_for_minio_to_restart_with_the_key():
    job = block((TF / "minio.tf").read_text("utf-8"), "kubernetes_job_v1", "minio_encryption")
    depends = re.search(r"depends_on = \[([^\]]*)\]", job).group(1)
    assert "kubernetes_deployment_v1.minio" in depends
    assert "kubernetes_secret_v1.minio" in depends
    deployment = block((TF / "minio.tf").read_text("utf-8"), "kubernetes_deployment_v1", "minio")
    assert "wait_for_rollout = true" in deployment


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
