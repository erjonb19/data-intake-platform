"""Writes the Grafana dashboards (python observability/grafana/make_dashboards.py).

Four dashboards over Prometheus: feeds (files, quarantine and rejection rates, freshness,
open quarantine, DQ results, late incidents), DAG runs (Airflow's StatsD metrics),
agents (Stage 11, S11.4: runs, failures, fallback, decisions, spend, latency) and SLOs
(16.4: error budgets and burn rates). The JSON is
generated so the panels stay consistent; edit this file, not the JSON.
"""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).parent
DS = {"type": "prometheus", "uid": "prometheus"}
FEEDS_DESC = "Files, quarantine, freshness and data quality per feed (ops tables via dip-metrics)."
DAGS_DESC = "Airflow DAG and task metrics from StatsD (the Airflow chart's statsd-exporter)."
AGENTS_DESC = (
    "Agent runs, failures, fallback, approvals and metered model spend"
    " (ops.model_call, ops.agent_run, ops.intake_job, ops.approvals via dip-metrics)."
)


def panel(pid, title, kind, exprs, x, y, w=12, h=8, unit=None, legend=None, desc=""):
    targets = [
        {"refId": chr(65 + i), "datasource": DS, "expr": e,
         "legendFormat": (legend or [""] * len(exprs))[i],
         **({"instant": True, "format": "table"} if kind == "table" else {})}
        for i, e in enumerate(exprs)
    ]  # fmt: skip
    p = {
        "id": pid,
        "title": title,
        "description": desc,
        "type": kind,
        "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": targets,
        "fieldConfig": {"defaults": {"unit": unit} if unit else {}, "overrides": []},
        "options": {},
    }
    if kind == "table":
        p["transformations"] = [{"id": "merge", "options": {}}]
    return p


def dashboard(uid, title, panels, desc):
    return {
        "uid": uid,
        "title": title,
        "description": desc,
        "tags": ["data-intake-platform"],
        "timezone": "utc",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "30s",
        "time": {"from": "now-6h", "to": "now"},
        "editable": False,
        "panels": panels,
    }


def feeds():
    return dashboard("dip-feeds", "Feeds", [
        panel(1, "Files received (24 h) by outcome", "timeseries",
              ["sum by (feed, status) (dip_files_24h)"], 0, 0,
              legend=["{{feed}} {{status}}"]),
        panel(2, "Files quarantined whole (24 h)", "timeseries",
              ['sum by (feed) (dip_files_24h{status="quarantined"})'
               " / sum by (feed) (dip_files_24h)"], 12, 0, unit="percentunit",
              legend=["{{feed}}"], desc="Alert QuarantineRateHigh fires over 20%."),
        panel(3, "Rows rejected (24 h)", "timeseries",
              ['sum by (feed) (dip_rows_24h{outcome="rejected"}) / sum by (feed) (dip_rows_24h)'],
              0, 8, unit="percentunit", legend=["{{feed}}"],
              desc="Alert RowRejectionRateHigh fires over 10%."),
        panel(4, "Freshness: time since the newest file", "timeseries",
              ["time() - dip_feed_last_received_timestamp_seconds"], 12, 8, unit="s",
              legend=["{{feed}}"]),
        panel(5, "Open late-file incidents (FEED.LATE)", "stat",
              ['sum(dip_incidents_open{kind="FEED.LATE"}) or vector(0)'], 0, 16, w=6),
        panel(6, "Open quarantine rows by reason", "table",
              ["sum by (feed, reason_code) (dip_quarantine_open)"], 6, 16, w=18),
        panel(7, "dbt tests: latest result", "table",
              ["dip_dq_test_status", "dip_dq_test_failures"], 0, 24, w=24, h=10,
              desc="Alert DataQualityError fires on error or fail; warnings are findings."),
    ], FEEDS_DESC)  # fmt: skip


def dag_runs():
    return dashboard("dip-dag-runs", "DAG runs", [
        panel(1, "Failed DAG runs (1 h)", "timeseries",
              ["sum by (dag_id) (increase(airflow_dagrun_failed_count[1h]))"
               " or sum by (dag_id) (airflow_dagrun_failed_count"
               " unless airflow_dagrun_failed_count offset 1h)"], 0, 0,
              legend=["{{dag_id}}"], desc="Alert DagRunFailing fires above 0."),
        panel(2, "Successful run duration (p50)", "timeseries",
              ['airflow_dagrun_duration{quantile="0.5"}'], 12, 0, unit="s",
              legend=["{{dag_id}}"]),
        panel(3, "Task successes and failures (1 h)", "timeseries",
              ["sum(increase(airflow_ti_successes[1h]))",
               "sum(increase(airflow_ti_failures[1h]))"], 0, 8,
              legend=["succeeded", "failed"]),
        panel(4, "Scheduler heartbeat (per min)", "timeseries",
              ["rate(airflow_scheduler_heartbeat[5m]) * 60"], 12, 8, legend=["heartbeat"]),
        panel(5, "Scrape targets up", "table", ["up"], 0, 16, w=24, h=6),
    ], DAGS_DESC)  # fmt: skip


def agents():
    runs = "sum by (agent) (dip_agent_runs_24h)"
    decided = 'sum by (agent) (dip_approvals_decided_7d{decision=~"approved|rejected|expired"})'
    return dashboard("dip-agents", "Agents", [
        panel(1, "Runs (24 h) by agent and outcome", "timeseries",
              ["sum by (agent, status) (dip_agent_runs_24h)"], 0, 0,
              legend=["{{agent}} {{status}}"],
              desc="A model step's runs (ok or failed) and each chain's by its status."),
        panel(2, "Failure rate (24 h)", "timeseries",
              [f'sum by (agent) (dip_agent_runs_24h{{status="failed"}}) / {runs}'], 12, 0,
              unit="percentunit", legend=["{{agent}}"],
              desc="Alert AgentFailureRateHigh fires above 25% with at least 4 runs."),
        panel(3, "Fallback rate (24 h)", "timeseries",
              ['sum by (agent) (dip_agent_fallback_runs_24h)'
               ' / sum by (agent) (dip_agent_runs_24h{status=~"ok|failed"})'], 0, 8,
              unit="percentunit", legend=["{{agent}}"],
              desc="Step runs answered by the free fallback. Alert AgentFallbackRateHigh: 50%."),
        panel(4, "Approval and rejection rate (7 d)", "timeseries",
              [f'sum by (agent) (dip_approvals_decided_7d{{decision="approved"}}) / {decided}',
               f'sum by (agent) (dip_approvals_decided_7d{{decision="rejected"}}) / {decided}'],
              12, 8, unit="percentunit",
              legend=["{{agent}} approved", "{{agent}} rejected"],
              desc="Of the agent's proposals a person decided (or let expire) in 7 days."),
        panel(5, "Model spend today (UTC)", "timeseries",
              ["sum by (provider) (dip_model_spend_usd_today)"], 0, 16, unit="currencyUSD",
              legend=["{{provider}}"],
              desc="Metered (errs high). Alert ModelSpendDailyHigh fires above $0.50."),
        panel(6, "Model calls (24 h)", "timeseries",
              ["sum by (agent) (dip_model_calls_24h)"], 12, 16, legend=["{{agent}}"]),
        panel(7, "Model call latency p95 (24 h)", "timeseries",
              ["dip_model_latency_p95_seconds_24h"], 0, 24, unit="s", legend=["{{agent}}"]),
    ], AGENTS_DESC)  # fmt: skip


def slos():
    """16.4: the error budgets (docs/slos.md). Budget left = 1 - the 30-day burn rate: 100%
    untouched, 0 spent, below 0 overspent. The intake API's budget is shown over one day,
    the most Prometheus keeps."""
    return dashboard("dip-slos", "SLOs and error budgets", [
        panel(1, "Error budget left (30 d)", "bargauge",
              ['1 - dip:slo_gold_burn_rate{window="30d"}',
               '1 - dip:slo_quarantine_burn_rate{window="30d"}',
               '1 - dip:slo_api_burn_rate{window="1d"}'], 0, 0, w=24, unit="percentunit",
              legend=["{{feed}} landing to gold", "{{feed}} quarantine",
                      "intake API availability (1 d)"],
              desc="Provisional targets: landing to gold 95% within 180 s, quarantine 99% of"
                   " rows not quarantined, intake API 99.5% not 5xx (docs/slos.md)."),
        panel(2, "Landing to gold: burn rate", "timeseries",
              ['dip:slo_gold_burn_rate{window=~"1h|6h|3d"}'], 0, 8,
              legend=["{{feed}} {{window}}"],
              desc="Pages at 14.4x (1h and 5m) or 6x (6h and 30m); a ticket at 1x (3d, 6h)."),
        panel(3, "Landing to gold p95 (1 d)", "timeseries",
              ["dip_landing_to_gold_p95_seconds_1d"], 12, 8, unit="s", legend=["{{feed}}"],
              desc="Files that reached gold in the last day. Target: 180 s."),
        panel(4, "Quarantine: burn rate", "timeseries",
              ['dip:slo_quarantine_burn_rate{window=~"1h|6h|3d"}'], 0, 16,
              legend=["{{feed}} {{window}}"],
              desc="Pages at 14.4x (1h and 5m) or 6x (6h and 30m); a ticket at 1x (3d, 6h)."),
        panel(5, "Intake API: availability", "timeseries",
              ['1 - dip:slo_api_error_ratio{window=~"1h|1d"}'], 12, 16, unit="percentunit",
              legend=["{{window}}"],
              desc="Requests not answered 5xx (not /healthz or /metrics). Target: 99.5%."),
    ], "Error budgets and burn rates of the platform's SLOs (docs/slos.md).")  # fmt: skip


if __name__ == "__main__":
    for name, d in (("feeds.json", feeds()), ("dag-runs.json", dag_runs()),
                    ("agents.json", agents()), ("slos.json", slos())):  # fmt: skip
        (HERE / name).write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"wrote {name}")
