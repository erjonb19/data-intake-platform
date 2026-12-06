"""24.38: Postgres takes TCP logins only over TLS, and its clients check its certificate.

From the host, through the NodePort (WAREHOUSE_DSN), with the cluster's CA from
Terraform's state (`terraform output -raw ca_cert_pem`, in DIP_CA_FILE):

  - a login that refuses TLS (sslmode=disable) is turned away by pg_hba.conf;
  - verify-full against the CA for localhost works, over TLS 1.2 or newer (`pg_stat_ssl`);
  - verify-full fails for a name the certificate does not carry (the same server, reached
    at 127.0.0.1 but checked as another name), and against another CA (the public roots
    botocore ships), so the check is real and not a fallback to `require`.

In the cluster (part 2), with KUBECONFIG: the long-running pods that log in to Postgres
run with PGSSLMODE=verify-full and the CA file their PGSSLROOTCERT names.

    WAREHOUSE_DSN=... DIP_CA_FILE=... KUBECONFIG=... python tests/e2e/postgres_tls.py
"""

from __future__ import annotations

import os
import subprocess
import sys

import botocore
import psycopg

# (namespace, deployment, container); dip-metrics only with the observability profile.
CLIENTS = [
    ("dip-data", "mcp", "mcp"),
    ("dip-data", "approvals", "approvals"),
    ("dip-data", "dip-metrics", "exporter"),
    ("dip-airflow", "airflow-scheduler", "scheduler"),
    ("dip-airflow", "airflow-api-server", "api-server"),
    ("dip-airflow", "airflow-dag-processor", "dag-processor"),
]
ENV_CHECK = ("import os; f = os.environ.get('PGSSLROOTCERT', '');"
             " print(os.environ.get('PGSSLMODE'), f, os.path.isfile(f))")  # fmt: skip


def refused(why: str, **kwargs) -> str | None:
    """None when a login with these settings fails as it should (its error contains
    `why`); otherwise what went wrong."""
    try:
        psycopg.connect(os.environ["WAREHOUSE_DSN"], connect_timeout=10, **kwargs).close()
        return "accepted"
    except psycopg.OperationalError as e:
        return None if why in str(e) else f"refused, but not for {why!r}: {e}"


def in_cluster() -> list[str]:
    failures = []
    for ns, deploy, container in CLIENTS:
        kc = ["kubectl", "-n", ns]
        if subprocess.run([*kc, "get", "deployment", deploy], capture_output=True).returncode:
            if deploy != "dip-metrics":
                failures.append(f"{ns}/{deploy}: not found")
            continue
        out = subprocess.run([*kc, "exec", f"deploy/{deploy}", "-c", container, "--",
                              "python", "-c", ENV_CHECK],
                             capture_output=True, text=True, timeout=60)  # fmt: skip
        got = out.stdout.split()
        if out.returncode or len(got) != 3 or got[0] != "verify-full" or got[2] != "True":
            failures.append(f"{ns}/{deploy}: PGSSLMODE, PGSSLROOTCERT, CA file present ="
                            f" {out.stdout.strip() or out.stderr.strip()[-200:]}")  # fmt: skip
        else:
            print(f"  {ns}/{deploy}: verify-full, CA at {got[1]}")
    return failures


def main() -> int:
    ca = os.environ["DIP_CA_FILE"]
    failures = []
    if (why := refused("no pg_hba.conf entry", sslmode="disable")) and "SSL off" not in why:
        failures.append(f"a login without TLS: {why}")

    dsn = os.environ["WAREHOUSE_DSN"]
    try:
        with psycopg.connect(dsn, sslmode="verify-full", sslrootcert=ca,
                             connect_timeout=10) as conn, conn.cursor() as cur:  # fmt: skip
            cur.execute("select ssl, version from pg_stat_ssl where pid = pg_backend_pid()")
            ssl, version = cur.fetchone()
        if not ssl or version not in ("TLSv1.2", "TLSv1.3"):
            failures.append(f"verify-full login not over TLS 1.2+: ssl={ssl} {version}")
    except psycopg.OperationalError as e:
        version = "?"
        failures.append(f"verify-full against the cluster's CA failed: {e}")

    # The NodePort is on 127.0.0.1; libpq connects there and checks the certificate for `host`.
    if why := refused("does not match host name", sslmode="verify-full", sslrootcert=ca,
                      host="not-postgres.invalid", hostaddr="127.0.0.1"):  # fmt: skip
        failures.append(f"verify-full for a name not in the certificate: {why}")
    public_roots = os.path.join(os.path.dirname(botocore.__file__), "cacert.pem")
    if why := refused("certificate verify failed", sslmode="verify-full",
                      sslrootcert=public_roots):  # fmt: skip
        failures.append(f"verify-full against another CA: {why}")

    if os.environ.get("KUBECONFIG"):
        failures += in_cluster()

    for f in failures:
        print(f"FAIL: {f}", file=sys.stderr)
    if not failures:
        where = "; in-cluster clients on verify-full" if os.environ.get("KUBECONFIG") else ""
        print(f"PASS postgres TLS: plain logins refused; verify-full on {version} for localhost,"
              f" refused for another name and another CA{where}")  # fmt: skip
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
