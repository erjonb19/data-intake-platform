# Observability: metrics, alerts, dashboards and lineage (Stage 3, S3.2 and S3.3)

An opt-in profile, `profiles = ["core", "observability"]`. CI's E2E always deploys it. On
the laptop, turn it on only when working on monitoring, because it needs about 0.8 GB more
(requests; up to 1.7 GB at the limits, Marquez's JVM the largest; PLAN.md section 5):

```bash
TF_VAR_profiles='["core", "observability"]' bash scripts/up.sh
kubectl -n dip-obs port-forward svc/prometheus-server 9090:80   # http://localhost:9090
kubectl -n dip-obs port-forward svc/grafana 3000:80             # http://localhost:3000, user admin
kubectl -n dip-obs port-forward svc/marquez-web 3001:3000       # lineage UI, http://localhost:3001
terraform -chdir=infra/terraform output -raw grafana_admin_password
```

## What runs

| Piece | Where | What it does |
|---|---|---|
| Prometheus (the plain `prometheus-community/prometheus` chart, not kube-prometheus-stack) | `dip-obs` | Scrapes every 30 s, keeps 1 day, and evaluates `observability/prometheus/rules.yml`. There is no Alertmanager, node-exporter, kube-state-metrics, pushgateway, or cluster-wide RBAC |
| statsd-exporter (the Airflow chart's own) | `dip-airflow` | Turns Airflow's StatsD metrics into Prometheus metrics (`airflow_*`). Enabled only with this profile |
| Warehouse exporter (`python -m dip metrics-serve`, `dip/metrics.py`) | `dip-data` | Feed metrics from the ops tables (`dip_*`). Runs in the platform image as the `dip_metrics` login |
| Grafana (`grafana-community/grafana`) | `dip-obs` | Two provisioned, read-only dashboards: Feeds, and DAG runs. No anonymous access and no sign-up |
| Marquez 0.51.1, API and web UI | `dip-obs` | Receives OpenLineage events on the shared Postgres's `marquez` database. Search (OpenSearch) is off |

## The warehouse exporter's access

`dip_metrics` is a login with column grants on the ops columns its queries name, and
nothing else:

- `ops.intake_file`: feed, status, row counts, received_at
- `ops.intake_delivery`: feed, received_at (freshness counts every delivery, as the
  late-file check does, so a resend of the same content is an arrival)
- `ops.quarantine`: feed, reason_code, status
- `ops.dq_results`: test name, category, status, failures, time
- `ops.incident`: feed, kind, closed_at

It cannot read bronze, silver, gold, the research tiers, a quarantine row's detail or record
reference, file names, or the audit log. It is read-only, with 10 s statements and at most
3 connections (`infra/terraform/files/postgres-roles.sql`).

The grants are made where each table is created, by `ops.grant_metrics_reader()` in
`dip/sql/migrations/0001_baseline.sql`, which `dip/sla.py` and the dbt `store_dq_results` hook also call. So
a table created later is readable as soon as it exists. A query that cannot run yet shows
as `dip_metrics_query_ok{query=...} 0`, and the other queries still report.
`tests/integration/test_metrics.py` connects as the role and checks both what it reads and
what it is refused.

## Metrics and alerts

| Metric | Meaning |
|---|---|
| `dip_intake_files{feed,status}` / `dip_files_24h` | Files, all time and in the last 24 h, by outcome |
| `dip_rows_24h{feed,outcome}` | Rows accepted and rejected, last 24 h |
| `dip_feed_last_received_timestamp_seconds{feed}` | Freshness: `time() -` this |
| `dip_quarantine_open{feed,reason_code}` | Quarantine rows waiting for a person |
| `dip_dq_test_status{test_name,dq_category,status}`, `dip_dq_test_failures` | Each dbt test's latest result |
| `dip_incidents_open{feed,kind}` | Open incidents (`FEED.LATE`) |
| `airflow_dagrun_failed_count{dag_id}`, `airflow_dagrun_duration{dag_id}`, ... | Airflow, via StatsD |
| `dip_agent_denied_calls_1h{principal}` | Tool calls refused in the last hour, by agent, or `human` (24.18) |
| `dip_intake_api_refused_total{reason}` | Intake API uploads refused: `unauthorized` (no key, or an unknown one) or `forbidden` (a key sending to a feed outside its patterns; the API's own `/metrics`; 24.18) |
| `dip_slo_gold_files{feed,window}`, `dip_slo_gold_files_in_target`, `dip_landing_to_gold_p95_seconds_1d{feed}`, `dip_slo_rows{feed,window}`, `dip_slo_rows_quarantined`, `dip_intake_api_requests_total{code}` | The SLOs' sources (16.4, [slos.md](slos.md)) |

Alerts (`observability/prometheus/rules.yml`) appear on Prometheus's `/alerts` page:

- **FeedLate**: an open `FEED.LATE` incident
- **QuarantineRateHigh**: over 20% of a feed's files quarantined in 24 h
- **RowRejectionRateHigh**: over 10% of rows rejected
- **DataQualityError**: a dbt test's latest result is an error. A warning is a finding, not an alert
- **DagRunFailing**: a failed run in the last hour
- **MetricsQueryFailing**, **TargetDown**
- **AgentCallsDenied**: 5 or more tool calls refused in an hour for one agent, or for people
  together (`principal="human"`) (24.18)
- **IntakeApiAuthFailures**: over 20 uploads with no or a wrong key in 15 minutes (24.18)
- **IntakeBacklogHigh**: over 40 files waiting in landing for 30 minutes (16.1, `dip_intake_backlog_files` from the intake API)
- **LandingToGoldBudgetBurn**, **QuarantineBudgetBurn**, **IntakeApiBudgetBurn**: an SLO burns its error budget
  too fast (16.4; definitions, targets and what to do: [slos.md](slos.md))

The thresholds suit the demo feeds. The E2E quarantines files on purpose, so after a run
QuarantineRateHigh fires for those feeds. Nothing is sent anywhere, since there is no
Alertmanager.

## Tests

- **CI lint:** `promtool check rules` and `promtool test rules` run on `rules_test.yml`,
  which checks each alert's labels and text on given series. The dashboards must also match
  their generator, `observability/grafana/make_dashboards.py`; edit that, not the JSON.
- **CI E2E:** `tests/e2e/observability.py` runs after the file-feed cases. It checks that all
  three targets are up, that every exporter query runs as `dip_metrics`, that the feeds the
  E2E ran have metrics, that Airflow's StatsD metrics are present, and that the 7 rules are
  loaded. It also checks that Grafana is up, refuses an anonymous API call, and has both
  dashboards.

## Lineage in Marquez (S3.3)

The platform's own emitter (`dip/lineage.py`, R6) sends three kinds of event:

- **intake:** a landed file goes to its raw copy, bronze and quarantine
- **dbt:** one job per model, with columns, description and test results
- **extract:** the shareable tier goes to the extract files

In the cluster, Airflow sends the intake and dbt events. No DAG builds extracts: run
`dip extract build` with `OPENLINEAGE_URL` pointing at Marquez (`kubectl -n dip-obs
port-forward svc/marquez 5000:5000`, then `OPENLINEAGE_URL=http://127.0.0.1:5000`) to add
the extract leg. The E2E checks file to gold only; the FHIR to OMOP to extract path is
checked by `tests/integration/test_lineage.py` (events to a file, not to Marquez).

The events go to Marquez through `OPENLINEAGE_URL`, which Terraform sets for Airflow only
with this profile. Without it, emitting is a no-op. Over HTTP it is best effort: lineage
describes data that is already committed, so an unreachable Marquez is printed in the task
log and counted, but never fails a run (`tests/unit/test_lineage.py`).

`tests/e2e/lineage.py` walks Marquez's graph upstream from two gold tables
(`gold.member_eligibility`, `gold.invoice_match`). It requires the feed's intake job
among their ancestors, and a run of that job that read the landed fixture. Marquez draws
the graph from each job's latest version, so after several runs the graph shows only the
last run's files; which file each run read is in the job's run history. It also requires
the gold table to carry its dbt test results (the
`dataQualityAssertions` facet). The same walk passed against a local Marquez 0.51.1 on
Postgres 17. Marquez's bundled Flyway warns that Postgres 17 is untested, but its
migrations run.

**A known limit:** every CSV, Excel and PDF feed loads the one table `bronze.csv_record`.
Dataset-level lineage therefore joins all file feeds at that node, so an eligibility gold
table also has the finance intake jobs among its ancestors. The per-feed path is still
there, in the job chain (`intake.<feed>` then `dbt.build.dbt.<model>`). Per-feed bronze
datasets, a symlink facet or a partition per feed, are a follow-up.
