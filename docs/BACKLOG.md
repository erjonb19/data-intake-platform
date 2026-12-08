# Backlog

The source of truth for what gets built next. Work the first unchecked item in the order
given under "Order of work" below, which is not the order of the stage numbers. One PR per
item. If an item is blocked, write the reason under it and stop.

Every new or changed file in `docs/runbooks/` (the drill runbooks of Stages 13, 14 and 16,
and anything else added there) changes what the incident agent's runbook search returns, so
it means re-recording the incident cases **(ask)**. Each stage's incident write-up goes in
`docs/incidents.md` instead, which the agents never read.

Every stage also carries the five things in CLAUDE.md ("Built into every stage"): tests and
DQ checks in CI, tracing, alerts, agent evals with thresholds, and one break-and-fix incident
written into `docs/incidents.md`. Each stage below names its incident.

Anything marked **(ask)** needs the user's OK first: a system install on the laptop, a live
model call or new recording (CLAUDE.md, cost rule), or a change to a decision in PLAN.md.
Approved 2026-11-05: Haiku on the paid key ($5/month cap, cumulative spend logged in
`docs/PROGRESS.md` after any run that spends), Jaeger, metrics-server and
Alertmanager (each with an on/off switch in the Helm values, memory measured on the laptop),
Apache-2.0.

## Order of work (set by the user on 2026-11-08)

**Owner's decisions, 2026-12-05:** next, in this order: 16.2 (#206), 22.1, 19.3 (the 1M run's
out-of-memory error fixed before #207 merges), 16.4, then 24.38's second part. Stage 20 and
19.4 are dropped; Stages 17 and 18 stay deferred; Stage 15 and 16.3 not now. 19.2, 21.1,
21.2, 22.2 (#204) and 23.2 stay the owner's. Dependabot #199: `deepdiff` and
`importlib-metadata` held below the versions that need a new package; #200 after it, with one
live check under the $5 cap.

**Owner's decisions, 2026-12-03 (the order of work stays as below):** Stage 19 runs 19.1 and
19.3 (19.2 held for the owner, 19.4 dropped); Stage 16 runs 16.2 and 16.4 (16.3 not now);
Stage 20 is not planned; Stage 21's two items are held for the owner, who writes their core
(Claude writes a one-page brief for each of 19.2, 21.1 and 21.2 and reviews the owner's code);
Stage 15 is not now; Stage 22 runs 22.1, and 22.2 after the owner has seen its decision record;
Stages 17 and 18 stay deferred. Claude takes #189 and #188 and
the rest of Stage 24 (24.41, 24.38's second part) first, as the list above already puts the
audit's Lows before the numbered stages.

Stage and item numbers never change, because the README checklist and its test look items up
by number. Work the stages in this order instead:

**First (owner, 2026-11-09): 24.1, the security audit** (plan only). Done 2026-11-10 (#126).

**Then (owner, 2026-11-11), before the numbered list below:**

1. **24.2, 24.3, 24.4**, the audit's three High findings, in that order. uv is approved for
   24.4.
2. **24.42**, the Claude Code project settings: open the PR and stop. A change to
   `.claude/settings.json` is the owner's to merge.
3. **The rest of Stage 14** (14.3).
4. **The audit's Mediums**, 24.5 to 24.18, in number order.
5. **The audit's Lows**, 24.19 to 24.41, then 24.43 (the open CodeQL alerts).

Items marked **(owner)** or **(ask)** among them are skipped with the reason written under
them. 12.10 stays open until the owner re-runs the release (see its note).

1. **Stage 12** to the end: 12.5 to 12.8, then 12.9 and 12.10. Tag `v0.12.0` when Stage 12
   is done.
2. **Stage 14**, backups, restore and versioned migrations. These come up more in data
   engineering interviews than autoscaling does, and 14.3's migrations should exist before
   Stages 19 to 22 change the warehouse schemas.
3. **Stage 13**, deployment hardening. Its rollback goes back to a tagged image from 12.10.
4. **Stage 19**, proof at scale.
5. **Stage 16**, backpressure, webhooks, alert delivery and SLOs. The SLO targets come from
   Stage 19's measured numbers.
6. **Stage 20**, users and tenants. Its per-tenant quotas build on 16.1's backpressure.
7. **Stage 21**, contracts as a product.
8. **Stage 15**, Jaeger.
9. **Stage 22**, the connected platform and the member data lifecycle. 22.1 waits until the
   governed clinical agent's open PRs (#50 and #40 in that repo) are merged.
10. **Stage 23**, the showcase: a one-page architecture and a recorded walkthrough.

**Later:** Stages 17 and 18 are deferred. Re-decide them after Stage 22 and pick what still
earns its place. If 19.2's idempotent reruns need 18.5's reprocessing (F4), pull that item
forward and say so in its PR.

Every new service in these stages (Keycloak, an Iceberg catalog) is **(ask)** and falls
under the 12 GB memory rule in CLAUDE.md. Claims stay honest: the README says what was
measured and where (for example "tested at 1M members on a GitHub runner"), never
"enterprise scale".

## Done: Stages 0 to 11 (2026-10-17 to 2026-11-03)

Built and merged, PRs #1 to #104. Details in PLAN.md §8, demos in `docs/demos/`, and the
S11.12 audit in `docs/reports/audit.md` (109 items: 81 built, 20 partial, 8 missing; the
gaps are issues #83 to #101 and #103, all scheduled below).

- [x] **0. Foundations.** kind cluster with Terraform, Airflow (official Helm chart,
  KubernetesExecutor), Postgres, MinIO, CI. Demo: `docs/demos/stage-0.md`
- [x] **1. Thin slice + E2E.** Eligibility CSV, MinIO → contract → bronze/silver/gold, bad
  file to quarantine, kind E2E on every push. Demo: `stage-1.md`
- [x] **2. All channels and formats.** SFTP, intake API, Excel, Synthea claims, finance
  invoices, row-level quarantine, `FEED.LATE`, research track R1–R6, MIMIC-IV demos.
  Demo: `stage-2.md`
- [x] **3. OCR, monitoring, read-only MCP.** Scanned PDF invoices, Marquez lineage, Grafana
  and Prometheus alert rules, MCP Read tier with audit log. Demo: `stage-3.md`
- [x] **4. Breakage generator, runbooks 01–08, Propose tier.** Demo: `stage-4.md`
- [x] **5. Contract-author agent + eval harness.** Demo: `stage-5.md`
- [x] **6. Act tier + triage agent.** Demo: `stage-6.md`
- [x] **7. Incident agent + LangGraph handoff.** Demo: `stage-7.md`
- [x] **8. Hardening and write-up.** Demo: `stage-8.md`
- [x] **9. Agents as workloads + approvals page.** Demo: `stage-9.md`
- [x] **10. Multi-agent intake.** Demo: `stage-10.md`
- [x] **11. LLMOps and platform drills.** `ops.model_call`, traces, Agents dashboard,
  feedback loop, drills 09–12 (scheduler down, OOMKilled, bad secret, stuck queued),
  weekly live eval (schedule off). Demo: `stage-11.md`

Platform features already in place from those stages: Helm (Airflow, Prometheus, Grafana
charts) and Terraform for every service; readiness probes on most services; Prometheus and
Grafana with `promtool`-tested alert rules; Kubernetes Secrets (`airflow-connections`, the
`bad_secret` drill); Airflow's own migration Jobs and an upgrade CI job; platform drills
with runbooks 09–12; agent traces as rows (`ops.trace_span`) and lineage in Marquez.

## Stage 12: Green CI, honest README, small audit gaps

Delivers: everything red goes green, the README says what is true, and the cheap gaps from
the audit close. Demo on its own: the nightly evals run green in Actions, and the README has
a Production readiness checklist where every line links to its proof.
Incident: the nightly evals have been red since S11.5 (#83). Write-up in `docs/incidents.md`: what broke (a
hard-coded report count), how we knew (the nightly run failed), the fix.

- [x] **12.1 Nightly evals green** (#83): count the reports from the cases, not a constant
- [x] **12.2 The midnight-UTC E2E flake** (#101) and **the CronJob history limit** (#103).
  Green once the Airflow chart was committed (#108; the chart download had made every e2e
  run fail)
- [x] **12.3 README: "runs on Kubernetes locally" and the Production readiness checklist.**
  One line per feature with its file, CI job or demo; unbuilt ones listed as not yet built
- [x] **12.4 License file: Apache-2.0** (#84)
- [x] **12.5 `.wslconfig` guidance** (#85)
- [x] **12.6 Demos for Stages 4 and 5** (#86, #87)
- [x] **12.7 §8.9 status table refresh** (#100) and the README screenshot (#99)
- [x] **12.8 PDF decompression-bomb check before inflating** (#97; a security fix)
  Runbook 07 does not name `PDF.DECOMPRESSION_BOMB` yet: a runbook edit changes the incident
  recordings, so it waits for 18.1 and its re-recording **(ask)**.
  Follow-ups the security review found outside this item: pdfminer's own content-stream
  parsing is quadratic in CPU, so a text stream of a few MB can take minutes inside the
  budget (a wall-clock limit on the read is the fix); and pdfium decodes image XObjects at
  their own /Width and /Height when a scan is rendered, outside this budget.
- [x] **12.9 Merge rules and supply-chain checks** **(ask)** before building.
  - Branch protection on `main`, requiring the `lint`, `test` and `e2e` checks (not
    `upgrade`, which runs only when certain paths change). The user turns this on in
    GitHub's settings; write the steps in the PR and check afterwards with
    `gh api repos/erjonb19/data-intake-platform/branches/main --jq .protected`.
  - Dependabot for pip, Docker and GitHub Actions, grouped into one weekly PR per ecosystem
    so the e2e runs stay few.
  - A Trivy scan of the images the repo builds (`images/`), in CI, failing on critical
    findings that have a fix; any accepted finding goes in `.trivyignore` with its reason.
  - CodeQL for Python and for the workflows.
  - Demo: a PR with a deliberately vulnerable pin fails the scan; a PR with a red `test`
    cannot be merged.
  **Done (2026-11-10, #116).** The first scan (on Airflow 3.2.2) failed on about 20 fixable
  CRITICAL findings, nearly all in the upstream image. A newer image of the same major
  version fixed them: #121 moved to `apache/airflow:3.4.0-python3.12` (on Debian 13), and
  the OCR image's own Pillow pin went to 13.0.0. The scan then passed on all four images, so
  `.trivyignore` accepts nothing. Ticked for what the repo itself can do: branch protection
  on `main` is the user's step in GitHub's settings and was not on as of 2026-11-10 (#116 has
  the steps), so "a PR with a red `test` cannot be merged" waits on it. The scan's demo is a
  manual run on an old public image instead of a PR with a vulnerable pin (decisions log).
- [x] **12.10 Versioned releases** **(ask)** before building. A `release` workflow that runs
  on a `v*` tag: builds the repo's images, pushes them to GHCR
  (`ghcr.io/erjonb19/...`) tagged with the version and the commit, and creates a GitHub
  release whose notes come from the `docs/PROGRESS.md` lines since the last tag. The kind
  cluster keeps building images locally; 13.2's rollback can deploy a released tag. First
  tag: `v0.12.0`, once 12.5 to 12.9 are done. Demo: the release page, its notes, and
  `docker pull` of the tagged image.
  **Built (2026-11-09), not yet released.** `.github/workflows/release.yml` and
  `scripts/release_notes.py` (5 unit tests). A tag push builds the four images, pushes them
  to GHCR as `:<version>` and `:sha-<commit>`, and creates the release; a manual run is a
  dry run that builds and writes the notes and publishes nothing. Waiting on the user: the
  first tag, `v0.12.0` (no tag is pushed and nothing is published without the user's OK),
  and 12.9, which is blocked.
  **Not done (2026-11-11):** 12.9 is merged (#116), but the owner's `v0.12.0` release
  run failed on the GHCR push (`denied` on `dip-airflow`): the packages are not yet
  linked to the repo. The owner links them and re-runs the release; 12.10 stays open until
  that run passes.
  **Done 2026-11-13:** the owner linked `dip-airflow` to the repo and re-ran the release;
  `v0.12.0` is published (the GitHub release and the GHCR images). The re-run needed the
  SHA-pin rule off for a moment, since the `v0.12.0` workflow predates 24.5; it is back on.

## Stage 13: Deployment hardening

Delivers: every long-running service has liveness and readiness probes, two services
autoscale, deployments roll without downtime, and a bad release rolls back with one command.
Features: liveness/readiness probes, autoscaling, rolling deployments and rollbacks,
OpenTofu.
Demo on its own: `dip drill bad_release` ships an image that fails its readiness probe; the
rollout stalls with the old pods still serving; `dip rollback intake-api` restores it; a load
script makes the intake API's HPA scale from 1 to 3 pods and back.
Incident: the bad release (runbook `13-bad-release.md`).

- [x] **13.1 Liveness probes** on intake API, MCP, approvals, Marquez, Postgres, SFTP,
  Grafana (only MinIO has one today), with a test that every Deployment has both probes
  Done 2026-11-13: liveness probes on every Terraform-defined workload (the same endpoint as
  its readiness probe), and marquez-web, which had none, gets both; Marquez gets a startup probe
  so its slow first start is not killed, and Postgres two minutes of grace. Grafana and
  Prometheus come from their charts with both probes on by default (the repo's values leave
  them on). `tests/unit/test_probes.py` fails on any Deployment or StatefulSet container
  without both.
- [x] **13.2 Rolling update strategy** (`maxUnavailable: 0`) on every Deployment, and
  `dip rollback <service>` (`kubectl rollout undo` against `kind-dip` only)
  Done 2026-11-13: `RollingUpdate` with `maxUnavailable: 0`, `maxSurge: 1` on the six
  stateless Deployments; MinIO and SFTP keep `Recreate`, since their volumes are
  ReadWriteOnce and a second pod could not mount them (the test allows Recreate only with a
  volume). `dip rollback SERVICE` (`dip/rollback.py`), kind-dip only. The kind E2E restarts
  the intake API and rolls it back, never below one available pod.
- [x] **13.3 The `bad_release` drill**, its alert, runbook 13 and an incident eval case.
  Prerequisite: the proof workflow's `gemini-recordings`, `claude-recordings` and
  `commit-results` jobs accept only `s11-*` branches; widen that to later stages' branches
  first, in its own PR
  (its recording **(ask)**)
  Prerequisite done 2026-11-13: `commit-results` accepts stage branches `s11-*` to `s29-*`
  (`tests/unit/test_proof_branches.py`).
  2026-11-13, the drill and its alert (no recording): `dip drill bad_release` patches the
  intake API's command to an app that does not exist, so its new pod crashes and never gets
  Ready; a 3-minute progress deadline marks the rollout stalled; the platform check opens
  `PLATFORM.ROLLOUT_STALLED` (a read-only Role on deployments in dip-data) and
  `ReleaseStalled` fires; the undo is `dip rollback intake-api`. The kind E2E runs it last.
  Left for the recording (the owner's OK, `docs/OWNER_STEPS.md`): runbook 13, the incident
  agent's root cause and prompt line for the new kind, and its eval case.
  Done 2026-11-18 (part 2): runbooks `13-bad-release.md` and `14-restore.md`, the incident
  agent's `platform_release` cause (migration 0005 widens the diagnosis table's check) and
  the `platform_bad_release` eval case; the incident cases re-recorded once for both
  runbooks, Claude then Gemini (spend in `docs/PROGRESS.md`).
- [x] **13.4 Autoscaling:** metrics-server in kind, behind an on/off value in its Helm
  values, with its memory on the laptop measured and reported; HPAs for the intake API and
  MCP server; the scaling proof in the proof workflow
  Done 2026-11-13: metrics-server 0.9.0 (chart 3.14.0, digest-pinned, 20m/48Mi) and HPAs
  (1 to 3 pods at 70% of the CPU request) behind `metrics_server_enabled`; the MCP server
  runs stateless HTTP so a second pod can answer any request. The E2E's peak memory went from
  5.0 to 5.1 GiB of 15.6 (run 43478136516). The proof workflow's `scaling` job (run
  43478066459): 1 to 3 pods in 40 s under load, back to 1 in 171 s after it.
- [x] **13.5 OpenTofu:** a CI job that runs `tofu init` and `tofu validate` on
  `infra/terraform/` so the code works under the open-source fork; README names both.
  Done 2026-11-13: the `ci` lint job installs OpenTofu 1.13.9 with `opentofu/setup-opentofu`
  (SHA-pinned, the owner's choice) and runs `tofu init -backend=false` and `tofu validate` on
  `infra/terraform/`, in its own data directory (`.tofu`), after Terraform's check.

## Stage 14: Backups and database migrations

Delivers: nightly Postgres backups to MinIO, a restore drill that proves they work, and
versioned warehouse migrations instead of DDL at startup.
Features: backups to MinIO with a restore drill, database migrations.
Demo on its own: `dip backup now` writes a dump to `s3://backups/`; `dip drill drop_table`
drops `gold.member_eligibility`; `dip restore --latest --verify` brings it back and the row
counts and checksums match the pre-drop snapshot.
Incident: the dropped table (runbook `14-restore.md`).

- [x] **14.1 Backup CronJob:** `pg_dump` of the warehouse to a MinIO bucket, retention of
  7 dumps, an `ops.backup` row per run, alert `BackupMissing` (none in 26 h)
- [x] **14.2 Restore drill** in the proof workflow: drop, restore, verify counts and
  checksums, time-to-restore recorded
  - Built in the kind E2E (every push) instead of a proof-workflow job: see PLAN.md's
    decisions log, 2026-11-09.
  - Runbook `14-restore.md` is deferred: `docs/runbooks/` is the incident agent's search
    input, so a new runbook changes the incident recordings, and that re-recording needs
    the user's approval first. The drill's steps are in `docs/backups.md` until then.
    Added 2026-11-18 with 13.3's re-recording (`docs/runbooks/14-restore.md`).
- [x] **14.3 Versioned migrations** for the warehouse schemas (numbered SQL files with a
  `schema_version` table, or Alembic), run by a Job before the services start; the upgrade
  CI job applies them on a copy of the previous release's database
  Found 2026-11-09 (#115's e2e, run 42617255988): every intake task runs `Warehouse.init`,
  which re-applies all of `warehouse.sql`, `ALTER TABLE` included, and its exclusive locks
  deadlocked with the MCP server's `propose_operation` query (Postgres: `deadlock detected`,
  the init's `pg_advisory_xact_lock` transaction against a `select ... from ops.quarantine`).
  The break loop's proposal failed; the other e2e run on the same commit passed. Applying migrations once,
  before the services start, and not on every task removes it.
  Done 2026-11-11: numbered SQL files in `dip/sql/migrations/` (0001 is the old
  `warehouse.sql`, unchanged, so an earlier release's warehouse takes it as is; 0002 the
  `source_to_concept_map` table), applied once each under an advisory lock, all-or-nothing, and
  recorded with their SHA-256 in `ops.schema_migration` (`dip/migrations.py`). The
  `warehouse-init` Job runs `migrate` at deploy; `Warehouse.init` now reads the table and
  applies nothing when current, so tasks no longer take the DDL's locks. An edited migration is
  refused. The `upgrade` workflow applies them to the previous release's database.

## Stage 15: Tracing with Jaeger

**Not now (owner, 2026-12-03):** Jaeger is a new service, under the 12 GB
memory rule and the owner's OK. Until then the agents' steps stay in the database trace rows
(`ops.trace_span`, `ops.model_call`, `ops.audit_log`).

Delivers: every pipeline run and every agent step is a span in Jaeger, under one trace per
file or chain.
Features: Jaeger (with Prometheus and Grafana already in place).
Approved 2026-11-05, reversing PLAN §8.13 choice 4 ("rows, not an OpenTelemetry pipeline")
in part: the database trace rows (`ops.model_call`, `ops.audit_log`, `ops.trace_span`) stay
exactly as they are, and OTel is added as an export from them, so no recording fingerprint
changes. Jaeger all-in-one runs only in the observability profile.
Demo on its own: drop a file, open Jaeger, see intake → contract → dbt → (if quarantined)
incident → triage agent → model calls and tool calls as one trace.
Incident: a slow dbt model found from the trace (write-up in `docs/incidents.md`).

- [ ] **15.1 Jaeger all-in-one** in the observability profile, in-memory storage
- [ ] **15.2 Pipeline spans:** Airflow's OTel traces on, plus spans from intake and the
  contract check, keyed by file id
- [ ] **15.3 Agent spans:** an exporter that reads `ops.trace_span` and sends spans, so the
  agents and recordings stay unchanged
- [ ] **15.4 Grafana links** from a failed run or an incident to its trace

## Stage 16: Reliability: backpressure, webhooks, alert delivery

Delivers: a flood of files is throttled instead of piling up, vendors can notify us by
signed webhook, and alerts leave Prometheus and reach a receiver.
Features: backpressure, webhooks, Kubernetes Secrets (webhook signing keys), alerts.
Demo on its own: `dip drill flood` sends 500 files in a minute; the intake API returns 429
past its queue limit, Airflow pools cap concurrency, the backlog metric rises and drains,
nothing is lost. A signed webhook starts a feed's run; an unsigned one is rejected and
audited.
Incident: the flood (runbook `15-flood.md`).

- [x] **16.1 Backpressure:** a queue-depth limit on the intake API (429 with
  `Retry-After`), per-feed Airflow pools and `max_active_runs`, a `dip_intake_backlog`
  metric and alert
  Done 2026-11-24: the intake API refuses a feed with 50 files already waiting in landing
  (`DIP_API_MAX_BACKLOG`; 429, `Retry-After: 60`). `dip_intake_backlog_files` on its
  `/metrics` (all feeds together: that endpoint names no feeds) and the `IntakeBacklogHigh`
  alert (over 40 for 30 minutes, promtool-tested). Each feed DAG already runs one at a time
  (`max_active_runs=1`); rather than a pool per feed, every feed's dbt build shares one
  `dip_dbt` pool (2 slots, `dbt_pool_slots`), made by Terraform's `airflow_pools` Job, so a
  burst queues in Airflow instead of in Postgres.
- [x] **16.2 Inbound webhooks:** HMAC-signed "file ready" endpoint on the intake API, the
  key in a Kubernetes Secret, replay protection, every call audited
  Decided (owner, 2026-12-03): option b. Each call is written as a small JSON object in MinIO
  (`landing/_webhooks/`); the next `sftp_sync` run audits it into `ops.audit_log` and acts on
  it. No new network flow; 24.16's boundary stays.
  Done 2026-12-03 (`dip/webhooks.py`): `POST /v1/feeds/<feed>/ready` with the client's API key
  and an HMAC-SHA256 signature over the timestamp, the feed and the body, under a per-client
  webhook key (Terraform, in the intake API's Secret; output `intake_webhook_keys`). A timestamp
  more than 5 minutes off, or the same signed call twice (a guard that outlives the audit), is
  refused; the body is capped at 4096 bytes and calls count against the client's rate. Every
  call, accepted or refused, is written to `landing/_webhooks/`; `sftp_sync` audits each into
  `ops.audit_log` (`vendor:<client>`, `webhook.file_ready`) and triggers the feeds accepted
  calls named. The
  agents' refused-call alert leaves vendors out. `sftp_sync` is scheduled every 10 minutes but
  starts paused, like every DAG here, so a deployment must unpause it.
- [ ] **16.3 Alertmanager**, behind an on/off value in the Helm values, its memory on the
  laptop measured and reported, with a webhook receiver (a small local sink
  that opens or annotates an `ops.incident`), so "a run fails, a contract breaks, an eval
  drops" each reaches a receiver; an alert on the nightly eval result
  Not now (owner, 2026-12-03): Alertmanager is a new service, under the 12 GB
  memory rule and the owner's OK. The alerts fire today and show on Prometheus's `/alerts`
  page; only their delivery waits.
- [x] **16.4 SLOs and error budgets.** Two or three service level objectives in
  `docs/slos.md`, with targets set from Stage 19's measured numbers, not guessed: the time
  from a file landing to its rows in gold (95th percentile), the intake API's availability,
  and each feed's quarantine rate. Prometheus recording rules, burn-rate alerts (fast and
  slow windows) tested with `promtool`, and an error-budget panel in Grafana.
  Decided (owner, 2026-12-03): provisional targets from the E2E on a GitHub runner, each
  labeled so in `docs/slos.md`, until Stage 19 measures at scale.
  Done 2026-12-06: three SLOs in `docs/slos.md`, each labeled provisional with its source and
  arithmetic: landing to gold, 95% of files in gold within 180 s (E2E p95 80.4 s x 2, rounded
  up); quarantine, 99% of rows not quarantined (scale run: 0%, plus 1 point); intake API, 99.5%
  not 5xx (a stated choice: too few requests to measure). Each file's landing time (the landing
  object's `LastModified`) and gold time (after its feed's dbt build) are new columns on
  `ops.intake_file` (migration 0007); `dip-metrics` counts each window in SQL; the API counts
  requests by status class. Multiwindow burn-rate alerts (page 14.4x 1h/5m and 6x 6h/30m,
  ticket 1x 3d/6h) with promtool tests, and an "SLOs and error budgets" Grafana dashboard.

## Stage 17: Chaos and on-call simulation

**Deferred on 2026-11-08** (see "Order of work"): re-decide after Stage 22.


Delivers: pods are killed on purpose and the platform recovers; an on-call drill runs from
alert to postmortem.
Features: chaos engineering, on-call simulation.
Demo on its own: `dip chaos kill --target postgres|mcp|intake-api|scheduler` deletes a pod;
the alert fires; the runbook is followed; recovery is checked; `docs/postmortems/` gets a
postmortem from a template (timeline from the audit log and trace, impact, root cause, fix,
follow-ups).
Incident: the on-call drill itself, with its postmortem.

- [ ] **17.1 `dip chaos kill`** (plain `kubectl delete pod`, `kind-dip` only; no Chaos
  Mesh unless asked), with recovery checks in the proof workflow
- [ ] **17.2 On-call drill:** an alert (Stage 16's receiver) opens an incident, the incident
  agent links the runbook, a person follows it, `dip postmortem <incident_id>` drafts the
  postmortem for a person to finish
- [ ] **17.3 Postmortem template** and the first two postmortems

## Stage 18: Open follow-ups from the audit

**Deferred on 2026-11-08** (see "Order of work"): re-decide after Stage 22.


Delivers: the remaining partial items from the S11.12 audit. Demo per item in its PR.

- [ ] **18.1 Runbooks 01–08 get Grafana and Marquez evidence** (#88)
- [ ] **18.2 S5.3: the missing contract-author drift cases** (#90)
- [ ] **18.3 Stage 6: a `release` action, and Act in the cluster beyond `request_resend`** (#89)
- [ ] **18.4 Lineage: per-feed bronze datasets** (#98) **and the shareable-extract leg** (#91)
- [ ] **18.5 OMOP mapping follow-ups F1–F3** (#93, #94, #95) **and F4 reprocess** (#96)
- [ ] **18.6 R7b: confirm the drift-monitor side** (#92; depends on the other repo)

## Stage 19: Proof at scale

Delivers: measured numbers for how much data the platform handles and how fast, and the first
bottleneck found and fixed. Today there is no load test, no benchmark, and no incremental dbt
model.
Features: volume generation, incremental models, partitioned tables, load testing, a
benchmark report.
Demo on its own: `dip generate --members 100000` writes vendor-sized eligibility and claims
drops; the `scale` job runs them through the platform; `docs/benchmarks.md` shows files per
hour, rows per second, the 95th-percentile time from landing to gold, and peak memory,
before and after the bottleneck fix.
Incident: the first bottleneck the load test finds (write-up in `docs/incidents.md`).

- [x] **19.1 Volume generator:** synthetic eligibility and claims at 100k and 1M members,
  split into files the size real vendors send, built on the existing Synthea packs; a
  flood mode (many small files in a short time) that 16.1's `dip drill flood` reuses.
  Synthetic data only
  Done 2026-12-03: `python -m dip generate --members N --out DIR` (`dip/volume.py`). One full
  eligibility file and claims in files of 50,000 lines, in the healthcare contracts' exact
  layouts and the packs' member id shape; every row passes its contract and the claims pass the
  pack's DQ rules (`tests/unit/test_volume.py`). Not Synthea itself: it cannot make a million
  patients on a runner, so the rows are drawn from a seeded generator (same arguments, same
  bytes). `--flood N` writes N small claims files; there is no `dip drill flood` command, so
  the flood lives here. 100k members: 2.5 s, 41 MB of files in all, on the laptop.
- [ ] **19.2 Incremental dbt models and partitioned gold tables:** the large models
  (claims, eligibility) become incremental with unique keys; gold claims are partitioned
  by service month (Postgres declarative partitioning); a test that rerunning one day's
  files changes nothing (idempotent)
  Held (owner, 2026-12-03): the owner writes its core. Claude writes a one-page brief
  (`docs/briefs/19.2.md`) and reviews the owner's code.
- [ ] **19.3 Load test and benchmark report:** a `scale` job in the proof workflow
  (`workflow_dispatch`, no model calls, $0) that runs 100k and then 1M members on a fresh
  kind cluster and records throughput, latency and peak memory; `docs/benchmarks.md` with
  the numbers, the machine they ran on, and the bottleneck found and fixed. 1M members runs
  on a GitHub runner only, never the laptop
- [ ] **19.4 Bronze as Iceberg tables on MinIO (optional)** **(ask)**: an Iceberg REST
  catalog, bronze written as Iceberg, read by dbt through DuckDB or Trino. Only if the
  memory rule allows, measured in the PR
  Dropped (owner, 2026-12-03). 19.1 to 19.3 go ahead on GitHub runners at $0.
  Dropped (owner, 2026-12-05).

## Stage 20: Users and tenants

**Dropped (owner, 2026-12-05):** none of 20.1 to 20.5 will be built.

**Not planned (owner, 2026-12-03):** no Keycloak (20.1), so 20.1 to 20.5 are not planned. Access
stays per-agent API keys and per-person approval tokens (24.11).

Delivers: people log in with roles, healthcare and finance are separate tenants that cannot
see each other's data, and vendors have their own page. Today access is per-agent API keys
and one shared approvals login.
Features: login (OIDC), role-based access, tenant isolation, per-tenant quotas, a vendor
portal, human identity in the audit log.
Demo on its own: two vendor logins, one per tenant. One uploads a bad file, sees in plain
words why it was quarantined, and resends; the other vendor cannot see that file by any
path; a data steward approves the resend; `ops.audit_log` shows which person did each step.
Incident: the first cross-tenant read the isolation tests catch (write-up in
`docs/incidents.md`).

- [ ] **20.1 Login with Keycloak** **(ask: a new service)**: Keycloak in the cluster behind an
  on/off value, its memory measured and reported; an OIDC implementation of the
  `Authenticator` interface PLAN.md already describes, so the tools and the policy engine do
  not change. Agents keep their per-agent keys
- [ ] **20.2 Roles:** vendor uploader (own tenant's feeds only), data steward (approves),
  viewer, admin; enforced at the intake API, the approvals page and the MCP server, with a
  test that each role is refused outside its rights
- [ ] **20.3 Tenants:** the healthcare and finance packs become tenants, each with its own
  MinIO buckets, Postgres row-level security on every tenant-scoped table, and per-tenant
  quotas on the intake API (building on 16.1). A test tries to read tenant B as tenant A
  through every path: the API, the MCP tools and each SQL login
- [ ] **20.4 Vendor portal:** a page where a vendor logs in, uploads a file, sees its status
  and quarantine reasons in plain words, and resends
- [ ] **20.5 Human identity in the audit log:** every human action (upload, approve, reject,
  resend) records the person's identity beside the agent's

## Stage 21: Contracts as a product

Delivers: contracts carry versions, and a change that would break the dbt models built on a
contract fails in CI before it merges, including a change the contract-author agent
proposes.
Features: contract versioning, breaking-change detection.
Demo on its own: a PR that drops a column from the eligibility contract fails the check, which
names the dbt models it would break; bumping the major version and updating those models in
the same PR passes.
Incident: a breaking change the check catches (write-up in `docs/incidents.md`).

- [ ] **21.1 Versioned contracts:** a semantic `version` in every contract and a changelog per
  contract; a test that any change to a contract file changes its version; the version a file
  was checked against is recorded with the file
  Held (owner, 2026-12-03): the owner writes its core. Claude writes a one-page brief
  (`docs/briefs/21.1.md`) and reviews the owner's code.
- [ ] **21.2 Breaking-change check in CI:** compare a PR's contracts with `main`'s and classify
  each change (a removed or renamed column, a narrowed type or a tightened rule is breaking;
  a new optional column is not); for a breaking change, use the dbt manifest to list the
  dependent models, and fail unless the major version is bumped and those models change in
  the same PR
  Held (owner, 2026-12-03): the owner writes its core. Claude writes a one-page brief
  (`docs/briefs/21.2.md`) and reviews the owner's code.

## Stage 22: The connected platform and the member data lifecycle

Delivers: one story across two projects (a vendor file arrives, is checked and cleaned, and a
clinician asks a plain-English question about it through the governed clinical agent's PHI
guard), and a member's data can be deleted from every layer with an audit trail.
Features: a cross-project data product, retention and deletion.
Demo on its own: drop a healthcare file here, see its rows reach the governed agent's data
source, ask a question in the agent; then `dip forget --member <id>` and show the member is
gone from every layer, with the audit rows.
Incident: a copy of a member's data the first deletion run missed, found by its check
(write-up in `docs/incidents.md`).

- [ ] **22.1 Gold layer as the governed clinical agent's data source** (approved by the owner,
  2026-12-03; it touches the other repo). Only after that repo's #50 and #40 are merged. A versioned, de-identified
  export of the healthcare gold layer (the shareable tier, under its PHI rules), a contract
  between the two repos, and an end-to-end check in one of them
- [ ] **22.2 Member data retention and deletion:** `dip forget --member <id>` removes a member
  from landing, bronze, silver, gold and quarantine (and any copy the export holds), with an
  `ops.audit_log` row; a retention period per layer with a scheduled purge; a test that no
  trace of the member remains
  Decided (owner, 2026-12-03): as recommended. `forget` deletes the member's rows from bronze,
  quarantine and every gold, OMOP and shareable table; rewrites each raw file that holds the
  member under a new hash, recorded in a new `ops.forget_request`; deletes any extract version
  with the member's pseudonym; one audit row with the member id hashed. Backups are not edited:
  the request is done once the last older dump is pruned. Retention: none for now, so no
  scheduled purge.
  Changed the same day (owner): before any code, a short decision record (`docs/decisions/22.2-forget.md`):
  forget requests are the one exception to "raw is immutable", why, and how the old and new
  file hashes are tracked. The owner sees it first.

## Stage 23: Showcase

Delivers: what a hiring manager reads and watches in five minutes. PLAN.md is the design
record, but it is long.
Demo on its own: the page and the video.
No incident: this stage changes documentation only.

- [x] **23.1 One-page architecture:** `docs/ARCHITECTURE.md` with one diagram, "how it scales
  and where it breaks" using Stage 19's numbers, and the main trade-offs, each linked to its
  PLAN.md decision
  Done 2026-11-12: `docs/ARCHITECTURE.md` (one Mermaid diagram, how a file moves, the agents'
  guardrails, what is measured, where it breaks, the trade-offs linked to PLAN.md). Stage 19 is not
  built, so its scale table holds the numbers measured so far and says so; it takes Stage 19's
  numbers when that stage lands.
- [ ] **23.2 A three-minute walkthrough:** a script in `docs/demos/` for the user to record
  (file drop, quarantine, agent proposal, approval, gold, Grafana and the trace), linked from
  the README with a screenshot (overlaps #99 in 12.7; reuse it)
  2026-11-12: the script is `docs/demos/walkthrough.md` (five scenes, commands checked, the
  recorded agent path by default at $0). Left open: the owner records the video and its link goes
  into the README.
  2026-11-13: the recording is the owner's last step in `docs/OWNER_STEPS.md`, with the
  setup in PowerShell; the owner records it when everything else is finished.

## Stage 24: Security hardening (owner, 2026-11-09)

Delivers: the repo measured against `docs/SECURITY_STANDARDS.md`, the owner's standard for every repo, and a plan to close each gap. The items after 24.1 come from the audit.

- [x] **24.1 Security audit (plan only).** Plan only, change no code. Audit the repo against Section 19.3 of `docs/SECURITY_STANDARDS.md` and every section that applies to this stack, and report each gap in the file's SEVERITY format. Add one backlog item per gap, numbered after this one, with anything Critical (CVSS 9+) first in the Order of work. Propose a `.claude/settings.json` from Section 17.2, tailored so unattended runs don't stall: keep the deny list, and explain each change to the ask list. Check every vendor-specific setting (npm, uv, GitHub, Claude Code permission syntax) against the vendor's current docs before proposing it. One docs-only PR, which the owner reviews and merges himself (security decisions are his).

  Done 2026-11-10: `docs/reports/security-audit-2026-11-10.md`. No Critical finding, so
  the Order of work is unchanged; 3 High, 14 Medium, 24 Low, one item each below. Where
  they go in the Order of work is the owner's call.

- [x] **24.2 Airflow pods stop holding the master secrets** (High): Airflow's own bucket-scoped MinIO user instead of root (`airflow.tf:247`); `DIP_DEID_KEY` and the SFTP key only in the pod_override of the DAGs that need them, not the chart's global `secret:` list.
  Done 2026-11-11: Airflow's own MinIO user (`airflow-<hash>`: landing, raw, quarantine and
  airflow-logs, not backups) in the `minio` connection; `DIP_DEID_KEY` only in `fhir_intake`'s
  `transform` pod and the four `DIP_SFTP_*` only in `sftp_sync`'s `sync` pod. The
  warehouse owner login is still in every pod: that is 24.9 and 24.14.
- [x] **24.3 A hard spend cap on the scheduled agent chain** (High): `DIP_SPEND_CAP_USD` in the `dip-agent-chain` Secret; a pre-call check against the month's `ops.model_call` total that refuses at $5; refuse an unknown `DIP_LLM_MODEL`; **(owner)** a provider-side limit in the Anthropic Console.
  Done 2026-11-11 for what the repo can do: `DIP_SPEND_CAP_USD` (0.25 a run) and `DIP_MONTHLY_CAP_USD` (5)
  in the `dip-agent-chain` Secret; before each live Anthropic call the request's worst case
  is added to this month's live total in `ops.model_call` and refused past the cap, failing
  closed when that total cannot be read; `chain_job` and `intake_runner` claim nothing with a
  paid key and either cap unset; an unpriced model is refused. Left for the owner: the
  provider-side limit in the Anthropic Console.
  Owner's step done 2026-11-13: the key was rotated into its own `data-intake-platform`
  workspace with a $5/month Console spend limit, the old key deleted, and the
  `ANTHROPIC_API_KEY` GitHub secret updated.
- [x] **24.4 Locked, hashed Python installs with a release-age cooldown** (High): a committed lock (uv, or `--generate-hashes` requirements with `pip install --require-hashes`) for CI, the proof jobs and every image, including the agent venv, and a 7-day cooldown (`exclude-newer`, or pip `--uploaded-prior-to P7D`). Moving to uv is a new tool: approved by the owner 2026-11-11.
  Done 2026-11-11 (uv approved by the owner): ten hashed universal locks in `requirements/`,
  compiled by `scripts/lock.py` with uv 0.13.5 at a cutoff 7 days back (`requirements/cutoff.timestamp`);
  every `pip install` in the workflows and images reads one with `--require-hashes --no-deps`,
  and dip is built with the locked setuptools (`--no-build-isolation`). CI's lint job fails on a
  stale lock; `tests/unit/test_locks.py` fails on an unlocked install.
- [x] **24.5 GitHub Actions pinned by commit SHA** (Medium): every `uses:` in the 8 workflows, with a `# vN.M` comment; Dependabot keeps them current.
  Done 2026-11-11: all 46 `uses:` in the workflows pinned to the commit their major tag pointed at,
  with the exact version in a comment (checkout v7.0.1, setup-python v7.1.0, cache v6.1.0,
  upload-artifact v7.0.2, download-artifact v8.0.2, codeql-action v4.39.3, setup-terraform v4.0.1);
  `tests/unit/test_actions_pinned.py` fails on a tag pin.
- [x] **24.6 Branch protection on `main`** **(owner)** (Medium): a ruleset: PRs required; `lint`, `test` and `e2e` required; force push and deletion blocked (steps in #116).
  2026-11-11: classic branch protection is on for `main`: required checks `lint`, `test`,
  `e2e`, `trivy` and both CodeQL `analyze` jobs; force push and deletion blocked. Not set:
  required reviews, and the rules are not enforced for admins. Left open for the owner to say
  whether that is all 24.6 asks.
  2026-11-13: the rules now apply to admins too (`enforce_admins` on). Still not set: a
  required pull request, the owner's open step in `docs/OWNER_STEPS.md`.
  Done by the owner 2026-11-19: a pull request is required on `main`, with 0 approving
  reviews (Claude merges after its separate-agent review). Checked with
  `gh api repos/erjonb19/data-intake-platform/branches/main/protection`.
- [x] **24.7 Dependabot alerts and security updates on** **(owner)** (Medium): repo Settings, Advanced Security.
  Done by the owner 2026-11-11: alerts, grouped security updates and malware alerts on (checked
  through the API: `vulnerability-alerts` 204, `automated-security-fixes` enabled).
- [x] **24.8 A kill switch for the agents' write tools** (Medium): `DIP_AGENTS_WRITE_DISABLED` checked in `Registry.check`: every propose and act call by an agent refused and audited as denied; the chain DAG skips while it is set.
  Done 2026-11-11: `DIP_AGENTS_WRITE_DISABLED` (Terraform `agents_write_disabled`, in the MCP and `dip-agent-chain` Secrets); `docs/agents/kill-switch.md`.
- [x] **24.9 Least privilege for the agent-chain pod** (Medium): a dedicated warehouse login instead of the owner DSN; each step's agent key in its own pod, or at least incident/triage split from the intake team.
  Done 2026-11-11: the runners connect as `dip_agent_runner` (migration 0003's grants: read the
  incident side, write `ops.agent_run`, the run columns of `ops.intake_job`, and inserts into
  `ops.model_call` and `ops.audit_log`; nothing in bronze, silver, gold, research or
  `ops_secret`), never the owner; the DAG fails rather than fall back. The intake team's keys
  moved to their own Secret, `dip-intake-team`, so `run_chain` and `intake_jobs` each hold only
  their own agents' keys.
- [x] **24.10 The server, not the agent, issues run and chain ids** (Medium): an HMAC-signed run token minted when a job is claimed and checked in `on_call_tool`; a test that a key cannot read another chain's profile.
  Done 2026-11-11: chain run ids carry an HMAC token (`dip/agents/run_token.py`, key
  `DIP_RUN_TOKEN_KEY` from Terraform in the MCP server's and the runners' Secrets only); the
  MCP server refuses and audits a run id without its chain's valid, unexpired token (a bare
  run id is its own chain). The
  token is minted by the platform's runner code, not by the model, which never sees it.
- [x] **24.11 Approvals: one token per person** (Medium): hashed per-person tokens (like `DIP_AGENT_KEYS`); the reviewer name comes from the token, not the `X-Reviewer` header.
  Done 2026-11-11: Terraform's `approvers` (default `owner`), a token each, only their SHA-256 in
  `DIP_APPROVER_TOKENS`; a decision is recorded as the token's owner and refused (403) when
  `X-Reviewer` names someone else.
- [x] **24.12 Backups without the de-identification key in plaintext** (Medium): `--exclude-schema=ops_secret` with the key backed up separately, or client-side encryption of each dump; MinIO SSE on `backups`.
  Done 2026-11-11: `pg_dump --exclude-table-data='ops_secret.*'`: the key's table is dumped
  empty and the key stays in the `dip-deid` Secret (fhir_intake reinstalls it after a restore);
  the E2E checks the archive holds no `ops_secret` rows. MinIO SSE on `backups` needs a KMS key
  on MinIO and goes with encryption at rest in 24.38.
- [x] **24.13 MinIO root password out of Job specs** (Medium): the `MC_HOST_local` URI in a Secret, read with `secret_key_ref` (`minio.tf`, `intake_api.tf`, `mcp.tf`, `backups.tf`).
  Done 2026-11-11: `MC_HOST_local` from the `minio-admin` Secret and each new user's password
  from `minio-user-passwords` (`$(NEW_USER_PASSWORD)` in the args, expanded by the kubelet);
  `tests/unit/test_job_secrets.py` fails on any password in a Job's spec.
- [x] **24.14 An append-only audit log no app login can rewrite** (Medium): a separate owner role for the `ops` schema, writers with INSERT only, the app connecting as a non-owner (with 14.3's migrations).
  Done 2026-11-22: `infra/terraform/files/postgres-audit-owner.sql`, run as the superuser by
  the `postgres-audit-owner` Job after `warehouse-init` on every apply, gives `ops.audit_log`,
  `ops.model_call` (the spend meter, append-only for the same reason), their trigger functions
  and the `ops` schema to `dip_audit_owner` (NOLOGIN). `warehouse` keeps SELECT and INSERT
  on the logs with the grant option, so the migrations' `grant_*()` functions still work, and
  it can no longer update, delete, truncate, drop, alter or disarm them.
  `tests/integration/test_audit_owner.py` checks this as `warehouse`. The other logins
  (MCP, approvals, agent runners, metrics) already had their own, with no UPDATE or DELETE.
  Still open: `warehouse` owns the `warehouse` database, so it could drop the whole database
  (when nobody else is connected). The nightly backups (14.1) cover that, and a database owned by
  another role goes with moving the rest of the schema off `warehouse`.
- [x] **24.15 Pod security baseline** (Medium): `pod-security.kubernetes.io/enforce: restricted` per namespace (baseline for SFTP); runAsNonRoot, drop ALL, seccomp RuntimeDefault, read-only root filesystem for Postgres, MinIO and the setup Jobs.
  Part 1, 2026-11-23: every namespace enforces `baseline` and warns and audits at `restricted`
  (`cluster.tf`). Every pod this repo's Terraform defines, except SFTP and Marquez, runs at
  restricted: non-root by number, no capabilities, RuntimeDefault seccomp, no privilege
  escalation. Postgres (as uid 70), MinIO and the setup Jobs also have read-only root
  filesystems. The Airflow and OCR images end in `USER 50000`. `tests/e2e/pod_security.py`
  fails if one of those pods would fail restricted, and prints the ones that still would.
  Part 2, 2026-11-23: `dip-airflow` enforces `restricted`. The Airflow chart's global
  security contexts (and statsd's own) cover its components, Jobs and the KubernetesExecutor's
  task pods; the proof workflow's `kubectl run` pods set theirs. Prometheus's server and its
  reload sidecar are at restricted too, and Grafana already was. `dip-obs` stays at
  baseline because Marquez's two upstream images run as root, and `dip-data` stays at baseline
  for SFTP. The E2E fails if any other pod would fail restricted.
- [x] **24.16 NetworkPolicies** (Medium): default-deny ingress per namespace and the known flows allowed; check with a test pod that kind's CNI enforces them.
  Done 2026-11-23: `infra/terraform/network_policies.tf`. Each namespace denies ingress from
  other pods by default (probes and NodePorts, from outside the pod network or the node's
  gateway address, stay open). Then the mapped flows are allowed: Postgres from Airflow,
  Marquez and the dip-data pods that use it (not SFTP, MinIO or the intake API); MinIO's API
  from Airflow and its dip-data clients; SFTP and MCP only from Airflow's task pods
  (`component=worker`; MCP also the proof workflow's `run` pods); the scrape targets from
  dip-obs; the api-server from MCP; Marquez from Airflow; dip-obs from MCP; and same-namespace
  traffic in dip-airflow and dip-obs. Kind's kindnet enforces them, and
  `tests/e2e/network_policy.py` proves it: a pod in `default` is refused by Postgres and
  MinIO, and a task-labelled pod gets through.
- [x] **24.17 PHI masked for the triage agent** (Medium): `mask_phi: true` in `agents/policies/triage.yaml`, or no live call unless the warehouse is synthetic-only; no free-tier fallback for steps that see PHI. Changes what triage sees, so its recordings change **(ask)**.
  Decided by the owner (2026-11-24): option a, with one recording cap of $1.00 for 24.17, 24.29 and 24.35.
- [x] **24.18 Alerts on security events** (Medium): counters for denied agent calls and intake API auth failures, spike rules with promtool tests, routed through 16.3's receiver.
  Done 2026-11-11: `AgentCallsDenied` (`dip_agent_denied_calls_1h`, from the audit log;
  migration 0004 grants the exporter three of its columns) and `IntakeApiAuthFailures` (the
  API's own `/metrics`, a new scrape job), with promtool tests. Routing waits for 16.3's
  Alertmanager: today they show on Prometheus's `/alerts` page, like the others.
- [x] **24.19 pip-audit in CI; Pillow 13.0.0 in the dev extra** (Low): a failing pip-audit step; `pyproject.toml:36`.
  The Pillow half is already in place (`pyproject.toml` pins `pillow==13.0.0`, and the dev lock
  has it). pip-audit approved by the owner (2026-11-24), CI only.
- [x] **24.20 gitleaks in pre-commit and CI** (Low): pinned; `--redact`; one full-history scan.
  CI only (owner, 2026-11-24): no pre-commit hook. The CI job scans the full history on every run.
- [x] **24.21 zizmor on the workflows** (Low): in the `security` workflow.
- [x] **24.22 Digest pins for every image** (Low): `images/airflow/Dockerfile:3`; Postgres and Marquez in `infra/terraform/variables.tf`.
  Done 2026-11-11: the Airflow base, Postgres, Marquez and Marquez web pinned by digest (resolved
  from Docker Hub); `tests/unit/test_image_digests.py` fails on a tag-only image.
- [x] **24.23 Dependabot cooldown of 7 days** (Low): `cooldown: { default-days: 7 }` per ecosystem.
  Done 2026-11-12: `cooldown: default-days: 7` for pip, docker and actions, the same 7 days
  `scripts/lock.py` locks to; pip with `versioning-strategy: increase` (no more widened pins) and
  paramiko ignored by version (`>=3.6`). Found by #141 (closed): five of its bumps were inside
  the lock's cooldown, and paramiko was widened again.
- [x] **24.24 SECURITY.md and private vulnerability reporting** **(owner)** (Low): turn reporting on; a SECURITY.md pointing to it, with no personal email.
  Reporting turned on by the owner 2026-11-11 (the API says enabled). `SECURITY.md` (2026-11-11)
  points to it, with no email address.
- [x] **24.25 No expressions inlined into `run:` in `release.yml`** (Low): the token and actor through `env:` (`release.yml:94`).
  Done 2026-11-11: the GHCR login's token and actor through `env:`; `proof.yml`'s run ids, SHAs and
  artifact name too (`$GITHUB_RUN_ID`, `$GITHUB_SHA`, `env:`), and `tests/unit/test_workflow_expressions.py`
  fails on any `${{ }}` in a `run:` script.
- [x] **24.26 More `.gitignore` patterns** (Low): `*.p12`, `secrets/`, credential JSON, and `.claude/worktrees/`.
  Done 2026-11-11: `*.p12`, `*.pfx`, `*.jks`, `secrets/`, credential and service-account JSON,
  `.netrc`, `.pypirc`; `.claude/worktrees/` is in 24.42's PR with the settings it guards.
- [x] **24.27 Wider credential masking in task logs** (Low): tokens, API keys, Authorization headers and known key prefixes in `_CREDENTIAL`, with tests.
  Done 2026-11-24: `_CREDENTIAL` in `dip/agents/read_tools.py` also masks the values of
  secret-named keys (password anywhere; api, access, secret, private and Fernet keys; a token,
  secret or credentials with a name before it, as `access_token` or `clientSecret`; the platform's
  own `DIP_*_KEY(S)` and `DIP_*_TOKENS`), Authorization header values, and tokens known by
  their prefix (sk-, AIza, GitHub, AKIA, Slack, GitLab, JWTs). A bare `secret:` or `token:` is
  prose ("Mounting secret: dip-agent-chain") and stays. The URI scheme is bounded, so a long
  line no longer takes quadratic time. No line in any recording or eval fixture changes
  (checked against every string), so no re-recording.
- [x] **24.28 Sanitize model-written Markdown in contract PR bodies** (Low): strip images and links, escape HTML, or fence the text (`contract_pr.py`).
  Done 2026-11-24: `_pr_body` puts every model-written part (the rationale, the loosening
  rows, the reviewer's reasons, a dbt error) in a code fence longer than any backtick run in it,
  and the verdict heading takes only pass, revise or reject. `tests/unit/test_contract_pr_body.py`.
- [x] **24.29 Exfiltration and reviewer-injection evals** (Low): canary cases scored on the canary's absence from free text; a reviewer injection case. New recordings **(ask)**.
  Approved by the owner (2026-11-24), under the night's $1.00 recording cap.
- [x] **24.30 MCP key rotation** (Low): a rotation schedule; short-lived tokens with an audience before anything is hosted.
  Done 2026-11-24: `var.mcp_key_generation` is a `keepers` of the 8 MCP keys and the run token key,
  so one new value replaces them all in one apply; the MCP server rolls and the runners' Secrets
  update together. `docs/keys.md` has the schedule (monthly, at once on a leak, before sharing
  access), the steps, what it does not rotate, and the short-lived audience-bound tokens a
  hosted deployment needs instead (with 20.1).
- [x] **24.31 Per-agent hourly limits that survive a restart** (Low): counted from `ops.audit_log`.
  Done 2026-11-24: `Registry` starts each agent's hourly window (all tools, and per tool) from
  the audit log's allowed calls in the last hour, read once per process (`_seed`), so a restarted
  MCP server does not reset the counts. If they cannot be read, the call is refused (fail
  closed). Migration 0006 lets `dip_mcp` read four audit columns (at, principal, tool, decision),
  and nothing else of the log.
- [x] **24.32 Rate and concurrency limits on the HTTP services** (Low): per-key and per-IP limits, uvicorn `--limit-concurrency`, uploads streamed to MinIO (with 16.1).
  Done 2026-11-24 (`dip/ratelimit.py`): the intake API takes at most 60 uploads a minute per
  client and 4 at once (429 with `Retry-After`; the 4 bound the memory uploads take); every
  address with 20 refused keys (401) in a minute gets 429 on the intake API, the MCP server
  and the approvals page; uvicorn caps open connections on all three (503). Limits are per
  pod. Not done: streaming an upload to MinIO as it arrives (the conditional put needs the
  whole object); the in-flight cap bounds memory instead. 16.1's queue-depth limit is next.
- [x] **24.33 Security headers on the approvals page** (Low): CSP with `frame-ancestors 'none'`, nosniff, no-referrer, no-store on `/api`.
  Done 2026-11-23: every response from `dip/agents/gateway.py` carries a CSP (`default-src 'none'`,
  the page's one inline script and one inline style allowed by SHA-256, `connect-src 'self'`,
  `frame-ancestors 'none'`), nosniff, no-referrer and `X-Frame-Options: DENY`; `/api` answers
  are `no-store`. `tests/unit/test_approvals_headers.py`.
- [x] **24.34 No unauthenticated `/openapi.json` on the intake API** (Low): `openapi_url=None`.
  Done 2026-11-11: `openapi_url=None`; a test checks `/openapi.json`, `/docs` and `/redoc` are 404.
- [x] **24.35 Generic errors to callers and the model** (Low): a correlation id back, the full error logged on the server (`mcp_server.py:134`, `gateway.py`).
  The approvals gateway's half, 2026-11-23: an unexpected error answers `internal error (error
  <id>)` and "warehouse not ready" no longer echoes Postgres's message; the full error goes to
  the server's log under the same id (`tests/unit/test_approvals_errors.py`). The MCP half,
  2026-11-24: a tool's unexpected error reaches the model as `internal error (error <id>)` and
  is logged in full under that id; the errors a tool raises for the model (ValueError,
  LookupError but not KeyError or IndexError, ApprovalError, ContractError) keep their text
  (`tests/unit/test_mcp_errors.py`). An approval that fails unexpectedly stores and raises only
  the id too (`dip/agents/errors.py`, used by both). The id is a hash of the failure, so the same
  failure gets the same id and a recorded run replays. One incident case met a hidden error (a
  missing table in the eval database) and was recorded again.
- [x] **24.36 SFTP sync: size cap and name check** (Low): `st_size` checked before reading; `SAFE_NAME` applied (`sftp_sync.py:101`).
  Done 2026-11-11: the intake API's name rule and a 50 MiB limit (the largest feed's), checked from the listing before
  reading (and the read stops one byte past it); a refused file stays on the server, reported.
- [x] **24.37 The approvals negative test covers every route** (Low): loop over `app.routes`, 401 for every `/api` path without the token.
  Done 2026-11-24: `tests/unit/test_approvals_routes.py` walks `app.routes`. Every route is
  `/` or `/healthz` or under `/api/`, and every `/api` route and method answers 401 to five kinds
  of bad token, before it opens a database connection.
- [ ] **24.38 TLS and encryption at rest in the cluster** (Low): a self-signed CA, Postgres `sslmode=verify-full`, MinIO TLS and SSE; needed before anything is hosted.
  Part 1, 2026-11-25: one self-signed CA (`infra/terraform/tls.tf`) signs Postgres's
  certificate; Postgres turns TLS on (1.2 or newer) and its `pg_hba.conf` takes TCP logins only
  over TLS. libpq's default (`prefer`) takes it, so the Python clients, psql, Airflow and dbt
  need no change; Marquez's JDBC URL asks for it. `tests/e2e/postgres_tls.py` checks it. Still
  open: clients checking the certificate (`verify-full`, the CA mounted in every pod), MinIO
  over HTTPS, and SSE.
  Part 2, 2026-12-06: every Postgres client checks the certificate. The CA's certificate is
  in a `dip-ca` ConfigMap (dip-data, dip-airflow, dip-obs), mounted at `/etc/dip-ca` in every
  pod that connects, which runs with `PGSSLMODE=verify-full` and `PGSSLROOTCERT` (libpq,
  psycopg, SQLAlchemy, dbt, psql, pg_dump and asyncpg read them; no DSN changed): every
  Airflow pod, task pods and the chart's Jobs included (`infra/helm-values/airflow.yaml`), the
  MCP server, the approvals page, the metrics exporter, the platform check, the backup's two
  steps, the roles, audit-owner, warehouse-init, pools and MCP-viewer Jobs, the proof
  workflow's pods and runner steps, and the E2E driver. Marquez's JDBC URL says
  `sslmode=verify-full` with the CA. SSE: MinIO's KMS with a static key Terraform generates
  (`random_bytes`, like the Fernet key), and every bucket's default encryption SSE-S3 (the
  `minio-sse-*` Job), before any MinIO user is made; objects stored before stay unencrypted
  until rewritten. `tests/e2e/postgres_tls.py` (verify-full passes for localhost, fails for
  another name and another CA, and the in-cluster clients run with it) and
  `tests/e2e/minio_sse.py`. Still open: **MinIO over HTTPS.** Left for its own PR because,
  unlike verify-full, it cannot move one client at a time: once MinIO serves TLS every client
  must switch to `https://` with the CA in the same change, and they are many: the Airflow
  `minio` connection (remote task logs and every DAG's S3 calls), the intake API, the MCP
  server, the backup upload, `dip restore`'s presigned URL that the Postgres pod downloads,
  every `mc` Job (`MC_HOST_local`, with the CA in `$MC_CONFIG_DIR/certs/CAs/`), the probes
  (scheme HTTPS), the network-policy E2E's `wget`, the smoke DAG's check, and the
  E2E and smoke drivers through the NodePort (`minio_api_url` output, `AWS_CA_BUNDLE`), plus a
  MinIO certificate from the same CA naming the Service's names and localhost.
- [x] **24.39 Model API keys out of Terraform state** (Low): the model-key Secret created with kubectl from the environment, or OpenTofu state encryption (13.5).
- [x] **24.40 IaC scan in CI** (Low): `trivy config infra/` beside the image scan.
  2026-11-11: built in report mode (the `security` workflow's `iac` job, its findings in the job
  summary). Not ticked: it becomes a failing gate on CRITICAL once its first findings are fixed or
  accepted in `.trivyignore`, most of them expected under 24.15 and 24.16.
  2026-11-13: first run 18 HIGH, 0 CRITICAL, all in the vendored Airflow chart at its own
  defaults. Before the gate: scan the charts rendered with the repo's `infra/helm-values`
  (`helm template -f`, or Trivy's `--helm-values`) and mount `.trivyignore` (`--ignorefile`).
  Done 2026-11-25: the `iac` job renders the Airflow chart with `infra/helm-values/airflow.yaml`
  (`--helm-values`) and fails on HIGH or CRITICAL (`--exit-code 1`). Rendered so, 11 HIGH
  remained, all the chart's own: read-only root filesystems on Airflow's containers (KSV-0014)
  and its pod-launcher Role's `pods/exec` (KSV-0053), accepted by path with reasons in
  `.trivyignore.iac.yaml`. Any other finding, including KSV-0014 on our own containers, fails.
  Accepted by the owner (2026-12-03); both are revisited when the chart is upgraded.
- [x] **24.41 Retention and a second backup copy** (Low): MinIO lifecycle rules for `airflow-logs` (per-layer retention is 22.2); optionally a host copy of the newest dump.
  Decided (owner, 2026-12-03): yes, 30 days, `airflow-logs` only.
  Done 2026-12-03: a Terraform Job adds one MinIO lifecycle rule, objects in `airflow-logs`
  expire after 30 days (`var.airflow_log_retention_days`); no other bucket gets one.
  `tests/e2e/log_retention.py` checks both. The optional host copy of the newest dump is not
  built.
- [x] **24.42 Claude Code project settings** **(owner)** (Low): the reviewed `.claude/settings.json` proposed in the audit report, after `.claude/worktrees/` is gitignored (24.26).
  Done 2026-11-12: the audit's `.claude/settings.json`, plus denies the owner added on
  2026-11-11 (`git tag`, pushes to `main`, tag pushes, for Bash and PowerShell);
  `.claude/worktrees/` and `.claude/settings.local.json` gitignored. Merged on the owner's
  explicit OK in chat.
  2026-11-13, from #132's review notes (owner's choice): more denies for pushes to `main`
  (`x:main`, `refs/heads/main`, `main` before other arguments, `+main`, `--all`, `--mirror`,
  `--follow-tags`), for Bash and PowerShell, and the PowerShell forms of the Bash denies it
  lacked (`gh release`, `gh repo delete`, `git branch -D`, `git push --delete`,
  `gh pr merge --delete-branch`). The `WebFetch(domain:...)` allows stay as they are. The
  owner merges it.
- [x] **24.43 The three open CodeQL alerts** (Low; found 2026-11-11, not in the audit): #3
  `py/clear-text-logging-sensitive-data`, `scripts/check_model.py:38`, prints the key's variable
  name, not the key (false positive: dismiss with that reason); #1
  `py/clear-text-storage-sensitive-data`, `tests/fixtures/fhir/make_fixtures.py:221`, writes a
  synthetic fixture (false positive); #2 the same rule at `dip/storage.py:66`, the local object
  store writing object metadata to disk: trace what reaches `metadata` and fix it if a secret or
  PHI can, otherwise dismiss with the reason.
  Done 2026-11-12, all three dismissed on the owner's word: #3 false positive (it prints the
  variable's name); #1 used in tests (synthetic fixtures); #2 false positive: CodeQL's only path
  is the synthetic fixture `bad_missing_birthdate()` (`tests/integration/test_intake_postgres.py`),
  every `put` caller passes vendor file bytes, a quarantine reason or demo and eval fixtures, the
  de-identification key goes only to `ops_secret.deid_key` (`dip/deid.py`), extracts carry only
  its fingerprint, and `LocalStore` runs only in tests, evals, the demo and the CLI.

## Later (saved ideas, not started)

*From the "Portfolio project upgrade stages" chat (Oct 25 to Nov 3, 2026), saved by the owner on 2026-11-17 before that chat was deleted. Ideas, not commitments: none is in the Order of work, and each needs the owner's OK before it starts.*

- [ ] **SLA and cost dashboards in Grafana** (proposed Oct 14): each feed's freshness against its
  SLA, and model spend per stage beside the `cost_usd` meter.
- [ ] **Self-healing reruns, gated by approval** (proposed Oct 14): the triage agent proposes a
  rerun of a failed task, a person approves it, then it runs, with the chain in the audit log.
