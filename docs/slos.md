# Service level objectives and error budgets (16.4)

Three SLOs, each over a rolling **30-day window**. Every target here is **provisional**
(owner, 2026-12-03): set from numbers measured on a GitHub-hosted runner (the CI E2E and the
19.3 scale job), each with its source and arithmetic, until Stage 19 measures at scale.
Then the targets get revised and this page says so.

| SLO | Good events / valid events | Target (provisional) | Error budget (30 d) |
|---|---|---|---|
| Landing to gold | files in gold within 180 s of landing / files decided | 95% (so p95 ≤ 180 s) | 5% of files |
| Quarantine rate | rows not quarantined / rows received | 99% | 1% of rows |
| Intake API availability | requests not answered 5xx / requests answered | 99.5% | 0.5% of requests |

Burn rate = a window's error ratio / the error budget. A burn rate of 1 spends exactly the
budget in 30 days; 14.4 spends 2% of it in an hour.

## Where the numbers come from

| Data | Source | Exposed as |
|---|---|---|
| When a file landed | the landing object's S3 `LastModified` (`ObjectStore.modified`), stored by the intake in `ops.intake_file.landed_at` (migration 0007) | |
| When its rows reached gold | set by the feed's DAG after its dbt build succeeds (`dip/warehouse.py`, `mark_gold`): `ops.intake_file.gold_at` | |
| Landing-to-gold counts per window | `dip-metrics` (`dip/metrics.py`), computed in SQL at scrape time | `dip_slo_gold_files{feed,window}`, `dip_slo_gold_files_in_target{feed,window}` |
| Landing-to-gold p95, last day | `dip-metrics` | `dip_landing_to_gold_p95_seconds_1d{feed}` |
| Rows and quarantined rows per window | `dip-metrics`, from `ops.intake_file` | `dip_slo_rows{feed,window}`, `dip_slo_rows_quarantined{feed,window}` |
| Intake API requests by status class | the intake API's own `/metrics` (`dip/intake_api.py`, `RequestCounter`) | `dip_intake_api_requests_total{code}` (2xx, 3xx, 4xx, 5xx) |
| Burn rates | `observability/prometheus/rules.yml`, group `dip-slo` | `dip:slo_gold_burn_rate`, `dip:slo_quarantine_burn_rate`, `dip:slo_api_error_ratio`, `dip:slo_api_burn_rate` |

**Why the warehouse windows are counted in SQL.** The events are rows in `ops.intake_file`,
not counters, and Prometheus keeps one day of samples (`infra/helm-values/prometheus.yaml`),
too little for a 3-day alert window or a 30-day budget. So `dip-metrics` counts each window
(`window` label: 5m, 30m, 1h, 6h, 1d, 3d, 30d) exactly at every scrape, and a Prometheus
restart loses nothing. The labels are the feed and the window only: 7 windows per feed.

**The intake API's windows** come from its counter through `rate()`, so they are bounded by
Prometheus's one day: 5m, 30m, 1h, 2h, 6h, 1d. Its budget panel shows the last day, not 30.

The **Grafana dashboard "SLOs and error budgets"** (`dip-slos`, from
`observability/grafana/make_dashboards.py`) shows the budget left (1 - the 30-day burn rate:
100% untouched, 0 spent, below 0 overspent), the burn rates, the landing-to-gold p95 and the
API's availability.

## The alerts

Multiwindow, multi-burn-rate alerts, as in the Google SRE workbook: the long window says
enough of the budget went, the short one says it is still going (so an alert clears soon
after the problem stops). Each alert is one name with two severities:

| Severity | Condition | Budget spent when it fires |
|---|---|---|
| critical (page) | burn > 14.4 over 1h **and** 5m, or > 6 over 6h **and** 30m | 2% in 1 hour, or 5% in 6 hours |
| warning (ticket) | burn > 1 over 3d **and** 6h (intake API: > 3 over 1d and 2h) | 10% in 3 days (API: 10% in 1 day) |

The API's ticket pair differs because Prometheus keeps one day. The labels say which: `slo`,
`feed` (warehouse SLOs) and `window` (the long window that fired). There is no Alertmanager
(PLAN.md section 5): alerts show in Prometheus (`/alerts`) and Grafana and are sent nowhere.
`promtool test rules` (CI) checks for each SLO that a fast burn pages, a slow burn tickets,
and a healthy feed (or a burn that has stopped) fires nothing
(`observability/prometheus/rules_test.yml`).

**Low traffic.** A ratio over few events is jumpy: on a feed with one file an hour, one slow
file is a 100% error ratio for that hour. The alerts have no minimum event count, so on the
demo feeds a single slow file can page. That is the honest reading of the SLO at that volume;
revisit with Stage 19's real volumes.

## Landing to gold

**Definition.** A file's landing-to-gold time is `gold_at - landed_at`: from its landing
object's `LastModified` (when it arrived in `landing/<feed>/`, by MinIO, SFTP sync or the
intake API) to the end of the first successful dbt build of its feed after it was recorded.
A file is **good** if it is in gold within **180 s**, **bad** if it is not. Its outcome is
decided when it reaches gold, or at `landed_at + 180 s` if it has not by then (bad, whether
or not it gets there later). **Valid events:** files decided in the window. Left out: files
quarantined whole (they never reach gold, and the quarantine SLO counts them), files
quarantined for their name or channel (never recorded), and files recorded before migration
0007 (no landing time). Duplicates and redeliveries add no row, so they do not count.

**Target (provisional, from the E2E on a GitHub runner):** 95% of files in gold within 180 s,
which is the same as p95 ≤ 180 s.

- Measured: the CI E2E on `main`, runs 47371692581, 47363077977 and 47275916652
  (2026-12-04, GitHub-hosted runner, kind). For each of the six file feeds, the time from the
  E2E's upload step to its intake DAG run's success, read from the job log (18 batches): 35.2,
  35.2, 40.2, 40.3, 40.3, 40.3, 40.3, 40.3, 45.3, 45.3, 45.4, 50.5, 70.4, 70.4, 75.4, 75.5,
  75.5 and 80.4 s. p95 (nearest rank, 18th of 18) = max = **80.4 s**. These are upper bounds
  for each file in a batch: the E2E polls the run every 5 s.
- Cross-check, the 19.3 scale job (PR #207's `docs/benchmarks.md`, same runner type): a whole
  DAG run, landing to gold, took 30.1 s (100k eligibility), 45.1 s (100k claims, 5 files),
  45.1 s (300k eligibility) and 75.2 s (300k claims, 13 files, 600,908 rows): under 80.4 s.
- Margin: 2x for a busier cluster (several feeds' builds queue in the `dip_dbt` pool, 16.1):
  80.4 x 2 = 160.8 s, rounded up to the next minute: **180 s**.
- From this PR on, the E2E prints each file's landing-to-gold seconds and the p95 (from
  `landed_at` and `gold_at` themselves), so the next runs replace the log arithmetic above.

**Not counted as landing:** a vendor's file waiting on the SFTP server before `sftp_sync`
(every 10 minutes) moves it to landing. A file put into MinIO or posted to the intake API
waits for its feed's DAG to be triggered (by `sftp_sync`, by hand, or the E2E): that wait
counts, so files nobody triggers burn the budget. That is the point of the SLO.

**When `LandingToGoldBudgetBurn` fires:**

1. Open the SLOs dashboard: which feed, and is the p95 high (slow) or are files missing gold
   altogether (`gold_at` empty)? In the warehouse:
   `select source_key, landed_at, received_at, gold_at from ops.intake_file where feed = '<feed>' order by landed_at desc limit 20;`
2. `received_at` empty or far after `landed_at`: the feed's DAG is not being triggered or
   waits. Check `sftp_sync` runs, the DAG is not paused, and `IntakeBacklogHigh`.
3. `received_at` set but `gold_at` empty: the transform failed or waits. Check the feed DAG's
   last runs in Airflow (`DagRunFailing`, `DataQualityError`: a dbt test error fails the build,
   so no file is marked), and the `dip_dbt` pool's queue.
4. `gold_at` set but late: the build is slow. Compare the DAG's task durations with the
   numbers above; the scale benchmarks (19.3) say where time goes.
5. The ticket (slow burn) is the same check, with no rush: write the cause in
   `docs/incidents.md` if it was a real break.

## Quarantine rate

**Definition.** Rows of the files received in the window (`ops.intake_file.received_at`).
**Valid events:** every row read (accepted + rejected). **Bad:** rejected rows, and every row
of a file quarantined whole, at least one per such file (a file whose rows could not be read
at all still counts). **Good:** the rest. Left out: files quarantined for their name or
channel before they were read (they show in `dip_quarantine_open` and `FILE.QUARANTINED`
incidents) and skipped rows. Per feed.

**Target (provisional, from the scale run on a GitHub runner):** 99% of rows not quarantined.

- Measured: the 19.3 scale job's synthetic vendor files (PR #207's `docs/benchmarks.md`, runs
  47271870172 and 47609815194): **0** rows quarantined of 300,403 (100k) and of 900,908 (300k).
- Margin: 0% measured + 1 percentage point = 1% budget. One point because the existing
  `RowRejectionRateHigh` warning fires at 10% of a day's rows: the SLO should speak well
  before that, and at 1% a feed of 100,000 rows a day may lose 1,000 a day before burning at 1x.
- The CI E2E's fixtures are deliberately broken files (8 of its 22 cases are quarantined
  whole), so its numbers are not a vendor's rate and set nothing. **The SLO burns on the E2E
  cluster** and its alerts may fire there: expected.

This SLO measures the vendors' data as much as the platform: a burn is usually a vendor or
contract problem, not an outage.

**When `QuarantineBudgetBurn` fires:**

1. Which reason codes? Feeds dashboard, "Open quarantine rows by reason", or
   `select reason_code, level, count(*) from ops.quarantine where feed = '<feed>' and status = 'open' group by 1, 2;`
2. One file quarantined whole (`level = 'file'`): a schema or format change at the vendor.
   The break-and-fix loop (the triage agent) proposes a contract change; a person approves it.
3. Many rejected rows across files: a value change at the vendor (a new code, a date format).
   Same loop; or ask the vendor for a resend (`request_resend`).
4. A contract change on our side just merged? Roll it back first, then look.

## Intake API availability

**Definition.** Requests to the intake API answered with any status, counted by the API's
outermost middleware (so it includes the `429`s `FailedAuthLimit` answers itself).
**Good:** not 5xx. **Bad:** 5xx, or a request that raised before it was answered. Refusals
(401, 403, 404, 409, 413, 422, 429) are answers, so they are good: the API worked.
`/healthz` and `/metrics` are not counted (the probes and the scrapes, thousands a day, would
drown the vendors' requests). A request that never reached the pod (the Service down, a
port-forward broken) is not seen at all: `TargetDown` covers the API being unreachable.

**Target (provisional, not measured):** 99.5% of requests not 5xx.

- Measured: the E2E sends 9 requests to the API per run (3 API cases, each 401, 403, then
  202), and fails on any other status: 0 of 27 were 5xx in the three runs above. Zero
  failures in 27 bounds nothing at this precision (the "rule of three" gives a 95% upper bound
  of 11%), so the number is a choice, said plainly:
- 99.5% (1 in 200) because the API runs as one pod by default (its HPA scales 1 to 3), on a
  single-node local cluster with one MinIO; a rollout keeps one pod available
  (`maxUnavailable: 0`, 13.2). A higher target would promise more than one pod and one MinIO
  can keep.

**Known limit.** Prometheus scrapes the API through its Service, so with two or three pods
each scrape reaches one of them: their counters interleave in one series and `rate()` reads
each switch as a reset. With one pod (the normal case) the numbers are exact; with more, read
the ratio as rough until the scrape targets the pods.

**When `IntakeApiBudgetBurn` fires:**

1. Is it reaching the pod? `kubectl -n dip-data get pods -l app=intake-api` and
   `kubectl -n dip-data logs deploy/intake-api --tail=100` for tracebacks.
2. 5xx with "MinIO" or connection errors: check MinIO (`kubectl -n dip-data get pods`), and
   the `dip_intake_backlog_files` gauge (the API lists landing on every upload).
3. Just after a release: roll it back (`dip rollback intake-api`, as in
   `docs/runbooks/13-bad-release.md`), then look.
4. Out of memory (OOMKilled pods): large uploads at once; `DIP_API_MAX_INFLIGHT` bounds them.

## Revisiting the targets

When Stage 19 measures at scale (19.3's later runs), replace each provisional number with the
measured p95 or rate plus a stated margin, drop the label, and add a line to PLAN.md's
decisions log. The E2E's printed landing-to-gold numbers (`tests/e2e/run.py`) are the first
place to look.
