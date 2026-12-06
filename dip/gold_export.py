"""22.1: the versioned, de-identified export of the healthcare gold layer.

The governed clinical agent (erjonb19/governed-clinical-agent) reads this package with
DuckDB. It holds the shareable tier of gold.member_eligibility and gold.claim_line
(dbt/models/gold_shareable: keyed pseudonyms, one date shift per member, year of birth
only, no names or source identifiers), as a Frictionless data package built by the same
code as the OMOP research extract (dip/extract.py): one CSV per table ordered by primary
key, `datapackage.json`, `manifest.sha256`, deterministic, and immutable once written.

The contract between the two repos is packs/healthcare/exports/healthcare_gold/v<N>.yaml.
A build refuses (writes nothing) when:
  - the version is not N.m.p for the contract's version N;
  - a table's live columns or types differ from the contract;
  - any field of any file equals a raw identifier gold holds (a member id, a first or last
    name, a patient_ref, a source claim or claim line id): a de-identification bug must
    not reach a file.
docs/exports.md is the reader's guide.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import yaml

from dip import extract
from dip.contracts import REPO_ROOT

NAME = "healthcare-gold"
SCHEMA = "gold_shareable"
CONTRACTS = REPO_ROOT / "packs" / "healthcare" / "exports" / "healthcare_gold"
CONTRACT_VERSION = 1
FEEDS = ("healthcare.eligibility", "healthcare.claims")
# What `dip extract verify --package healthcare-gold` rebuilds before comparing.
DBT_SELECT = "tag:healthcare.gold_export"
DEFAULT_OUT = Path("data/extracts/healthcare_gold")
# Raw identifiers gold holds; no field of the export may equal one. Fixed SQL, no input.
IDENTIFIERS_SQL = """
select member_id from gold.member_eligibility
union select first_name from gold.member_eligibility
union select last_name from gold.member_eligibility
union select patient_ref from gold.member_eligibility
union select member_id from gold.claim_line
union select claim_id from gold.claim_line
union select claim_line_id from gold.claim_line
"""


class ContractMismatchError(RuntimeError):
    pass


class IdentifierLeakError(RuntimeError):
    pass


def load_contract(version: int = CONTRACT_VERSION) -> dict[str, Any]:
    return yaml.safe_load((CONTRACTS / f"v{version}.yaml").read_text(encoding="utf-8"))


def base_type(pg_type: str) -> str:
    """information_schema's data_type for a contract type: numeric(12,2) -> numeric."""
    return pg_type.split("(", 1)[0].strip()


def expected_resources(contract: dict[str, Any]) -> list[dict[str, Any]]:
    """Each table's name, path and Frictionless schema, as a package must have them."""
    return [
        {
            "name": t["name"],
            "path": t["path"],
            "schema": {
                "fields": [
                    {"name": c["name"], "type": extract.PG_TO_FRICTIONLESS[base_type(c["pg_type"])]}
                    for c in t["columns"]
                ],
                "primaryKey": [t["primary_key"]],
            },
        }
        for t in contract["tables"]
    ]


def check_columns(table: dict[str, Any], live: list[tuple[str, str]]) -> list[str]:
    want = [(c["name"], base_type(c["pg_type"])) for c in table["columns"]]
    if list(live) == want:
        return []
    return [f"{SCHEMA}.{table['name']} has columns {list(live)}; the contract says {want}"]


def check_descriptor(descriptor: dict[str, Any], contract: dict[str, Any]) -> list[str]:
    """Differences between a package's datapackage.json and the contract (empty: none)."""
    problems = []
    want_contract = {"name": contract["name"], "version": contract["version"]}
    if descriptor.get("dip_contract") != want_contract:
        problems.append(f"dip_contract is {descriptor.get('dip_contract')}, not {want_contract}")
    if descriptor.get("name") != contract["package_name"]:
        problems.append(f"name is {descriptor.get('name')!r}, not {contract['package_name']!r}")
    if not re.fullmatch(contract["package_version_pattern"], str(descriptor.get("version"))):
        problems.append(
            f"version {descriptor.get('version')!r} does not match"
            f" {contract['package_version_pattern']}"
        )
    got = [
        {"name": r.get("name"), "path": r.get("path"), "schema": r.get("schema")}
        for r in descriptor.get("resources", [])
    ]
    want = expected_resources(contract)
    if got != want:
        problems.append(f"resources differ from the contract: {got} != {want}")
    return problems


def check_package(root: Path, contract: dict[str, Any] | None = None) -> list[str]:
    """A written package against the contract: its descriptor, and every file against the
    manifest and the descriptor's sizes and hashes. Empty: it conforms."""
    contract = contract or load_contract()
    descriptor = json.loads((root / extract.DESCRIPTOR).read_text(encoding="utf-8"))
    problems = check_descriptor(descriptor, contract)
    listed = {}
    for line in (root / extract.MANIFEST).read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        listed[name] = digest
    on_disk = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    on_disk.discard(extract.MANIFEST)
    if set(listed) != on_disk:
        problems.append(f"manifest lists {sorted(listed)}, the package has {sorted(on_disk)}")
    for name, digest in sorted(listed.items()):
        path = root / name
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            problems.append(f"{name} does not match its manifest sha256")
    for r in descriptor.get("resources", []):
        path = root / r.get("path", "")
        if not path.is_file():
            continue
        data = path.read_bytes()
        if r.get("bytes") != len(data) or r.get("hash") != f"sha256:{extract._sha256(data)}":
            problems.append(f"{r.get('path')} does not match its size or hash in the descriptor")
    return problems


def identifier_values(conn: Any) -> set[str]:
    return {v for (v,) in extract._query(conn, IDENTIFIERS_SQL) if v}


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in (*_strings(k), *_strings(v))]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return []


def find_identifiers(
    files: dict[str, bytes], values: set[str], skip_columns: frozenset[str] = frozenset()
) -> list[str]:
    """Where a field of a CSV (outside skip_columns), or a string of the descriptor, equals
    one of values. Says where (file, line, column), never the value: the value is the PHI."""
    hits = []
    for name, data in sorted(files.items()):
        if name.endswith(".csv"):
            reader = csv.reader(io.StringIO(data.decode("utf-8"), newline=""))
            header = next(reader, [])
            for line, row in enumerate(reader, start=2):
                hits += [
                    f"{name} line {line} column {col}"
                    for col, field in zip(header, row, strict=False)
                    if field in values and col not in skip_columns
                ]
        elif name == extract.DESCRIPTOR:
            if any(s in values for s in _strings(json.loads(data))):
                hits.append(name)
    return hits


def _provenance(conn: Any, git_commit: str | None, contract: dict[str, Any]) -> dict[str, Any]:
    files = extract._query(
        conn,
        "select feed, file_sha256, contract_version from ops.intake_file"
        " where status <> 'quarantined' and feed = any(%s) order by file_sha256, feed",
        (list(FEEDS),),
    )
    key = extract._query(
        conn, "select fingerprint from ops_secret.deid_key where key_id = 'default'"
    )
    if not key:
        raise RuntimeError("no de-identification key installed (python -m dip deid-key-install)")
    return {
        "source": (
            "Synthetic payer feeds (member eligibility, claim lines), via the dip intake flow"
        ),
        "source_feeds": sorted({feed for feed, _, _ in files}),
        "input_files": len(files),
        "inputs_sha256": extract._sha256("\n".join(sha for _, sha, _ in files).encode("utf-8")),
        "contract_versions": sorted({v for _, _, v in files}),
        "code_git_commit": git_commit or extract._git_commit(),
        "deid_key_fingerprint": key[0][0],
        "deid_reference_date": contract["deid_reference_date"],
    }


def check_version(version: str, contract: dict[str, Any] | None = None) -> None:
    """A package version is N.MINOR.PATCH for contract version N (and so a safe directory
    name); anything else is refused before any file or directory is touched."""
    contract = contract or load_contract()
    if not re.fullmatch(contract["package_version_pattern"], version):
        raise ValueError(
            f"version {version!r}: packages under contract v{contract['version']} are"
            f" {contract['version']}.MINOR.PATCH (docs/exports.md)"
        )


def build_files(
    conn: Any,
    version: str,
    license_id: str | None = None,
    git_commit: str | None = None,
    contract: dict[str, Any] | None = None,
) -> dict[str, bytes]:
    """All files of the package, in memory, keyed by name; checked before anything is
    written (see the module docstring)."""
    contract = contract or load_contract()
    check_version(version, contract)
    files: dict[str, bytes] = {}
    resources = []
    for table in contract["tables"]:
        name, pk, path = table["name"], table["primary_key"], table["path"]
        columns = extract._columns(conn, name, SCHEMA)
        if not columns:
            raise RuntimeError(
                f"{SCHEMA}.{name} does not exist; run"
                f" `python -m dip dbt build --select {DBT_SELECT}` first"
            )
        if problems := check_columns(table, columns):
            raise ContractMismatchError("; ".join(problems))
        data = extract._table_csv(conn, name, pk, columns, SCHEMA)
        files[path] = data
        resources.append(extract.resource(name, path, data, columns, pk))
    descriptor = {
        "profile": "data-package",
        "name": contract["package_name"],
        "title": "De-identified healthcare gold: member eligibility and claim lines (synthetic)",
        "description": (
            "Synthetic payer member eligibility and adjudicated claim lines, received through "
            "the dip intake flow, checked against their feed contracts, modeled in gold and "
            "de-identified (keyed pseudonyms, one date shift per member, year of birth only, "
            "ages 90+ top-coded, no names or source identifiers). Contains no real patient "
            f"data. Contract: {contract['name']} v{contract['version']}."
        ),
        "version": version,
        "licenses": [{"name": extract.resolve_license(license_id, mimic=False)}],
        "keywords": ["healthcare", "claims", "eligibility", "synthetic", "de-identified"],
        "dip_contract": {"name": contract["name"], "version": contract["version"]},
        "provenance": _provenance(conn, git_commit, contract),
        "resources": resources,
    }
    files = extract.finish(files, descriptor)
    if problems := check_descriptor(descriptor, contract):
        raise ContractMismatchError("; ".join(problems))
    if leaks := find_identifiers(files, identifier_values(conn)):
        raise IdentifierLeakError(
            f"{len(leaks)} field(s) equal a raw identifier from gold; nothing written: "
            + "; ".join(leaks[:20])
        )
    return files


def build(
    conn: Any,
    out_root: Path,
    version: str,
    license_id: str | None = None,
    git_commit: str | None = None,
) -> extract.BuildResult:
    return extract.write(build_files(conn, version, license_id, git_commit), out_root, version)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _year_of_birth(dob: date, shift: int, ref: date) -> int:
    """What share_member_eligibility computes, recomputed here: the shifted birth year, or
    the reference year minus 90 for anyone 90 or older on the reference date."""
    born = dob + timedelta(days=shift)
    age = ref.year - born.year - ((ref.month, ref.day) < (born.month, born.day))
    return ref.year - 90 if age >= 90 else born.year


def check_against_gold(conn: Any, root: Path, contract: dict[str, Any] | None = None) -> list[str]:
    """A written package against the warehouse it came from (the E2E's and the integration
    test's check; needs a login that reads gold and deid): every gold member and claim line
    is in it, under its pseudonym, with year of birth, shifted dates and values recomputed
    here independently; no member's row holds their names, birth date, member id or
    patient_ref; and no field anywhere equals a raw identifier. Messages hold counts and
    places, never values."""
    contract = contract or load_contract()
    ref = date.fromisoformat(contract["deid_reference_date"])
    problems = []
    members = extract._query(
        conn,
        "select g.member_id, g.first_name, g.last_name, g.dob, g.patient_ref, g.sex,"
        " g.plan_code, g.coverage_start, g.coverage_end, g.in_latest_file,"
        " m.pseudo_member_id, m.shift_days"
        " from gold.member_eligibility as g"
        " left join deid.member_map as m on m.member_id = g.member_id",
    )
    exported = {r["member_id"]: r for r in _read_csv(root / "data/member_eligibility.csv")}
    if len(exported) != len(members):
        problems.append(f"{len(exported)} members exported, gold has {len(members)}")
    missing = wrong = leaked = 0
    for raw_id, first, last, dob, ref_id, sex, plan, start, end, latest, pseudo, shift in members:
        row = exported.get(str(pseudo)) if pseudo is not None else None
        if row is None:
            missing += 1
            continue
        want = {
            "member_id": str(pseudo),
            "year_of_birth": str(_year_of_birth(dob, shift, ref)),
            "sex": sex,
            "plan_code": plan,
            "coverage_start": (start + timedelta(days=shift)).isoformat(),
            "coverage_end": (end + timedelta(days=shift)).isoformat() if end else "",
            "in_latest_file": "true" if latest else "false",
        }
        wrong += row != want
        leaked += bool({raw_id, first, last, ref_id} & set(row.values()))
    for count, what in ((missing, "gold member(s) missing from the export"),
                        (wrong, "member row(s) whose values differ from gold, recomputed"),
                        (leaked, "member row(s) holding their own name or id")):  # fmt: skip
        if count:
            problems.append(f"{count} {what}")

    claims = extract._query(
        conn,
        "select coalesce(m.pseudo_member_id::text, ''),"
        " coalesce((c.service_date + m.shift_days)::text, ''),"
        " c.line_number::text, c.procedure_code, c.paid_amount::text, c.payer"
        " from gold.claim_line as c"
        " left join deid.member_map as m on m.member_id = c.member_id",
    )
    keys = ("member_id", "service_date", "line_number", "procedure_code", "paid_amount", "payer")
    got = sorted(tuple(r[k] for k in keys) for r in _read_csv(root / "data/claim_line.csv"))
    if got != sorted(claims):
        problems.append(
            f"claim lines differ from gold, recomputed: {len(got)} exported, {len(claims)} in"
            " gold (compared on member pseudonym, shifted date, line, code, paid, payer)"
        )
    files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    if leaks := find_identifiers(files, identifier_values(conn)):
        problems.append(f"{len(leaks)} field(s) equal a raw identifier: {leaks[:20]}")
    # Birth dates: nowhere but in a shifted date column, which is checked above to hold
    # gold's date plus the member's shift (a shifted date may equal some birth date by
    # chance, so those columns are left out rather than flagged).
    shifted = frozenset(
        c["name"] for t in contract["tables"] for c in t["columns"] if c["deid"] == "shifted"
    )
    births = {dob.isoformat() for _, _, _, dob, *_ in members if dob}
    if leaks := find_identifiers(files, births, skip_columns=shifted):
        problems.append(f"{len(leaks)} field(s) equal a member's birth date: {leaks[:20]}")
    return problems


def duckdb_sql(root: str, contract: dict[str, Any] | None = None) -> str:
    """DuckDB views over a package directory, every column typed from the contract (no
    type sniffing). docs/exports.md shows this for a placeholder root."""
    contract = contract or load_contract()
    csv_rules = contract["csv"]
    statements = []
    for t in contract["tables"]:
        columns = ",\n".join(f"        '{c['name']}': '{c['duckdb_type']}'" for c in t["columns"])
        statements.append(
            f"CREATE VIEW {t['name']} AS SELECT * FROM read_csv(\n"
            f"    '{root}/{t['path']}',\n"
            f"    header = true, delim = '{csv_rules['delimiter']}',"
            f" quote = '{csv_rules['quote']}', escape = '{csv_rules['quote']}',\n"
            f"    nullstr = '{csv_rules['null_string']}', auto_detect = false,\n"
            f"    columns = {{\n{columns}\n    }}\n"
            ");"
        )
    return "\n\n".join(statements) + "\n"
