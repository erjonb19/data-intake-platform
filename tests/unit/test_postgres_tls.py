"""24.38 (part 1): Postgres serves TLS and takes TCP logins only over it."""

from __future__ import annotations

import re
from pathlib import Path

TF = Path(__file__).resolve().parents[2] / "infra" / "terraform"


def test_pg_hba_takes_tcp_logins_only_over_tls():
    tls = (TF / "tls.tf").read_text("utf-8")
    hba = re.search(r'"pg_hba.conf" = <<-EOT\n(.*?)\n\s*EOT', tls, re.S).group(1)
    rules = [ln.split() for ln in hba.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    assert rules == [["local", "all", "all", "trust"],
                     ["hostssl", "all", "all", "all", "scram-sha-256"]]  # fmt: skip


def test_the_server_turns_tls_on_with_its_key_copied_private():
    pg = (TF / "postgres.tf").read_text("utf-8")
    for arg in ('"ssl=on"', '"ssl_key_file=/tls/server.key"', '"hba_file=/etc/dip-pg/pg_hba.conf"',
                '"ssl_min_protocol_version=TLSv1.2"'):  # fmt: skip
        assert arg in pg, arg
    assert "install -m 0600 /tls-src/tls.key /tls/server.key" in pg


def test_the_certificate_names_every_way_clients_reach_postgres():
    tls = (TF / "tls.tf").read_text("utf-8")
    for name in ("local.postgres_host", '"postgres"', '"localhost"'):
        assert name in tls, name
    assert '"server_auth"' in tls


def test_marquez_checks_the_certificate():
    marquez = (TF / "marquez.tf").read_text("utf-8")
    url = "/marquez?sslmode=verify-full&sslrootcert=${local.pg_verify_env.PGSSLROOTCERT}"
    assert url in marquez
    assert 'kubernetes_config_map_v1.ca["obs"]' in marquez
    assert "mount_path = local.ca_dir" in marquez


# 24.38 (part 2): every client checks the certificate (verify-full, the CA mounted).

WORKLOADS = ("kubernetes_deployment_v1", "kubernetes_job_v1", "kubernetes_cron_job_v1")
# What marks a pod as a Postgres client: libpq's host, Airflow's metadata database, or a
# warehouse DSN read from a Secret (by key, or the whole Secret with env_from).
PG_MARKS = ("PGHOST", "SQL_ALCHEMY_CONN", '"warehouse"')


def blocks(text: str, kind: str) -> list[tuple[str, str]]:
    """(name, body) of each `resource "<kind>" "<name>" { ... }`, by matching braces."""
    out = []
    for m in re.finditer(rf'resource "{kind}" "([^"]+)" \{{', text):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        out.append((m.group(1), text[m.end() : i]))
    return out


def all_tf() -> str:
    return "\n".join(f.read_text("utf-8") for f in sorted(TF.glob("*.tf")))


def test_every_secret_with_a_dsn_also_sets_verify_full():
    """A Secret a pod reads whole (env_from) and that holds a warehouse login also carries
    PGSSLMODE and PGSSLROOTCERT. airflow-connections is read key by key (the chart's pods get
    the setting from airflow.yaml); dip-agent-chain and dip-intake-team are read by Airflow
    task pods too; postgres-credentials is the server's own."""
    tf = all_tf()
    shared = {"airflow", "postgres"}
    missing = [name for name, body in blocks(tf, "kubernetes_secret_v1")
               if name not in shared and ("local.postgres_host" in body or "PGHOST" in body)
               and "merge(local.pg_verify_env" not in body]  # fmt: skip
    assert missing == []


def test_every_postgres_client_pod_mounts_the_ca_and_verifies():
    tf = all_tf()
    secrets = {name for name, body in blocks(tf, "kubernetes_secret_v1")
               if "merge(local.pg_verify_env" in body}  # fmt: skip
    assert {"approvals", "mcp", "metrics", "platform_check", "backup", "backup_postgres"} <= secrets
    clients, bad = [], []
    for kind in WORKLOADS:
        for name, body in blocks(tf, kind):
            reads = [s for s in secrets if f"kubernetes_secret_v1.{s}." in body or
                     f"kubernetes_secret_v1.{s}[0]" in body]  # fmt: skip
            if not (reads or any(m in body for m in PG_MARKS)):
                continue
            clients.append(name)
            verifies = "for_each = local.pg_verify_env" in body or reads
            mounts = "mount_path = local.ca_dir" in body
            mounts = mounts and 'kubernetes_config_map_v1.ca["' in body
            if not (verifies and mounts):
                bad.append(name)
    assert set(clients) >= {"postgres_roles", "postgres_audit_owner", "warehouse_init",
                            "platform_check", "approvals", "mcp", "mcp_airflow_viewer",
                            "metrics", "backup", "airflow_pools"}  # fmt: skip
    assert bad == []


def test_both_backup_steps_mount_the_ca():
    jobs = dict(blocks((TF / "backups.tf").read_text("utf-8"), "kubernetes_cron_job_v1"))
    backup = jobs["backup"]
    assert backup.count("mount_path = local.ca_dir") == 2


def test_the_ca_configmap_holds_the_certificate_only():
    tls = (TF / "tls.tf").read_text("utf-8")
    ca = dict(blocks(tls, "kubernetes_config_map_v1"))["ca"]
    assert '"ca.crt" = tls_self_signed_cert.ca.cert_pem' in ca
    assert "private_key" not in ca
    assert 'PGSSLMODE     = "verify-full"' in tls and 'PGSSLROOTCERT = "/etc/dip-ca/ca.crt"' in tls


def test_every_airflow_pod_verifies():
    import yaml

    values = yaml.safe_load((TF.parent / "helm-values" / "airflow.yaml").read_text("utf-8"))
    want = [{"name": "PGSSLMODE", "value": "verify-full"},
            {"name": "PGSSLROOTCERT", "value": "/etc/dip-ca/ca.crt"}]  # fmt: skip
    assert yaml.safe_load(values["extraEnv"]) == want
    assert values["migrateDatabaseJob"]["env"] == want
    assert values["createUserJob"]["env"] == want
    assert {"name": "dip-ca", "configMap": {"name": "dip-ca"}} in values["volumes"]
    mount = {"name": "dip-ca", "mountPath": "/etc/dip-ca", "readOnly": True}
    assert mount in values["volumeMounts"]


def test_the_proof_pods_verify():
    for script in ("proof_drills.py", "proof_intake.py"):
        text = (TF.parents[1] / "scripts" / script).read_text("utf-8")
        assert '{"name": "PGSSLMODE", "value": "verify-full"}' in text, script
        assert '"configMap": {"name": "dip-ca"}' in text, script


def test_the_e2e_driver_verifies():
    e2e = (TF.parents[1] / "scripts" / "e2e.sh").read_text("utf-8")
    assert "PGSSLMODE=verify-full" in e2e and "export DIP_CA_FILE PGSSLMODE PGSSLROOTCERT" in e2e
