# Benchmarks (19.3)

Measured, not estimated. Every number below comes from a run named here; rerun it with the
command given. All data is synthetic (`dip generate`, 19.1). No model calls, $0.

## Where it ran

The proof workflow's `scale` job (`.github/workflows/proof.yml`, `scripts/proof_scale.py`) on
a GitHub-hosted `ubuntu-latest` runner (15.3 to 15.6 GiB of memory), with the core profile on
a fresh kind cluster. Airflow runs tasks with the KubernetesExecutor (parallelism 2); each task
pod is limited to 768 MiB (`infra/helm-values/airflow.yaml`, `workers.resources`). Files land
in MinIO, then the feed's intake DAG takes every file in its landing folder in one run.

```powershell
gh workflow run proof.yml --ref <branch> -f job=scale -f scale_sizes="100000 1000000"
```

## Results

Run 47271870172 (2026-12-04), sizes 100k then 1M:

| Members | Feed | Files | Size | Rows | DAG run (landing to gold) | Rows/s | Result |
|---|---|---|---|---|---|---|---|
| 100,000 | eligibility | 1 | 9.3 MB | 100,000 | 30.1 s | 3,322 | every row in gold |
| 100,000 | claims | 5 | 33.2 MB | 200,403 | 45.1 s | 4,444 | every row in gold |
| 1,000,000 | eligibility | 1 | 92.9 MB | 1,000,000 | failed after 15 s | | the intake task ran out of memory |

At 100k nothing was quarantined, and `gold.member_eligibility` and `gold.claim_line` held
exactly the generated members and claim lines. The runner's peak memory for the whole run
was 4.0 GiB of 15.3 GiB.

Run 47346095963 (2026-12-04), 1M only, with diagnostics: the same failure. The eligibility
DAG's `intake` task was `OOMKilled` (exit 137) 13 s after it started, and `transform` never
ran. Peak memory on the runner: 3.8 GiB of 15.6 GiB, so the limit was the pod's, not the
machine's.

## The first bottleneck

**The intake holds a whole file in memory, and a task pod has 768 MiB.** `dip/csvfeed.py`'s
`validate_csv` decodes the file, parses every row into a list, then builds a dict per row
before any row is loaded. On the laptop, validating the 100k-member eligibility file (9.3 MB)
peaks at 164 MB of Python allocations (`tracemalloc`), most of it the parsed rows
(`csvfeed.py:213`) and the per-row dicts (`csvfeed.py:255`). That grows with the file: about
1.6 GB for 1M members before loading starts, so the pod is killed.

**Fix 1, the streamed intake (2026-12-05).** `validate_csv` reads the file in passes and keeps
only the rejected rows and the unique keys; the accepted rows are read again while they load,
and the load uses COPY. On the laptop the 100k file now peaks at 11 MB (was 164 MB), at the
same speed (`tests/unit/test_csvfeed_stream.py`).

Run 47609815194 (2026-12-06), sizes 300k then 1M, with the intake logging the task pod's
memory (cgroup `memory.current`) after each step:

| Members | Feed | Files | Size | Rows | DAG run | Result |
|---|---|---|---|---|---|---|
| 300,000 | eligibility | 1 | 27.9 MB | 300,000 | 45.1 s | every row in gold |
| 300,000 | claims | 13 | 99.6 MB | 600,908 | 75.2 s | every row in gold |
| 1,000,000 | eligibility | 1 | 92.9 MB | 1,000,000 | failed | OOMKilled during the load |

The 1M file's pod: 595 MiB after reading it, 595 MiB after the raw copy, 619 MiB after
validation (+24 MiB), then killed at 768 MiB during the load. Peak on the runner: 4.2 GiB.

**The step that grows is the load.** psycopg's COPY writer flushes to the server only on
macOS; on Linux it hands each chunk to libpq, which (psycopg runs it nonblocking) grows its
output buffer rather than wait when Postgres takes the rows more slowly than they come. That
buffer is C memory, so tracemalloc on the laptop never saw it. At 300k the whole COPY (about
45 MB of text) fits; at 1M (about 150 MB) it does not.

**Fix 2 (2026-12-06):** the bronze COPY uses a writer that flushes every chunk (128 KiB) and
waits for it to reach Postgres (`dip/warehouse.py`, `flushing_writer`;
`tests/unit/test_copy_flush.py`), so the buffer holds one chunk. Not yet proven at 1M: the
scale job has to run again (it is queued for the owner).

The earlier options, before the streamed intake, were:
- **A streaming intake:** read, check and load the rows in batches inside one transaction,
  keeping only the unique-key values in memory; the file-level rules (`max_bad_row_ratio`,
  `min_rows`) decide at the end and roll back a rejected file. Memory then stays flat with
  file size. It is a rewrite of the intake's core.
- **A larger limit for intake tasks:** a pod override for the intake task (for example 3 GiB).
  One line, and enough for 1M members, but the next size up fails the same way.

Not measured yet, because the 1M run stopped at eligibility: claims at 1M (about 2M lines in
40 files), and the 95th-percentile landing-to-gold time across many separately landed files
(each run here takes a whole batch in one DAG run, so per-file latency equals the run's).
