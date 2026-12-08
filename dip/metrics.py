"""Warehouse metrics for Prometheus (Stage 3, S3.2): `python -m dip metrics-serve`.

A small exporter over the ops tables, scraped by Prometheus every 30 s. Every value is
computed at scrape time from fixed queries (no labels from free text but feed names, reason
codes and test names, all from contracts and the dbt project), so the series stay few:

  dip_intake_files{feed,status}                files ever recorded, by outcome
  dip_files_24h{feed,status}                   the same for files received in the last 24 h
  dip_rows_24h{feed,outcome}                   accepted / rejected rows, last 24 h
  dip_feed_last_received_timestamp_seconds{feed}  freshness: time() minus this
  dip_quarantine_open{feed,reason_code}        quarantine rows waiting for a person
  dip_dq_test_status{test_name,dq_category,status}  1 for each test's latest result
  dip_dq_test_failures{test_name}              failing rows in that latest result
  dip_incidents_open{feed,kind}                open incidents (FEED.LATE)
  dip_agent_runs_24h{agent,status}             agent runs, last 24 h (Stage 11, S11.4): a
                                               model step's (ok / failed) or a chain's
  dip_agent_fallback_runs_24h{agent}           step runs answered by the free fallback
  dip_approvals_decided_7d{agent,decision}     proposals approved, rejected or expired
  dip_model_spend_usd_today{provider}          metered spend today (UTC), live calls
  dip_model_calls_24h{agent,provider}          live model calls, last 24 h
  dip_model_latency_p95_seconds_24h{agent}     p95 model call latency, last 24 h
  dip_airflow_scheduler_heartbeat_age_seconds  the scheduler's last heartbeat, as the
                                               platform check saw it (S11.6)
  dip_backup_last_success_timestamp_seconds    when the newest good warehouse backup
                                               finished (14.1); none before the first
  dip_agent_denied_calls_1h{principal}         tool calls refused in the last hour (24.18)
  dip_slo_gold_files{feed,window}              files whose landing-to-gold outcome was
                                               decided in the window (16.4, docs/slos.md)
  dip_slo_gold_files_in_target{feed,window}    of those, files in gold within the target
  dip_landing_to_gold_p95_seconds_1d{feed}     p95 landing to gold, files in gold in 1 day
  dip_slo_rows{feed,window}                    rows received in the window (16.4)
  dip_slo_rows_quarantined{feed,window}        of those, rows quarantined
  dip_metrics_query_ok{query}                  1, or 0 when a query failed (a table not
                                               created yet, a missing grant)

It connects as `dip_metrics`, a login that can read only the columns these queries name
(column grants made where each table is created) and nothing in bronze, silver or gold.
Read-only and short statements by role settings. Works with psycopg 3 (dev) or psycopg2
(the Airflow image).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

# Stage 11 (S11.4): a model step's logical runs (an attempt and its restarts on the
# fallback, `<run id>@<provider>`), live calls of the last 24 hours. An attempt failed if a
# call in it errored (a failed call ends the attempt); the run failed if its last attempt
# did, and ran on the fallback if any attempt was answered by Gemini.
STEP_RUNS = (
    "attempts as (select step, split_part(run_id, '@', 1) as run, bool_or(status <> 'ok')"
    " as failed, bool_or(provider = 'gemini') as gemini, min(started_at) as t, run_id"
    " from ops.model_call where source = 'live' and step is not null"
    " and started_at > now() - interval '24 hours' group by step, run_id),"
    # on a tie in time, `<run>@<provider>` (the restart) sorts after `<run>`
    " step_runs as (select step, (array_agg(failed order by t desc, run_id desc))[1] as failed,"
    " bool_or(gemini) as on_fallback from attempts group by step, run)"
)

# 16.4: the SLOs' windows (docs/slos.md). Prometheus keeps one day of samples
# (infra/helm-values/prometheus.yaml), too little for a 3-day or 30-day window, and the events
# are rows in ops.intake_file, not counters: so each window's counts are computed here, in
# SQL, at scrape time, exactly, and survive a Prometheus restart. One `window` label, a fixed
# list: the multiwindow burn-rate alerts' pairs (1h/5m, 6h/30m, 3d/6h) and 30d for the budget.
SLO_WINDOWS = (("5m", "5 minutes"), ("30m", "30 minutes"), ("1h", "1 hour"), ("6h", "6 hours"),
               ("1d", "1 day"), ("3d", "3 days"), ("30d", "30 days"))  # fmt: skip
# Landing to gold: a file is good if its rows were in gold within this many seconds of it
# landing (provisional, docs/slos.md). Its outcome is decided when it reaches gold, or at
# landed_at + target if it has not by then (it is bad whether or not it gets there later).
GOLD_TARGET_SECONDS = 180
_WINDOWS = (
    "windows (w, span) as (values "
    + ", ".join(f"('{w}', interval '{span}')" for w, span in SLO_WINDOWS)
    + ")"
)
GOLD_DECIDED = (
    f"{_WINDOWS}, decided as (select feed,"
    f" coalesce(gold_at <= landed_at + interval '{GOLD_TARGET_SECONDS} seconds', false) as good,"
    f" least(coalesce(gold_at, 'infinity'::timestamptz),"
    f" landed_at + interval '{GOLD_TARGET_SECONDS} seconds') as decided_at"
    " from ops.intake_file where landed_at is not null and status <> 'quarantined'"
    f" and landed_at > now() - interval '30 days' - interval '{GOLD_TARGET_SECONDS} seconds')"
)
GOLD_BY_WINDOW = (
    " from decided d join windows on d.decided_at > now() - windows.span"
    " where d.decided_at <= now() group by 1, 2"
)
# Quarantine: rows of files received in the window. A file quarantined whole counts all its
# rows as quarantined, and at least one (a file whose rows could not be read at all still
# counts). Files quarantined for their name or channel are never read, so not counted.
ROWS_RECEIVED = (
    f"{_WINDOWS}, files as (select feed, received_at,"
    " case when status = 'quarantined' then greatest(accepted_count + rejected_count, 1)"
    " else accepted_count + rejected_count end as total_rows,"
    " case when status = 'quarantined' then greatest(accepted_count + rejected_count, 1)"
    " else rejected_count end as bad_rows"
    " from ops.intake_file where received_at > now() - interval '30 days')"
)
ROWS_BY_WINDOW = " from files f join windows on f.received_at > now() - windows.span group by 1, 2"

# name -> (help, type, sql). Each query returns label columns then one value column.
QUERIES: dict[str, tuple[str, str, str]] = {
    "dip_intake_files": (
        "Files recorded by the intake, by outcome.",
        "gauge",
        "select feed, status, count(*) from ops.intake_file group by 1, 2",
    ),
    "dip_files_24h": (
        "Files received in the last 24 hours, by outcome.",
        "gauge",
        "select feed, status, count(*) from ops.intake_file"
        " where received_at > now() - interval '24 hours' group by 1, 2",
    ),
    "dip_rows_24h": (
        "Rows accepted and rejected in files received in the last 24 hours.",
        "gauge",
        "select feed, 'accepted', sum(accepted_count) from ops.intake_file"
        " where received_at > now() - interval '24 hours' group by 1"
        " union all select feed, 'rejected', sum(rejected_count) from ops.intake_file"
        " where received_at > now() - interval '24 hours' group by 1",
    ),
    "dip_feed_last_received_timestamp_seconds": (
        "When the feed's newest file was received (Unix time).",
        "gauge",
        # Deliveries, as the late-file check counts them: a full-file feed that resends the
        # same content under a new name has one intake_file row but a new delivery.
        "select feed, extract(epoch from max(received_at)) from ops.intake_delivery group by 1",
    ),
    "dip_quarantine_open": (
        "Quarantine rows waiting for a person.",
        "gauge",
        "select feed, reason_code, count(*) from ops.quarantine where status = 'open'"
        " group by 1, 2",
    ),
    "dip_dq_test_status": (
        "1 for each dbt test's latest result.",
        "gauge",
        "select test_name, dq_category, status, 1 from ("
        " select distinct on (test_name) test_name, dq_category, status from ops.dq_results"
        " order by test_name, recorded_at desc) latest",
    ),
    "dip_dq_test_failures": (
        "Failing rows in each dbt test's latest result.",
        "gauge",
        "select test_name, coalesce(failures, 0) from ("
        " select distinct on (test_name) test_name, failures from ops.dq_results"
        " order by test_name, recorded_at desc) latest",
    ),
    "dip_incidents_open": (
        "Open incidents, such as FEED.LATE.",
        "gauge",
        "select feed, kind, count(*) from ops.incident where closed_at is null group by 1, 2",
    ),
    # Stage 11 (S11.4): the agents. `agent` is a model step (incident, triage, profile, map,
    # review: its runs from ops.model_call, live calls only) or a whole chain (incident_chain
    # from ops.agent_run, intake_team from ops.intake_job, by their own finished statuses;
    # running, queued and skipped are not outcomes yet). A step's run is one logical run with
    # its restarts on the fallback (`<run id>@gemini`): it failed if its last attempt did, and
    # it ran on the fallback if any attempt was answered by Gemini. Labels come from fixed
    # lists, never free text.
    "dip_agent_runs_24h": (
        "Agent runs started in the last 24 hours, by agent and outcome.",
        "gauge",
        f"with {STEP_RUNS} select agent, status, count(*) from ("
        " select step as agent, case when failed then 'failed' else 'ok' end as status"
        " from step_runs"
        " union all select 'incident_chain', status from ops.agent_run"
        " where started_at > now() - interval '24 hours'"
        " and status not in ('running', 'skipped')"
        " union all select 'intake_team', status from ops.intake_job"
        " where created_at > now() - interval '24 hours'"
        " and status not in ('queued', 'running')) runs group by 1, 2",
    ),
    "dip_agent_fallback_runs_24h": (
        "Agent step runs in the last 24 hours answered by the free fallback provider.",
        "gauge",
        f"with {STEP_RUNS} select step, count(*) from step_runs where on_fallback group by 1",
    ),
    "dip_approvals_decided_7d": (
        "Proposals decided (or expired) in the last 7 days, by agent and decision.",
        "gauge",
        # executed and failed (an execution that failed) were both approved by a person
        "select agent_id, case when status in ('executed', 'failed') then 'approved'"
        " else status end,"
        " count(*) from ops.approvals where status in ('approved', 'executed', 'rejected',"
        " 'expired', 'failed') and coalesce(decided_at, expires_at) > now() - interval '7 days'"
        " group by 1, 2",
    ),
    "dip_model_spend_usd_today": (
        "Metered model spend today (UTC), live calls, by provider (dip.agents.llm.cost_usd).",
        "gauge",
        "select provider, sum(cost_usd) from ops.model_call where source = 'live'"
        " and started_at >= date_trunc('day', now() at time zone 'UTC') at time zone 'UTC'"
        " group by 1",
    ),
    "dip_model_calls_24h": (
        "Live model calls in the last 24 hours, by agent step and provider.",
        "gauge",
        "select step, provider, count(*) from ops.model_call where source = 'live'"
        " and step is not null and started_at > now() - interval '24 hours' group by 1, 2",
    ),
    "dip_model_latency_p95_seconds_24h": (
        "95th percentile latency of live model calls in the last 24 hours, by agent step.",
        "gauge",
        "select step, percentile_cont(0.95) within group (order by latency_ms) / 1000.0"
        " from ops.model_call where source = 'live' and step is not null"
        " and started_at > now() - interval '24 hours' group by 1",
    ),
    # Stage 11 (S11.6): the scheduler's heartbeat as the platform check last saw it, aged
    # to now (it keeps growing while the scheduler, or the check itself, is down).
    "dip_airflow_scheduler_heartbeat_age_seconds": (
        "Seconds since the Airflow scheduler's last heartbeat seen by the platform check.",
        "gauge",
        "select extract(epoch from now() - observed) from ops.platform_check"
        " where check_name = 'scheduler_heartbeat' and observed is not null"
        " order by at desc limit 1",
    ),
    # Stage 14 (14.1): the newest good backup (dip/backup.py). No series until the first
    # one (not 0, which BackupMissing would read as 56 years old): the rule's absent()
    # term covers a backup that never succeeds.
    "dip_backup_last_success_timestamp_seconds": (
        "When the newest successful warehouse backup finished (Unix time).",
        "gauge",
        "select extract(epoch from max(finished_at)) from ops.backup where status = 'ok'"
        " having max(finished_at) is not null",
    ),
    # 24.18: tool calls the MCP server (or the approvals page) refused in the last hour, by
    # principal: an agent's id from its policy file, or `human` for any person, never a
    # person's name. A spike is the AgentCallsDenied alert.
    "dip_agent_denied_calls_1h": (
        "Tool calls refused in the last hour (ops.audit_log), by agent, or human for a person.",
        "gauge",
        "select case when principal like 'human:%' then 'human' else principal end, count(*)"
        " from ops.audit_log where decision = 'denied' and at > now() - interval '1 hour'"
        # 16.2: a vendor's refused webhook is not an agent's refused call
        " and principal not like 'vendor:%'"
        " group by 1",
    ),
    # 16.4: the SLOs (docs/slos.md). Feed and window labels only.
    "dip_slo_gold_files": (
        "Files whose landing-to-gold outcome was decided in the window (not quarantined whole).",
        "gauge",
        f"with {GOLD_DECIDED} select d.feed, windows.w, count(*){GOLD_BY_WINDOW}",
    ),
    "dip_slo_gold_files_in_target": (
        f"Of those, files whose rows were in gold within {GOLD_TARGET_SECONDS} s of landing.",
        "gauge",
        f"with {GOLD_DECIDED} select d.feed, windows.w, count(*) filter (where d.good)"
        f"{GOLD_BY_WINDOW}",
    ),
    "dip_landing_to_gold_p95_seconds_1d": (
        "95th percentile seconds from landing to gold, files that reached gold in 1 day.",
        "gauge",
        "select feed, percentile_cont(0.95) within group"
        " (order by extract(epoch from gold_at - landed_at)) from ops.intake_file"
        " where gold_at > now() - interval '1 day' and landed_at is not null group by 1",
    ),
    "dip_slo_rows": (
        "Rows in files received in the window (a file quarantined whole: at least 1).",
        "gauge",
        f"with {ROWS_RECEIVED} select f.feed, windows.w, sum(f.total_rows){ROWS_BY_WINDOW}",
    ),
    "dip_slo_rows_quarantined": (
        "Of those, rows quarantined (rejected, or in a file quarantined whole).",
        "gauge",
        f"with {ROWS_RECEIVED} select f.feed, windows.w, sum(f.bad_rows){ROWS_BY_WINDOW}",
    ),
}
LABELS: dict[str, tuple[str, ...]] = {
    "dip_intake_files": ("feed", "status"),
    "dip_files_24h": ("feed", "status"),
    "dip_rows_24h": ("feed", "outcome"),
    "dip_feed_last_received_timestamp_seconds": ("feed",),
    "dip_quarantine_open": ("feed", "reason_code"),
    "dip_dq_test_status": ("test_name", "dq_category", "status"),
    "dip_dq_test_failures": ("test_name",),
    "dip_incidents_open": ("feed", "kind"),
    "dip_agent_runs_24h": ("agent", "status"),
    "dip_agent_fallback_runs_24h": ("agent",),
    "dip_approvals_decided_7d": ("agent", "decision"),
    "dip_model_spend_usd_today": ("provider",),
    "dip_model_calls_24h": ("agent", "provider"),
    "dip_model_latency_p95_seconds_24h": ("agent",),
    "dip_airflow_scheduler_heartbeat_age_seconds": (),
    "dip_backup_last_success_timestamp_seconds": (),
    "dip_agent_denied_calls_1h": ("principal",),
    "dip_slo_gold_files": ("feed", "window"),
    "dip_slo_gold_files_in_target": ("feed", "window"),
    "dip_landing_to_gold_p95_seconds_1d": ("feed",),
    "dip_slo_rows": ("feed", "window"),
    "dip_slo_rows_quarantined": ("feed", "window"),
}


def _escape(value: Any) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _number(value: Any) -> str:
    return "0" if value is None else repr(float(value))


def render(run: Callable[[str], Iterable[tuple]]) -> str:
    """The exposition text: every query's series, plus whether each query worked. `run`
    executes one SQL statement and returns its rows; a failure marks that query 0 and
    leaves its series out, so one missing table never hides the rest."""
    out: list[str] = []
    ok: dict[str, int] = {}
    for name, (help_text, kind, sql) in QUERIES.items():
        try:
            rows = list(run(sql))
        except Exception:  # noqa: BLE001 - reported as dip_metrics_query_ok 0
            ok[name] = 0
            continue
        ok[name] = 1
        out += [f"# HELP {name} {help_text}", f"# TYPE {name} {kind}"]
        for row in rows:
            *labels, value = row
            pairs = ",".join(
                f'{k}="{_escape(v)}"' for k, v in zip(LABELS[name], labels, strict=True)
            )
            out.append(f"{name}{{{pairs}}} {_number(value)}")
    out += ["# HELP dip_metrics_query_ok 1 if the query ran.", "# TYPE dip_metrics_query_ok gauge"]
    out += [f'dip_metrics_query_ok{{query="{n}"}} {v}' for n, v in ok.items()]
    return "\n".join(out) + "\n"


def _connect(dsn: str):
    try:
        import psycopg
    except ImportError:  # the Airflow image ships psycopg2
        import psycopg2 as psycopg  # type: ignore[no-redef]
    conn = psycopg.connect(dsn, connect_timeout=3)  # never hold the scrape on a dead server
    conn.autocommit = True
    return conn


class _Runner:
    """One connection, reopened after an error (a restarted Postgres, a dropped link)."""

    def __init__(self, dsn: str):
        self.dsn = dsn
        self.conn = None

    def __call__(self, sql: str) -> list[tuple]:
        if self.conn is None or self.conn.closed:
            self.conn = _connect(self.dsn)
        try:
            cur = self.conn.cursor()
            try:
                cur.execute(sql)
                return cur.fetchall()
            finally:
                cur.close()
        except Exception:
            if getattr(self.conn, "closed", True):
                self.conn = None
            raise


def serve(port: int, dsn: str | None = None) -> None:
    runner = _Runner(dsn or os.environ["DIP_METRICS_DSN"])

    class Handler(BaseHTTPRequestHandler):
        # One request at a time, so a client that connects and sends nothing must not
        # hold the server: its socket times out and the next scrape is served.
        timeout = 10

        def do_GET(self):  # noqa: N802 - http.server's name
            if self.path not in ("/metrics", "/healthz"):
                self.send_error(404)
                return
            body = b"ok\n" if self.path == "/healthz" else render(runner).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt, *args):  # scrapes every 30 s: keep the log quiet
            pass

    print(f"dip metrics on :{port}/metrics", flush=True)
    # One request at a time: the scrapes share one connection, and come every 30 s.
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()  # noqa: S104 - in a pod
