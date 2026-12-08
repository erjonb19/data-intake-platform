"""16.4: SLOs and error budgets. The landing time (ObjectStore.modified, the intake), the gold
time (mark_gold), the exporter's SLO queries, the intake API's request counter, and the rules,
dashboard and docs agreeing on the targets. The rules' behaviour is promtool's (CI)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from dip import BUCKET_LANDING
from dip.contracts import REPO_ROOT, load_contracts
from dip.intake import process_file
from dip.intake_api import create_app
from dip.metrics import GOLD_TARGET_SECONDS, LABELS, QUERIES, SLO_WINDOWS, render
from dip.storage import LocalStore, S3Store
from dip.warehouse import mark_gold
from tests.unit.test_intake import FakeWarehouse
from tests.unit.test_intake_api import FEED, GOOD, KEYS, clients, contracts, post

SLO_QUERIES = ("dip_slo_gold_files", "dip_slo_gold_files_in_target", "dip_slo_rows",
               "dip_slo_rows_quarantined")  # fmt: skip


# --- the landing time -------------------------------------------------------------------


def test_local_store_gives_when_an_object_was_written(tmp_path):
    store = LocalStore(tmp_path)
    before = datetime.now(UTC) - timedelta(seconds=2)
    store.put(BUCKET_LANDING, "f/a.csv", b"x")
    t = store.modified(BUCKET_LANDING, "f/a.csv")
    assert t.tzinfo is not None and before <= t <= datetime.now(UTC) + timedelta(seconds=2)


def test_s3_store_reads_last_modified_from_a_head():
    landed = datetime(2026, 12, 6, 9, 30, tzinfo=UTC)

    class Client:
        def head_object(self, Bucket, Key):  # noqa: N803 - boto3's names
            assert (Bucket, Key) == ("landing", "f/a.csv")
            return {"LastModified": landed, "ContentLength": 1, "Metadata": {}}

    assert S3Store(Client()).modified("landing", "f/a.csv") == landed


def test_the_intake_records_when_the_file_landed(tmp_path):
    store = LocalStore(tmp_path)
    key = f"{FEED}/elig_20261022.csv"
    store.put(BUCKET_LANDING, key, GOOD)
    landed = store.modified(BUCKET_LANDING, key)
    wh = FakeWarehouse()
    o = process_file(store, wh, load_contracts()[FEED], key,
                     now=datetime(2026, 10, 22, 12, tzinfo=UTC))  # fmt: skip
    assert o.status == "loaded"
    [rec] = wh.intake
    assert rec.landed_at == landed  # not received_at, the processing time
    assert rec.received_at == datetime(2026, 10, 22, 12, tzinfo=UTC)


# --- the gold time ----------------------------------------------------------------------


class FakeConn:
    def __init__(self, rowcount=3, fail=False):
        self.sql, self.params, self.rowcount, self.fail = [], [], rowcount, fail
        self.committed = self.rolled_back = False

    def cursor(self):
        conn = self

        class Cur:
            rowcount = conn.rowcount

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params=()):
                if conn.fail:
                    raise RuntimeError("server closed the connection")
                conn.sql.append(sql)
                conn.params.append(params)

        return Cur()

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def test_mark_gold_is_one_idempotent_update_of_the_feeds_loaded_files():
    conn = FakeConn(rowcount=2)
    built_from = datetime(2026, 12, 6, 9, tzinfo=UTC)
    assert mark_gold(conn, "healthcare.claims", built_from) == 2
    [sql] = conn.sql
    assert sql.startswith("update ops.intake_file set gold_at = now() where feed = %s")
    assert "gold_at is null" in sql  # a rerun sets nothing again
    assert "landed_at is not null" in sql  # files from before 16.4 stay out of the SLO
    assert "status in ('loaded', 'loaded_with_rejections')" in sql  # never a quarantined file
    assert "received_at <= %s" in sql  # only files recorded before the build started
    assert conn.params == [("healthcare.claims", built_from)]
    assert conn.committed


def test_mark_gold_rolls_back_and_raises_on_error():
    conn = FakeConn(fail=True)
    with pytest.raises(RuntimeError):
        mark_gold(conn, "healthcare.claims", datetime.now(UTC))
    assert conn.rolled_back and not conn.committed


@pytest.mark.parametrize("dag", ["feed_intake.py", "fhir_intake.py"])
def test_the_dags_mark_gold_only_after_the_dbt_build(dag):
    src = (REPO_ROOT / "dags" / dag).read_text("utf-8")
    build, mark = src.index('run_dbt(dsn, "build"'), src.index("mark_gold(")
    assert src.index("started = datetime.now(UTC)") < build < mark


def test_the_migration_adds_both_times_and_grants_them_to_the_exporter():
    sql = (REPO_ROOT / "dip/sql/migrations/0007_landing_to_gold.sql").read_text("utf-8")
    assert "ADD COLUMN IF NOT EXISTS landed_at timestamptz" in sql
    assert "ADD COLUMN IF NOT EXISTS gold_at timestamptz" in sql
    assert "GRANT SELECT (landed_at, gold_at) ON ops.intake_file TO dip_metrics" in sql
    assert "FUNCTION ops.grant_metrics_slo()" in sql  # reapply_grants calls it on deploy


# --- the exporter -----------------------------------------------------------------------


def test_slo_queries_have_feed_and_window_labels_only():
    for name in SLO_QUERIES:
        assert LABELS[name] == ("feed", "window")
        sql = QUERIES[name][2]
        for w, span in SLO_WINDOWS:
            assert f"('{w}', interval '{span}')" in sql
    assert LABELS["dip_landing_to_gold_p95_seconds_1d"] == ("feed",)


def test_the_gold_queries_count_decided_files_and_leave_out_quarantined_ones():
    for name in ("dip_slo_gold_files", "dip_slo_gold_files_in_target"):
        sql = QUERIES[name][2]
        assert f"interval '{GOLD_TARGET_SECONDS} seconds'" in sql
        assert "status <> 'quarantined'" in sql
        assert "landed_at is not null" in sql
        # decided by now: in gold, or past landed_at + target without it
        assert "d.decided_at <= now()" in sql
    assert "filter (where d.good)" in QUERIES["dip_slo_gold_files_in_target"][2]


def test_slo_series_render_with_their_window():
    text = render(lambda sql: (
        [("healthcare.claims", "1h", 4)] if sql == QUERIES["dip_slo_gold_files"][2] else []
    ))  # fmt: skip
    assert 'dip_slo_gold_files{feed="healthcare.claims",window="1h"} 4.0' in text


# --- the intake API's availability ------------------------------------------------------


def requests_total(api) -> dict[str, int]:
    out = {}
    for line in api.get("/metrics").text.splitlines():
        if line.startswith("dip_intake_api_requests_total{"):
            code = line.split('code="')[1].split('"')[0]
            out[code] = int(float(line.rsplit(" ", 1)[1]))
    return out


def test_requests_are_counted_by_status_class_including_refusals(tmp_path):
    api = TestClient(create_app(LocalStore(tmp_path), contracts(), clients(),
                                auth_fails_per_minute=1))  # fmt: skip
    assert post(api).status_code == 202
    assert post(api, key="wrong").status_code == 401
    # The address had its one 401 this minute: FailedAuthLimit answers 429 itself.
    assert post(api, filename="elig_20261023.csv").status_code == 429
    for _ in range(3):  # probes and scrapes are not counted
        api.get("/healthz")
        api.get("/metrics")
    assert requests_total(api) == {"2xx": 1, "3xx": 0, "4xx": 2, "5xx": 0}


def test_a_request_that_raises_counts_as_5xx(tmp_path):
    class Broken(LocalStore):
        def put(self, *a, **kw):
            raise RuntimeError("disk gone")

    app = create_app(Broken(tmp_path), contracts(), clients())
    api = TestClient(app, raise_server_exceptions=False)
    assert post(api, key=KEYS["healthcare"]).status_code == 500
    assert requests_total(api)["5xx"] == 1


# --- rules, dashboard and docs agree ----------------------------------------------------


def test_rules_dashboard_and_docs_use_the_same_targets():
    rules = yaml.safe_load((REPO_ROOT / "observability/prometheus/rules.yml").read_text("utf-8"))
    [group] = [g for g in rules["groups"] if g["name"] == "dip-slo"]
    by_name = {r.get("record") or r.get("alert"): r for r in group["rules"]}
    assert by_name["dip:slo_gold_burn_rate"]["expr"].rstrip().endswith("/ 0.05")  # 95%
    assert by_name["dip:slo_quarantine_burn_rate"]["expr"].rstrip().endswith("/ 0.01")  # 99%
    assert by_name["dip:slo_api_burn_rate"]["expr"].rstrip().endswith("/ 0.005")  # 99.5%
    alerts = [r for r in group["rules"] if "alert" in r]
    assert {r["alert"] for r in alerts} == {
        "LandingToGoldBudgetBurn", "QuarantineBudgetBurn", "IntakeApiBudgetBurn"}  # fmt: skip
    assert {r["labels"]["severity"] for r in alerts} == {"critical", "warning"}
    docs = (REPO_ROOT / "docs/slos.md").read_text("utf-8")
    for needle in (f"{GOLD_TARGET_SECONDS} s", "95%", "99%", "99.5%", "provisional"):
        assert needle in docs, needle
    for alert in ("LandingToGoldBudgetBurn", "QuarantineBudgetBurn", "IntakeApiBudgetBurn"):
        assert alert in docs, alert
    assert "docs/slos.md" in str(by_name["LandingToGoldBudgetBurn"]["annotations"])
    assert not (Path(REPO_ROOT) / "docs/runbooks/slos.md").exists()  # model input: not there
    dash = (REPO_ROOT / "observability/grafana/slos.json").read_text("utf-8")
    assert "dip:slo_gold_burn_rate" in dash and "Error budget left" in dash
