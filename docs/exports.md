# The healthcare gold export (22.1)

A versioned, de-identified copy of the healthcare gold layer, for the governed clinical
agent ([erjonb19/governed-clinical-agent](https://github.com/erjonb19/governed-clinical-agent),
its item 26), which reads it with DuckDB. This page is written for that repo: where the
files are, how to read them, what each column means, and what may change.

All data is synthetic: the payer feeds are generated from Synthea patients or invented.

## The contract

`packs/healthcare/exports/healthcare_gold/v1.yaml` is the contract between the two repos:
every table, column, type, primary key, the CSV dialect and the de-identification rules.
Copy it into the reading repo (pinned to its version) rather than reading it across repos.

Three checks keep a package and the contract equal:

1. The dbt models behind the export (`dbt/models/gold_shareable/`) have an enforced dbt
   model contract: a model whose columns or types change fails its own build.
   `tests/unit/test_gold_export.py` fails CI when those declared columns (names, types,
   not-null) and the export contract disagree, and it holds a frozen copy of v1's tables,
   columns, types, keys and nullability, so v1 cannot be edited in place.
2. `python -m dip extract build --package healthcare-gold` refuses to write a package
   whose live columns differ from the contract, whose version does not match it, or in
   which any field equals a raw identifier from gold (a member id, a name, a patient_ref,
   a source claim or claim line id). Nothing is written.
3. The kind E2E (`tests/e2e/gold_export.py`, in `scripts/e2e.sh`) builds a package from the
   files the E2E cases dropped into the platform and checks it against the contract and
   against gold (below).

## Versioning and compatibility

- **Contract version N** (`v1.yaml`, `"dip_contract": {"name": "healthcare_gold", "version": 1}`
  in `datapackage.json`). Adding, removing or renaming a table or column, or changing a
  type, key or nullability, is a new contract file (`v2.yaml`); `v1.yaml` is never changed except for
  wording. Readers check `dip_contract.version` and refuse a version they were not built
  for.
- **Package version N.MINOR.PATCH**, with N the contract version (the builder refuses
  anything else). A new MINOR or PATCH is new data under the same columns: a reader for
  contract 1 reads every 1.x.y.
- **A published version is immutable.** Building it again either reproduces it byte for
  byte (same inputs, code and key) or fails; new data needs a new version.
- **Pseudonyms are stable for one key.** Every package carries
  `provenance.deid_key_fingerprint`; two packages with the same fingerprint use the same
  pseudonyms and shifts, so a member keeps their id across versions. A new key changes
  every id and date: compare fingerprints before comparing packages.

## Where the files are and how they are made

On the platform (with eligibility and claims files loaded through any intake channel):

```bash
python -m dip dbt build --select tag:healthcare.gold_export    # gold -> gold_shareable
python -m dip extract build --package healthcare-gold --version 1.0.0
# wrote extract 1.0.0 at data/extracts/healthcare_gold/1.0.0 (manifest sha256 ...)
python -m dip extract verify --package healthcare-gold --version 1.0.0   # reproducible?
```

`--out DIR` writes to `DIR/1.0.0/` instead. A package directory holds:

| File | What |
| --- | --- |
| `data/member_eligibility.csv` | one row per member |
| `data/claim_line.csv` | one row per claim line |
| `datapackage.json` | a [Frictionless data package](https://specs.frictionlessdata.io/data-package/) descriptor: columns and types, primary keys, license (CC0-1.0, synthetic data), each file's size and sha256, `dip_contract`, and provenance (input feeds, a digest of the input files' sha256, the code commit, the key fingerprint, the reference date for ages) |
| `manifest.sha256` | the sha256 of every other file (`sha256sum -c manifest.sha256`) |

The dbt step needs the de-identification key installed (the FHIR DAG installs it, or
`python -m dip deid-key-install`) and both feeds loaded at least once. The models are
tagged `file_feed`, so the FHIR DAG does not build them, and not with a feed's tag, so a
feed's DAG does not either: the export is built on demand.

CSV dialect: UTF-8, comma, `"` quotes, a header row, LF line ends, rows ordered by primary
key; an empty field would be NULL, and no v1 column is nullable. Values are formatted by Postgres:
dates `YYYY-MM-DD`, booleans `true`/`false`, amounts with two decimals.

## Reading it with DuckDB

Every type is given, so DuckDB never guesses (this text is generated from the contract
by `dip.gold_export.duckdb_sql`, and a unit test keeps the two equal):

```sql
CREATE VIEW member_eligibility AS SELECT * FROM read_csv(
    '/path/to/healthcare_gold/1.0.0/data/member_eligibility.csv',
    header = true, delim = ',', quote = '"', escape = '"',
    nullstr = '', auto_detect = false,
    columns = {
        'member_id': 'BIGINT',
        'year_of_birth': 'INTEGER',
        'sex': 'VARCHAR',
        'plan_code': 'VARCHAR',
        'in_latest_file': 'BOOLEAN'
    }
);

CREATE VIEW claim_line AS SELECT * FROM read_csv(
    '/path/to/healthcare_gold/1.0.0/data/claim_line.csv',
    header = true, delim = ',', quote = '"', escape = '"',
    nullstr = '', auto_detect = false,
    columns = {
        'claim_line_id': 'BIGINT',
        'claim_id': 'BIGINT',
        'line_number': 'INTEGER',
        'member_id': 'BIGINT',
        'service_date': 'DATE',
        'place_of_service': 'VARCHAR',
        'procedure_code': 'VARCHAR',
        'procedure_system': 'VARCHAR',
        'billed_amount': 'DECIMAL(12,2)',
        'allowed_amount': 'DECIMAL(12,2)',
        'paid_amount': 'DECIMAL(12,2)',
        'coinsurance_amount': 'DECIMAL(12,2)',
        'deductible_amount': 'DECIMAL(12,2)',
        'payer': 'VARCHAR'
    }
);
```

Before loading, a reader should check `manifest.sha256`, and that `datapackage.json` has
`dip_contract.version` 1 and the fields the contract lists.

## The tables

### member_eligibility

One row per member the payer ever listed, from the newest eligibility file that lists
them. Primary key `member_id`.

| Column | Type | Meaning |
| --- | --- | --- |
| `member_id` | BIGINT | Pseudonymous member id; joins `claim_line.member_id` |
| `year_of_birth` | INTEGER | Year of birth, from the shifted birth date; members 90 or older on 2026-01-01 are given 1936, so 1936 means born in 1936 or earlier |
| `sex` | VARCHAR | F, M or U |
| `plan_code` | VARCHAR | HMO, PPO, EPO or HDHP |
| `in_latest_file` | BOOLEAN | true for a current member (the newest file lists them); false for one dropped or whose row in it was quarantined |

### claim_line

One row per adjudicated claim line ever received, from the newest file that has it.
Primary key `claim_line_id`. A line's member may be missing from `member_eligibility`:
the platform reports that as a data quality finding, and keeps the line.

| Column | Type | Meaning |
| --- | --- | --- |
| `claim_line_id` | BIGINT | Pseudonymous claim line id |
| `claim_id` | BIGINT | Pseudonymous claim id; a claim's lines share it |
| `line_number` | INTEGER | Line within the claim, 1 to 999 |
| `member_id` | BIGINT | Pseudonymous member id, as in `member_eligibility` |
| `service_date` | DATE | Date of service, shifted |
| `place_of_service` | VARCHAR | CMS place-of-service code (11 office, 21 inpatient, 23 emergency room, ...) |
| `procedure_code` | VARCHAR | The service's code in `procedure_system` |
| `procedure_system` | VARCHAR | SNOMED, CDT, LOINC, CVX or LOCAL |
| `billed_amount` | DECIMAL(12,2) | Billed, in dollars |
| `allowed_amount` | DECIMAL(12,2) | Allowed by the payer |
| `paid_amount` | DECIMAL(12,2) | Paid by the payer |
| `coinsurance_amount` | DECIMAL(12,2) | The member's coinsurance |
| `deductible_amount` | DECIMAL(12,2) | The member's deductible |
| `payer` | VARCHAR | The payer's name (an organization) |

## De-identification (the PHI rules)

The export is the shareable tier of gold, built by dbt from the restricted tier with the
platform's de-identification key, in its own schema, `gold_shareable` (readable by the
`dip_researcher` role, like `omop_shareable`; the cohort reader gets nothing of it):

- **Keyed pseudonyms.** Every id is HMAC-SHA256 of the source id under the key, cut to a
  60-bit integer (the `deid_id` macro). Member ids use their own HMAC domain (`member`), not
  the OMOP tier's (`person`): a member id is not equal to, and cannot be computed from, an
  OMOP person id, and there is no shared key column. That does not make the tiers
  unlinkable (see the residual risks below). The restricted map, `deid.member_map`, is
  granted to nobody.
- **One date shift per member**, 1 to 180 days either way and never 0, from the same key
  (its own domain, `member_shift`). Service dates, the only dates exported, all move by it,
  so the days between a member's services are exact. The shift is not published, but it is
  not secret either: the window the real dates fall in bounds it, often tightly (the first
  residual risk below).
- **Year of birth only**, from the shifted birth date, with everyone 90 or older on the
  reference date (2026-01-01) given 1936.
- **No coverage dates.** gold has `coverage_start` and `coverage_end`, but the payer feeds'
  generators (`packs/healthcare/generators/eligibility.py`, `dip/volume.py`) start coverage
  at the later of the birth date and 2020-01-01, and end it at death. Shifted, a coverage
  start of a member born before 2020 is 2020-01-01 plus the member's shift, which gives the
  shift away and with it every real service date; for a member born later it is the
  shifted birth date to the day; and the coverage end, or the coverage length, gives the
  death date. So neither is exported, in any form. `in_latest_file` (is the member current)
  is kept.
- **Dropped**: names, birth date, coverage dates, the payer member id, `patient_ref` (the
  link to the clinical record), source claim and claim line ids, and the file metadata
  gold keeps (`file_date`, `received_at`, `source_file_sha256`): file dates are real,
  unshifted dates, and file hashes would link rows back to raw files.
- **Kept as they are**: sex, plan, place of service, procedure codes, amounts and payer.
  They are not identifiers on their own; small groups still need the reader's
  suppression (the governed agent's PHI guard suppresses small cells).

A dbt test tagged with the export (`dbt/tests/gold_export_deid_bounds.sql`) fails the build
if any year of birth is before 1936 or any member's shift is 0 or beyond 180 days.

### Residual risks (the reader's to manage)

- **The shift can be narrowed from the date window, and then undone.** Every real service
  date lies between 2020-01-01 and 2026-01-01: the claims generator
  (`packs/healthcare/generators/claims.py`) drops lines before 2020-01-01, and Synthea's
  end date is the reference date, 2026-01-01, which the contract publishes. A member's
  exported (shifted) date is the real date plus their shift `s`, so
  `max(service_date) - 2026-01-01 <= s <= min(service_date) - 2020-01-01`, with the
  exported service dates. For example, a member whose shifted dates run from 2020-03-15 to
  2026-03-10 has `s` between +68 and +74 days (2026-03-10 is 68 days after 2026-01-01,
  2020-03-15 is 74 days after 2020-01-01). A member with many claims spread over the
  window has `s` pinned to within days, and then every real service date follows, to
  within those days, including a newborn's first service (near the birth date) and a
  decedent's last (near the death date). With synthetic data this is accepted for now. A
  stronger mitigation, such as coarsening dates (to month or year) or suppressing dates
  near the window's edges, is the owner's decision and would be a new contract version.
  The OMOP shareable tier has a similar property:
  `share_observation_period.observation_period_end_date` is often the shifted Synthea end
  date, which gives that person's shift directly.

- **Linking to the OMOP tier by content.** The claims are derived from the same Synthea
  encounters as the OMOP tier. A reader holding both `gold_shareable` (or this package) and
  `omop_shareable` could match a member to an OMOP person by the pattern of gaps between
  their service dates, and by the codes on those dates, even though the ids and shifts are
  unrelated. Do not give one reader both, or treat the pair as linkable.
- **Small cells.** Rare codes, places of service, plans or payers can single a member out.
  The export does not suppress small groups; the reader must (the governed agent's PHI
  guard suppresses counts under 11).
- **The top-coded year with later service dates.** 1936 means "born in 1936 or earlier",
  so a 1936 member with a service date in 2026 or later was 90 or older at that service:
  the top-coded group is still recognisable as the oldest. Treat 1936 as "90 or older",
  never compute a finer age for it, and keep it under the same small-cell rule.

This shows the method on synthetic data. It is not a certified HIPAA Safe Harbor or Expert
Determination process.

## The end-to-end check here

`tests/e2e/gold_export.py` runs in the kind E2E after the file-feed cases have loaded
eligibility and claims through the deployed intake:

1. `dbt build --select tag:healthcare.gold_export` (from the runner, with dbt from
   `requirements/dbt.txt`, the hash-locked set the images use);
2. `python -m dip extract build --package healthcare-gold --version 1.0.0`, twice: the second
   build reproduces the first;
3. the package against the contract and its manifest (`gold_export.check_package`);
4. the package against gold (`gold_export.check_against_gold`): every gold member and claim
   line is there under its pseudonym, with the year of birth and shifted service dates
   recomputed independently from gold and the restricted map; no field equals a name, member
   id, patient_ref or source claim id from gold; no birth date appears outside the shifted
   service dates (which hold gold's dates plus the shift, checked above).

`tests/integration/test_gold_export.py` does the same on Postgres in CI's test job.
