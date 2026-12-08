"""Research-data intake: Synthea FHIR bundles from MinIO landing into the warehouse.

Every file in `landing/healthcare.fhir_patient_bundle/` gets an immutable raw copy, is
validated against the `fhir_bundle` data contract, and is either loaded into
`bronze.fhir_resource` or quarantined with reason codes in `ops.quarantine`. Then dbt
builds silver (flattened FHIR), gold (OMOP CDM 5.4, restricted) and the de-identified
shareable tier, and runs their tests.
All data on this feed is synthetic (Synthea).
"""

from __future__ import annotations

import pendulum
from airflow.providers.amazon.aws.hooks.s3 import S3Hook
from airflow.providers.postgres.hooks.postgres import PostgresHook
from airflow.sdk import dag, task

FEED = "healthcare.fhir_patient_bundle"


def _deid_key_pod() -> dict:
    """The transform task's pod, the only one with the de-identification key (24.2): it is
    not in the chart's global secret list, so no other Airflow pod holds it. Optional, so a
    missing Secret fails in install_key with its own message, not as a pod that never starts."""
    from kubernetes.client import models as k8s

    return {"pod_override": k8s.V1Pod(spec=k8s.V1PodSpec(containers=[k8s.V1Container(
        name="base",
        env=[k8s.V1EnvVar(name="DIP_DEID_KEY", value_from=k8s.V1EnvVarSource(
            secret_key_ref=k8s.V1SecretKeySelector(name="dip-deid", key="key", optional=True)))],
    )]))}  # fmt: skip


def _dsn(hook: PostgresHook) -> str:
    from dip.dbt_runner import connection_dsn

    return connection_dsn(hook.get_connection("warehouse"))


@dag(
    dag_id="fhir_intake",
    schedule=None,
    start_date=pendulum.datetime(2026, 1, 1, tz="UTC"),
    catchup=False,
    max_active_runs=1,
    tags=["research", "fhir", "intake"],
)
def fhir_intake():
    @task
    def intake() -> dict:
        from dip import BUCKET_LANDING, lineage
        from dip.contracts import load_contracts
        from dip.intake import process_file
        from dip.storage import S3Store
        from dip.warehouse import Warehouse

        store = S3Store(S3Hook(aws_conn_id="minio").get_conn())
        hook = PostgresHook(postgres_conn_id="warehouse")
        warehouse = Warehouse(hook.get_conn())
        emitter = lineage.Emitter()  # OPENLINEAGE_URL: Marquez, observability profile
        warehouse.init()
        contract = load_contracts()[FEED]
        statuses = []
        # Only this feed's prefix; other feeds get their own DAGs.
        for key in store.list(BUCKET_LANDING, f"{FEED}/"):
            o = process_file(store, warehouse, contract, key)
            lineage.intake_event(emitter, _dsn(hook), FEED, o)
            print(
                f"{o.status:<24} {key} accepted={o.accepted} rejected={o.rejected} {o.reason_codes}"
            )
            statuses.append(o.status)
        return {s: statuses.count(s) for s in sorted(set(statuses))}

    # 16.1: in the dip_dbt pool with the file feeds' builds (feed_intake.py).
    @task(executor_config=_deid_key_pod(), pool="dip_dbt")
    def transform(intake_summary: dict) -> None:
        import os
        from datetime import UTC, datetime

        from dip import vocab
        from dip.dbt_runner import run_dbt
        from dip.deid import install_key
        from dip.warehouse import mark_gold

        hook = PostgresHook(postgres_conn_id="warehouse")
        dsn = _dsn(hook)
        conn = hook.get_conn()
        if vocab.needs_load(conn):
            concepts, maps_to = vocab.load(conn, vocab.fetch(vocab.CACHE_DIR))
            print(f"loaded vocabulary: {concepts} concepts, {maps_to} 'Maps to' rows")
        # The key comes from the dip-deid Kubernetes Secret; only its fingerprint is logged.
        fingerprint = install_key(conn, os.environ.get("DIP_DEID_KEY"))
        print(f"de-identification key fingerprint: {fingerprint}")
        print(f"intake summary: {intake_summary}")
        # Everything but the file-feed models: each file feed's own DAG builds those, so two
        # DAGs never rebuild the same table at once and one feed's checks can't fail another.
        started = datetime.now(UTC)
        run_dbt(dsn, "build", "--exclude", "tag:file_feed")  # raises if the build fails
        # 16.4: the bundles recorded before the build are in the top tier now (gold_at, the
        # landing-to-gold SLO, docs/slos.md), as feed_intake.py does for the file feeds.
        gold_conn = hook.get_conn()
        try:
            print(f"{mark_gold(gold_conn, FEED, started)} file(s) reached gold")
        finally:
            gold_conn.close()

    transform(intake())


fhir_intake()
