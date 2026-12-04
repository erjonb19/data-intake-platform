"""SFTP channel (Stage 2): move complete vendor uploads from the SFTP server to landing,
then trigger the intake DAG of each feed that received files.

Logs in to every account in DIP_SFTP_ACCOUNTS with the platform's key (DIP_SFTP_KEY) and
checks the server against its pinned host key (DIP_SFTP_HOST_KEY): an unknown host key is
refused, never accepted on first use. All four come from the dip-sftp Secret that
Terraform writes, mounted only into this task's pod (24.2), not into every Airflow pod.
The rules for what is taken are in dip/sftp_sync.py.

16.2: it also audits the signed "file ready" webhooks the intake API wrote down under
`landing/_webhooks/` (dip/webhooks.py): one `ops.audit_log` row per call, and the intake DAG
of every feed an accepted call named is triggered with the feeds that received files.

Scheduled every 10 minutes; like every DAG here it starts paused, and the E2E test
triggers it directly.
"""

from __future__ import annotations

import pendulum
from airflow.providers.amazon.aws.hooks.s3 import S3Hook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import dag, task

# Env var -> key in the dip-sftp Secret.
SFTP_ENV = {
    "DIP_SFTP_HOST": "host",
    "DIP_SFTP_HOST_KEY": "host_key",
    "DIP_SFTP_KEY": "key",
    "DIP_SFTP_ACCOUNTS": "accounts",
}


def _sftp_pod() -> dict:
    """The sync task's pod, the only one with the platform's SFTP login key (24.2)."""
    from kubernetes.client import models as k8s

    return {"pod_override": k8s.V1Pod(spec=k8s.V1PodSpec(containers=[k8s.V1Container(
        name="base",
        env=[k8s.V1EnvVar(name=env, value_from=k8s.V1EnvVarSource(
                secret_key_ref=k8s.V1SecretKeySelector(name="dip-sftp", key=key, optional=True)))
             for env, key in SFTP_ENV.items()],
    )]))}  # fmt: skip


@dag(
    dag_id="sftp_sync",
    schedule="*/10 * * * *",
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    tags=["intake", "sftp"],
    doc_md=__doc__,
)
def sftp_sync():
    @task(executor_config=_sftp_pod())
    def sync() -> dict:
        import base64
        import io
        import os
        from datetime import UTC, datetime

        import paramiko

        from dip.contracts import dag_id_for, load_contracts
        from dip.sftp_sync import sync_account
        from dip.storage import S3Store

        host = os.environ["DIP_SFTP_HOST"]
        key_type, key_b64 = os.environ["DIP_SFTP_HOST_KEY"].split()[:2]
        pkey = paramiko.Ed25519Key.from_private_key(io.StringIO(os.environ["DIP_SFTP_KEY"]))
        store = S3Store(S3Hook(aws_conn_id="minio").get_conn())
        contracts = load_contracts()
        feeds: set[str] = set()
        failed: list[str] = []
        for account in os.environ["DIP_SFTP_ACCOUNTS"].split(","):
            ssh = paramiko.SSHClient()
            pinned = paramiko.PKey.from_type_string(key_type, base64.b64decode(key_b64))
            ssh.get_host_keys().add(host, key_type, pinned)
            ssh.set_missing_host_key_policy(paramiko.RejectPolicy())
            # One account failing (auth, network) must not strand the others' files: carry
            # on, trigger what moved, and fail the run at the end (check_accounts).
            try:
                ssh.connect(
                    host, username=account, pkey=pkey, look_for_keys=False, allow_agent=False,
                    timeout=30,
                )  # fmt: skip
                r = sync_account(ssh.open_sftp(), account, store, contracts, datetime.now(UTC))
            except Exception as exc:
                failed.append(f"{account}: {type(exc).__name__}: {exc}")
                print(f"FAILED  {account}: {type(exc).__name__}: {exc}")
                continue
            finally:
                ssh.close()
            for _, key in r.moved:
                print(f"moved   {account}: {key}")
            for path in r.waiting:
                print(f"waiting {account}: {path}")
            for path, why in r.refused:
                print(f"refused {account}: {path}: {why}")
            feeds.update(r.feeds)
        # Only feeds with a generated intake DAG (CSV and Excel); FHIR has its own DAG.
        dag_ids = [dag_id_for(f) for f in sorted(feeds)
                   if contracts[f].format_type in ("csv", "excel", "pdf", "x12")]  # fmt: skip
        return {"dag_ids": dag_ids, "failed": failed}

    @task
    def webhooks() -> list[str]:
        """16.2: audit the webhook calls written down since the last run; the feeds named."""
        from dip.storage import S3Store
        from dip.webhooks import audit_events

        store = S3Store(S3Hook(aws_conn_id="minio").get_conn())
        conn = PostgresHook(postgres_conn_id="warehouse").get_conn()
        try:
            feeds = audit_events(store, conn)
        finally:
            conn.close()
        print(f"webhook feeds to trigger: {feeds}")
        return feeds

    # all_done: files moved over SFTP are triggered even if the webhook audit failed;
    # check_accounts then fails the run.
    @task(trigger_rule="all_done")
    def dag_ids(result: dict | None, webhook_feeds: list[str] | None) -> list[str]:
        from dip.contracts import dag_id_for, load_contracts

        contracts = load_contracts()
        called = [dag_id_for(f) for f in webhook_feeds or [] if f in contracts
                  and contracts[f].format_type in ("csv", "excel", "pdf", "x12")]  # fmt: skip
        return sorted(set((result or {}).get("dag_ids", [])) | set(called))

    @task(trigger_rule="all_done")
    def check_accounts(result: dict | None, webhook_feeds: list[str] | None) -> None:
        if result is None:
            raise RuntimeError("the SFTP sync failed (see the sync task's log)")
        if result["failed"]:
            raise RuntimeError(f"accounts that failed to sync: {result['failed']}")
        if webhook_feeds is None:
            raise RuntimeError("the webhook audit failed (see the webhooks task's log)")

    result = sync()
    hooks = webhooks()
    triggers = TriggerDagRunOperator.partial(task_id="trigger_intake").expand(
        trigger_dag_id=dag_ids(result, hooks)
    )
    triggers >> check_accounts(result, hooks)


sftp_sync()
