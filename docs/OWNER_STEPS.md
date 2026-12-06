# Owner steps

Everything that needs the owner by hand: commands on the laptop, GitHub or Console settings,
and recordings. One section per step. Commands are for **Windows PowerShell**, run from the
repo folder (the clone of `data-intake-platform`). No secret is ever written here: a
command that needs one reads it from Terraform or prompts for it.

Claude adds a step here whenever one comes up and ticks it when the owner says it is done
(CLAUDE.md, "Owner steps"). Open steps come first; the walkthrough recording is last.

## Open

### [ ] Clear a model key out of old Terraform state (24.39)

**Why.** Before 24.39, a model key passed with `TF_VAR_anthropic_api_key` (or
`TF_VAR_gemini_api_key`) was kept in plain text in `infra/terraform/terraform.tfstate`. After
24.39 the next `up.sh` writes a state without it, but `terraform.tfstate.backup` (the state
before that run) still has it. Skip this step if you never passed a model key to `up.sh`.

**Do.** Run `up.sh` twice in a window with no model key set (no key, so nothing can spend;
the second run replaces the backup with a state that has no key), then check:

```powershell
Remove-Item Env:TF_VAR_anthropic_api_key, Env:TF_VAR_gemini_api_key -ErrorAction SilentlyContinue
Remove-Item Env:ANTHROPIC_API_KEY, Env:GEMINI_API_KEY -ErrorAction SilentlyContinue
& "$env:ProgramFiles\Git\bin\bash.exe" scripts/up.sh
& "$env:ProgramFiles\Git\bin\bash.exe" scripts/up.sh
Select-String -Path infra/terraform/terraform.tfstate* -Pattern "sk-ant-", "AIza" -List
```

**Check.** The last command prints nothing. Set the key again (`$env:ANTHROPIC_API_KEY`) only
when you next want the agents to run live.

### [ ] Decide: Dependabot #199 brings two packages the repo has never had

**Why.** #199 groups 52 Python updates. Two of them now require a package that no lock has,
so the install fails: `deepdiff` 9.2.1 needs `cachebox` (6.1.2 or newer, below 7) and
`importlib-metadata` 10.2.0 needs `lazy-importer` (on Python before 3.15). A new dependency
needs your OK (CLAUDE.md directive 11). A third, `python-dateutil` 4.0.0, now needs `tzdata` on
every platform; `tzdata` is already locked, for Windows only. Separately, the lock check fails
because some of the updates (fastapi 0.165.0, for one) are newer than the locks' cutoff
(`requirements/cutoff.timestamp`, 2026-11-04).

**Claude recommends:** do not OK `lazy-importer` as it stands: version 0.1.0 on PyPI names no
author and no project URL. Check `cachebox` on PyPI too. Then either OK both and take the group
in one PR that moves the cutoff (`python scripts/lock.py --refresh`) and re-checks every lock
with pip-audit, or keep `deepdiff` and `importlib-metadata` below those versions with
Dependabot ignore rules and take the other 50.

Reply in chat: "#199 OK both", "#199 pin deepdiff and importlib-metadata", or "#199 hold".

### [ ] Decide: the Anthropic SDK 1.x to 2.x (Dependabot #200)

**Why.** #200 moves `anthropic` from 1.12.0 to 2.12.0, a major version (released 2026-11-20).
The tests pass with it, but they replay recordings and never call the API, so only a live
call shows the client still works, and a live call spends. The lock check also fails: 2.12.0
is newer than the locks' cutoff (2026-11-04).

**Claude recommends:** take it after #199, in the same cutoff refresh. Then make one short live
Claude call (a few hundredths of a cent, under the $5 cap) to confirm the client still sends
and reads messages. Until then, #200 stays open.

Reply in chat: "#200 yes, one live check" or "#200 hold".

### [ ] Decide: how the intake stops running out of memory at 1M members (19.3)

**Why.** The scale run (`docs/benchmarks.md`) loads 100k members in 75 s, but at 1M the
eligibility file (93 MB) kills its intake task: the pod is limited to 768 MiB and the intake
holds the whole file in memory (about 1.6 GB of Python objects at that size).

**Options:**
- **a. A streaming intake:** read, check and load rows in batches in one transaction, keeping
  only the unique keys in memory; a rejected file is rolled back at the end. Memory stays flat
  with file size. A rewrite of the intake's core (`dip/csvfeed.py`, `dip/intake.py`,
  `dip/warehouse.py`), the kind of work you chose to write yourself for 19.2.
- **b. A larger limit for intake tasks** (3 GiB, one pod override): 1M members fit, the next
  size does not.

**Claude recommends a**, with b as a stopgap only if a 1M number is needed before a lands.
Reply in chat: "19.3 a, I write it", "19.3 a, Claude writes it", or "19.3 b".

### [ ] Last: record the three-minute walkthrough (23.2)

**Why.** A short video of one bad file going through the platform (detected, quarantined,
diagnosed by an agent, approved by a person, fixed and reaching gold) is the quickest way for
a hiring manager to see the project. The script, scene by scene, is
`docs/demos/walkthrough.md`; below are the same commands for PowerShell. Record it after
Thanksgiving (owner, 2026-11-23), when everything else is finished.

**Before you start.**
- Docker Desktop running, and `kind`, `terraform`, `kubectl` and `helm` on the PATH. Check:
  `& "$env:ProgramFiles\Git\bin\bash.exe" scripts/prereqs.sh`.
- Memory: the whole platform peaked at 5.0 GiB in CI, but a kind node next to a full desktop
  has run this 16 GB laptop out of memory before. Close other apps first; if it still runs
  out, tell Claude.
- The repo's scripts are bash. Windows has no bash by default, but Git for Windows ships
  one, and the commands below call it directly.
- Record on a **fresh cluster**: a second take on the same one lands the corrected file as a
  duplicate, and it does not reach gold again.

**1. Bring the stack up (not on camera, about 15 minutes).**

```powershell
$bash = "$env:ProgramFiles\Git\bin\bash.exe"
function tf { terraform -chdir=infra/terraform @args }
$env:TF_VAR_profiles = '["core", "observability"]'
& $bash scripts/up.sh
$env:KUBECONFIG = tf output -raw kubeconfig_path
& $bash scripts/smoke.sh      # everything answers
& $bash scripts/creds.sh      # the Airflow login
tf output -raw airflow_url    # Airflow, already on a host port
```

**2. Open the other pages (port-forwards in the background).**

```powershell
$kc = $env:KUBECONFIG
Start-Job -ArgumentList $kc { param($kc) kubectl --kubeconfig $kc -n dip-data port-forward svc/approvals 8081 }
Start-Job -ArgumentList $kc { param($kc) kubectl --kubeconfig $kc -n dip-obs port-forward svc/grafana 3000:80 }
Start-Job -ArgumentList $kc { param($kc) kubectl --kubeconfig $kc -n dip-obs port-forward svc/marquez-web 3001:3000 }
tf output -raw grafana_admin_password    # Grafana, user admin
tf output -raw approvals_token           # paste into the approvals page once; Reviewer: owner
```

Browser tabs: Airflow (the `airflow_url` above), the approvals page `http://127.0.0.1:8081`,
Grafana's Feeds dashboard `http://127.0.0.1:3000`, Marquez `http://127.0.0.1:3001`. Print the
password and the token before you start recording, not on camera.

**3. Set up `dip land` (MinIO on its host port; a laptop-only demo cluster).**

```powershell
$env:DIP_S3_ENDPOINT = tf output -raw minio_api_url
$env:DIP_S3_ACCESS_KEY = tf output -raw minio_root_user
$env:DIP_S3_SECRET_KEY = tf output -raw minio_root_password
# today's date in the name: the eligibility contract refuses a file more than 7 days old
$F = Join-Path $env:TEMP "elig_$(Get-Date -Format yyyyMMdd).csv"
```

**4. Record.** Follow `docs/demos/walkthrough.md` for what to show and say. The commands, in
PowerShell:

```powershell
# Scene 1: a vendor sends a broken file (then unpause and trigger
# intake__healthcare__eligibility in Airflow)
.venv\Scripts\python -m dip break rename_column tests/fixtures/eligibility/good/elig_good.csv $F --arg column=plan_code --arg to=plan
.venv\Scripts\python -m dip land healthcare.eligibility $F

# Scene 3 (the recorded agents, $0): let it scroll
& $bash scripts/demo.sh

# Scene 5: the corrected file, same name (then trigger the DAG again)
Copy-Item tests/fixtures/eligibility/good/elig_good.csv $F -Force
.venv\Scripts\python -m dip land healthcare.eligibility $F
```

The live-agent version of scenes 3 and 4 makes model calls (a few cents): ask Claude first.

**5. Afterwards.**

```powershell
Get-Job | Stop-Job; Get-Job | Remove-Job    # the port-forwards
& $bash scripts/down.sh                      # delete the kind cluster
```

Upload the video wherever you keep it and tell Claude the link; it goes into the README's
"What it looks like" section.

## Done

### [x] Decisions (owner, 2026-12-03)

- **24.41:** yes, a 30-day lifecycle rule on `airflow-logs` only.
- **16.2:** option b (webhook calls written to MinIO, audited by the next `sftp_sync` run).
- **16.4:** provisional targets, each labeled "provisional, from the E2E on a GitHub runner".
- **22.2:** as recommended; no retention periods for now, so no scheduled purge. Changed the
  same day: first a short decision record (forget requests are the one exception to "raw is
  immutable", why, and how the old and new file hashes are tracked), shown to the owner before
  any code.
- **#189 (24.40):** KSV-0014 and KSV-0053 accepted as written, scoped to the vendored Airflow
  chart; each entry says to revisit them when the chart is upgraded.
- **#188 (24.17, 24.29):** hold released; one $0 Gemini retry of `renamed_column`.
- **Stage 19:** 19.1 and 19.3 on GitHub runners at $0; 19.4 dropped. Changed the same day:
  19.2 is held, the owner writes its core.
- **21.1, 21.2:** first "build them, each with a short how it works section"; changed the same
  day: held, the owner writes the core of both. For 19.2, 21.1 and 21.2, Claude writes a
  one-page brief each (goal, files involved, "done when" as a test the owner can run), then
  stops, and reviews what the owner writes.
- **Reporting:** results as the command, its real output, the new tests, and what was not run
  and why; a short handoff note at the end of a session.
- **22.1:** approved.
- **Stage 20:** 20.1 (Keycloak) no; 20.1 to 20.5 not planned.
- **Stages 15, 16.3, 17, 18:** not now (17 and 18 stay deferred).
- **Dependabot #198:** merge if green, fix or write up #199 and #200. (#198 merged.)

### [x] pip-audit, gitleaks and zizmor are required checks on `main` (owner, 2026-11-29)

### [x] Branch `s24-15-part2` deleted from GitHub (owner, 2026-11-29)

The local copy is still on the laptop: Claude's permission settings refuse a branch delete.
Remove it with `git branch -D s24-15-part2`.

### [x] Decisions for tonight's work (owner, 2026-11-24)

- **24.17:** option a, `mask_phi: true` for triage.
- **24.19, 24.20, 24.21:** add pip-audit, gitleaks and zizmor, in CI only, pinned like the
  other actions (no pre-commit hook).
- **24.29 and the MCP half of 24.35:** yes.
- **Recordings:** one cap of $1.00 for the night across 24.17, 24.29 and 24.35. Claude first,
  then Gemini at $0, in one re-recording pass.
- **24.41:** no delete rule tonight; the proposal is above.

### [x] Settings PR #168 reviewed and merged by the owner (2026-11-23)

The revised allows: `gh pr merge` and pushes to non-main branches allowed, workflow runs on
ask, pushes to `main` denied.

### [x] 24.6 Require a pull request on `main` (2026-11-19)

**Why.** Every change reaches `main` through a pull request, so nobody (Claude included) can
push to it directly and skip the review. No approving review is required (zero approvals),
since Claude merges after its separate-agent review.

**Check.**

```powershell
gh api repos/erjonb19/data-intake-platform/branches/main/protection --jq '.required_pull_request_reviews.required_approving_review_count'
```

It prints `0`.

### [x] Settings PR #165 merged on the owner's word (2026-11-17)

**Why.** From #132's review notes: more denies for pushes to `main` (`x:main`,
`refs/heads/main`, `+main`, `--all`, `--mirror`, `--follow-tags`) and the PowerShell forms of
the Bash denies (`gh release`, `gh repo delete`, `git branch -D` and others). The owner
approved it in chat and asked Claude to merge it.

### [x] Re-recording for runbooks 13 and 14 approved (2026-11-13, confirmed 2026-11-17)

**Why.** Adding runbooks changes what the incident agent searches, so the incident cases are
recorded again (CLAUDE.md, "Model recordings"). Confirmed on 2026-11-17: `claude-recordings`
first under a **$0.10** cap (`spend_cap_usd=0.10`, `DIP_SPEND_CAP_USD`), then
`gemini-recordings` at $0. Claude runs both last on the `s13-3-runbooks` branch and adds the
spend to `docs/PROGRESS.md`.

### [x] 13.5: CI installs OpenTofu with the SHA-pinned action (2026-11-13)

**Why.** The owner chose `opentofu/setup-opentofu`, pinned by commit SHA like every other
action, over the image.

**Check.** `.github/workflows/ci.yml`, the lint job's `OpenTofu init and validate` step.

### [x] Paramiko alert #43 dismissed as inaccurate (2026-11-13)

**Why.** `requirements/e2e.in` pins `paramiko==5.1.*` and the installed lock has 5.1.0 (the
fix is in 5.0.0); GitHub had not re-read the wildcard pin.

**Check.**

```powershell
gh api repos/erjonb19/data-intake-platform/dependabot/alerts/43 --jq '{state, dismissed_reason}'
```

### [x] 12.10 Link the GHCR packages and re-run the release (2026-11-13)

**Why.** The first `v0.12.0` release failed on the GHCR push (`denied` on `dip-airflow`)
because the package was not linked to the repo. Linked and re-run by the owner; `v0.12.0` is
published (the GitHub release and the four images). The re-run needed the repo's SHA-pin rule
for actions off for a moment, since that workflow predates 24.5; it is back on.

**Check.** `git ls-remote --tags origin v0.12.0`, and
`docker pull ghcr.io/erjonb19/dip-airflow:v0.12.0`.

### [x] 24.3 A $5/month spend limit in the Anthropic Console (2026-11-13)

**Why.** The repo caps spend itself (`DIP_MONTHLY_CAP_USD`, counted from `ops.model_call`); a
limit at the provider holds even if that code has a bug. The owner moved the key to its own
`data-intake-platform` workspace with a $5/month limit, deleted the old key and updated the
`ANTHROPIC_API_KEY` GitHub secret.

**Check.** `gh secret list` shows `ANTHROPIC_API_KEY` updated 2026-11-13; the limit is under
the workspace's **Limits** in the Anthropic Console.

### [x] 24.7 Dependabot and private vulnerability reporting (2026-11-11)

**Why.** Alerts and security updates for vulnerable dependencies, and a private channel for
anyone who finds a hole (`SECURITY.md` points to it).

**Check.**

```powershell
gh api repos/erjonb19/data-intake-platform/automated-security-fixes
gh api repos/erjonb19/data-intake-platform/private-vulnerability-reporting
```

Both say enabled.
