#!/usr/bin/env bash
# Run the end-to-end tests against the running stack (after smoke.sh): the research-track
# FHIR flow, then the file-feed cases in tests/e2e/cases.yaml.
# Needs boto3, psycopg and pyyaml: uses .venv if present (requirements/e2e.txt or dev.txt).
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
require terraform kubectl

AIRFLOW_URL="$(tf output -raw airflow_url)"
MINIO_URL="$(tf output -raw minio_api_url)"
AIRFLOW_PASSWORD="$(tf output -raw airflow_admin_password)"
MINIO_USER="$(tf output -raw minio_root_user)"
MINIO_PASSWORD="$(tf output -raw minio_root_password)"
WAREHOUSE_DSN="$(tf output -raw warehouse_dsn)"
COHORT_READER_DSN="$(tf output -raw cohort_reader_dsn)"
export AIRFLOW_URL MINIO_URL AIRFLOW_PASSWORD MINIO_USER MINIO_PASSWORD WAREHOUSE_DSN COHORT_READER_DSN

py="$(python_bin)"
for venv_py in "$REPO_ROOT/.venv/bin/python" "$REPO_ROOT/.venv/Scripts/python.exe"; do
  [[ -x "$venv_py" ]] && py="$venv_py" && break
done

# Stage 2: the SFTP channel. The e2e reaches the server through a port-forward (no new
# host port, so an existing cluster needs no rebuild) with each vendor's own key.
SFTP_PORT="${SFTP_PORT:-2222}"
SFTP_KEY_DIR="$(mktemp -d)"
# Git Bash on Windows: a /tmp path the native Python can open too.
command -v cygpath >/dev/null 2>&1 && SFTP_KEY_DIR="$(cygpath -m "$SFTP_KEY_DIR")"
pids=()
# Set before anything can fail: the vendor keys and port-forwards never outlive the run.
cleanup() { kill "${pids[@]}" 2>/dev/null || true; rm -rf "$SFTP_KEY_DIR"; }
trap cleanup EXIT
SFTP_HOST_KEY="$(tf output -raw sftp_host_key)"
export SFTP_PORT SFTP_KEY_DIR SFTP_HOST_KEY
tf output -json sftp_vendor_keys | "$py" -c '
import json, os, sys
for account, key in json.load(sys.stdin).items():
    path = os.path.join(os.environ["SFTP_KEY_DIR"], account + ".key")
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)  # never world-readable
    with os.fdopen(fd, "wb") as f:
        f.write(key.encode())
'
kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-data \
  port-forward svc/sftp "$SFTP_PORT:22" >/dev/null 2>&1 &
pids+=("$!")

# Stage 2: the intake API, also through a port-forward, with each vendor's API key.
API_PORT="${API_PORT:-8001}"
INTAKE_API_URL="http://127.0.0.1:$API_PORT"
INTAKE_API_KEYS="$(tf output -json intake_api_keys)"
export INTAKE_API_URL INTAKE_API_KEYS
kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-data \
  port-forward svc/intake-api "$API_PORT:8000" >/dev/null 2>&1 &
pids+=("$!")

wait_port() {
  local _
  for _ in $(seq 1 30); do
    (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null && return 0
    sleep 1
  done
  die "port-forward to 127.0.0.1:$1 did not come up"
}
wait_port "$SFTP_PORT"
wait_port "$API_PORT"

"$py" "$REPO_ROOT/tests/e2e/fhir_intake.py"
# Stage 1+: the table-driven file-feed cases (tests/e2e/cases.yaml).
"$py" "$REPO_ROOT/tests/e2e/run.py"

# 22.1: the healthcare gold export, from the eligibility and claims the cases above loaded:
# dbt builds gold_shareable from the runner, then `dip extract build --package
# healthcare-gold` writes the package, checked against its contract and against gold.
# dbt: the dev venv's if it has one, else its own venv from requirements/dbt.txt (the
# hash-locked set the Airflow and MCP images install; nothing new).
dbt_bin=""
for c in "$REPO_ROOT/.venv/bin/dbt" "$REPO_ROOT/.venv/Scripts/dbt.exe" \
         "$REPO_ROOT/.venv-dbt/bin/dbt" "$REPO_ROOT/.venv-dbt/Scripts/dbt.exe"; do
  [[ -x "$c" ]] && dbt_bin="$c" && break
done
if [[ -z "$dbt_bin" ]]; then
  log "installing dbt from requirements/dbt.txt into .venv-dbt (for the gold export check)"
  "$(python_bin)" -m venv "$REPO_ROOT/.venv-dbt"
  dbt_py="$REPO_ROOT/.venv-dbt/bin/python"
  [[ -x "$dbt_py" ]] || dbt_py="$REPO_ROOT/.venv-dbt/Scripts/python.exe"
  "$dbt_py" -m pip install -q --require-hashes --no-deps -r "$REPO_ROOT/requirements/build.txt"
  "$dbt_py" -m pip install -q --require-hashes --no-deps --no-build-isolation \
    -r "$REPO_ROOT/requirements/dbt.txt"
  dbt_bin="$REPO_ROOT/.venv-dbt/bin/dbt"
  [[ -x "$dbt_bin" ]] || dbt_bin="$REPO_ROOT/.venv-dbt/Scripts/dbt.exe"
fi
DIP_DBT_BIN="$dbt_bin" "$py" "$REPO_ROOT/tests/e2e/gold_export.py"

# Stage 3: the observability profile, when deployed (CI's E2E deploys it).
if tf output -json profiles | grep -q '"observability"'; then
  PROM_PORT="${PROM_PORT:-9090}"
  GRAFANA_PORT="${GRAFANA_PORT:-3000}"
  kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-obs \
    port-forward svc/prometheus-server "$PROM_PORT:80" >/dev/null 2>&1 &
  pids+=("$!")
  kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-obs \
    port-forward svc/grafana "$GRAFANA_PORT:80" >/dev/null 2>&1 &
  pids+=("$!")
  wait_port "$PROM_PORT"
  wait_port "$GRAFANA_PORT"
  PROMETHEUS_URL="http://127.0.0.1:$PROM_PORT" GRAFANA_URL="http://127.0.0.1:$GRAFANA_PORT" \
    GRAFANA_PASSWORD="$(tf output -raw grafana_admin_password)" \
    "$py" "$REPO_ROOT/tests/e2e/observability.py"
  # S3.3: lineage from a landed file to gold, in Marquez.
  MARQUEZ_PORT="${MARQUEZ_PORT:-5000}"
  kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-obs \
    port-forward svc/marquez "$MARQUEZ_PORT:5000" >/dev/null 2>&1 &
  pids+=("$!")
  wait_port "$MARQUEZ_PORT"
  MARQUEZ_URL="http://127.0.0.1:$MARQUEZ_PORT" "$py" "$REPO_ROOT/tests/e2e/lineage.py"
fi

# Stage 3 (S3.4): the deployed MCP Read tier, after everything above has run (its tools
# read the quarantine, runs, metrics and lineage those left behind).
MCP_PORT="${MCP_PORT:-8765}"
kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-data \
  port-forward svc/mcp "$MCP_PORT:8765" >/dev/null 2>&1 &
pids+=("$!")
wait_port "$MCP_PORT"
OBSERVABILITY=0
tf output -json profiles | grep -q '"observability"' && OBSERVABILITY=1
MCP_URL="http://127.0.0.1:$MCP_PORT" MCP_READER_KEY="$(tf output -raw mcp_reader_key)" \
  OBSERVABILITY="$OBSERVABILITY" "$py" "$REPO_ROOT/tests/e2e/mcp_read.py"

# Stage 4 (S4.5): one break-and-fix loop through the deployed stack: it closes the
# eligibility feed's missing-column group (the corrected file loads, the entries are
# superseded). Every scenario's model-driven loop runs on recordings in CI's test job.
MCP_URL="http://127.0.0.1:$MCP_PORT" MCP_READER_KEY="$(tf output -raw mcp_reader_key)" \
  MCP_TRIAGE_KEY="$(tf output -raw mcp_triage_key)" "$py" "$REPO_ROOT/tests/e2e/break_loop.py"

# Stage 10 (S10.2): intake jobs queued from a new vendor's sample under landing/_onboard/
# (the agent_chain DAG's intake_jobs task) and from an executed propose_contract_change.
MCP_URL="http://127.0.0.1:$MCP_PORT" MCP_READER_KEY="$(tf output -raw mcp_reader_key)" \
  MCP_TRIAGE_KEY="$(tf output -raw mcp_triage_key)" MCP_TEAM_KEYS="$(tf output -json mcp_team_keys)" \
  DIP_RUN_TOKEN_KEY="$(tf output -raw run_token_key)" "$py" "$REPO_ROOT/tests/e2e/intake_jobs.py"

# Stage 9 (S9.2): the approvals page, after the break loop left an executed approval and
# a denied Act call behind. It runs as its own login (dip_approver).
APPROVALS_PORT="${APPROVALS_PORT:-8081}"
kubectl --kubeconfig "$(tf output -raw kubeconfig_path)" -n dip-data \
  port-forward svc/approvals "$APPROVALS_PORT:8081" >/dev/null 2>&1 &
pids+=("$!")
wait_port "$APPROVALS_PORT"
APPROVALS_URL="http://127.0.0.1:$APPROVALS_PORT" APPROVALS_TOKEN="$(tf output -raw approvals_token)"   "$py" "$REPO_ROOT/tests/e2e/approvals_page.py"

PROMETHEUS_URL=""
if tf output -json profiles | grep -q '"observability"'; then
  PROMETHEUS_URL="http://127.0.0.1:${PROM_PORT:-9090}"
fi

# Stage 14 (14.1): one warehouse backup now (`dip backup now`, a Job from the
# warehouse-backup CronJob), after the cases above loaded gold: the dump is in
# s3://backups/, matches its ops.backup row and reads back with pg_restore --list.
KUBECONFIG="$(tf output -raw kubeconfig_path)" PROMETHEUS_URL="$PROMETHEUS_URL" \
  "$py" "$REPO_ROOT/tests/e2e/backup.py"

# Stage 14 (14.2): the restore drill, on the dump just written: `dip drill drop_table`
# drops gold.member_eligibility after its snapshot, `dip restore --latest --verify` brings
# it back from s3://backups/ (through warehouse_restore) and compares; the time to restore
# goes in the job summary. Here rather than a proof-workflow job: see PLAN.md, 2026-11-09.
KUBECONFIG="$(tf output -raw kubeconfig_path)" "$py" "$REPO_ROOT/tests/e2e/restore.py"

# Stage 11 (S11.6): the scheduler_down drill, last (it stops scheduling for a few minutes).
# The platform check runs on demand from its CronJob; dip drill runs only against kind-dip.
KUBECONFIG="$(tf output -raw kubeconfig_path)" PROMETHEUS_URL="$PROMETHEUS_URL" \
  "$py" "$REPO_ROOT/tests/e2e/platform_drill.py"

# 13.4: metrics-server works and both HPAs read their pods' CPU (the 1 to 3 pods load test
# is the proof workflow's `scaling` job).
KUBECONFIG="$(tf output -raw kubeconfig_path)" "$py" "$REPO_ROOT/tests/e2e/autoscaling.py"

# 13.2: a rollout of the intake API and `dip rollback intake-api`, each without dropping
# below one available pod (maxUnavailable: 0).
KUBECONFIG="$(tf output -raw kubeconfig_path)" "$py" "$REPO_ROOT/tests/e2e/rollback.py"

# 13.1: no container was restarted for failing its liveness or startup probe during the
# run. A probe that can never pass restarts its pod in a loop, and every check above could
# still pass between restarts (#159's review found one: the approvals gateway's Host check).
# Reading the events must succeed (set -e): a check that read nothing must not pass.
kubeconfig="$(tf output -raw kubeconfig_path)"
events="$(kubectl --kubeconfig "$kubeconfig" get events -A --field-selector reason=Killing \
  -o jsonpath='{range .items[*]}{.involvedObject.namespace}/{.involvedObject.name}: {.message}{"\n"}{end}')"
kills="$(grep -iE 'failed (liveness|startup) probe' <<<"$events" || true)"
[[ -z "$kills" ]] || die "containers restarted by a liveness or startup probe:
$kills"
log "no container restarted by a liveness or startup probe"

# 24.15: every namespace enforces Pod Security baseline, and no pod this repo defines would
# fail restricted. The pods that still would (SFTP, Marquez, the charts' pods) are printed.
KUBECONFIG="$kubeconfig" "$py" "$REPO_ROOT/tests/e2e/pod_security.py"
# 24.16: the NetworkPolicies are enforced: a pod outside the platform's namespaces cannot
# reach Postgres or MinIO, and a pod labelled as an Airflow task pod can.
KUBECONFIG="$kubeconfig" "$py" "$REPO_ROOT/tests/e2e/network_policy.py"

# 24.41: airflow-logs expires objects after 30 days, and no other bucket expires anything.
"$py" "$REPO_ROOT/tests/e2e/log_retention.py"

# 24.38: Postgres takes TCP logins only over TLS, and its certificate checks out against the
# cluster's CA for localhost.
ca_file="$(mktemp)"
tf output -raw ca_cert_pem > "$ca_file"
WAREHOUSE_DSN="$WAREHOUSE_DSN" DIP_CA_FILE="$ca_file" "$py" "$REPO_ROOT/tests/e2e/postgres_tls.py"
rm -f "$ca_file"

# 13.3: the bad_release drill, last: a release whose pod never gets Ready stalls with the
# old pod serving, the platform check opens PLATFORM.ROLLOUT_STALLED (and ReleaseStalled
# fires), and `dip rollback intake-api` closes it. After the liveness check above, though
# its pod crashes at start rather than failing a probe.
KUBECONFIG="$kubeconfig" PROMETHEUS_URL="$PROMETHEUS_URL" \
  "$py" "$REPO_ROOT/tests/e2e/bad_release.py"
