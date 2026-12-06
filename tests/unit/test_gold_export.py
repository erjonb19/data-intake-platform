"""22.1: the healthcare gold export and its contract with the governed clinical agent.

Without a database: the contract file, the dbt models' declared (enforced) columns and the
package the builder writes must all agree. v1 itself is frozen here (FROZEN_V1): a changed
table, column, type, key or nullability in v1.yaml fails this test, so a schema change has
to be a new contract file (v2.yaml) with its own frozen copy, not an edit of v1.
tests/integration/test_gold_export.py builds a real package on Postgres; the kind E2E
(tests/e2e/gold_export.py) on the deployed stack.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from dip import extract, gold_export
from dip.contracts import REPO_ROOT

CONTRACT = gold_export.load_contract()
DBT = REPO_ROOT / "dbt"
FINGERPRINT = "0123456789abcdef"
SHA = "a" * 64


def contract_columns(table: str) -> list[dict]:
    return next(t for t in CONTRACT["tables"] if t["name"] == table)["columns"]


# Contract v1 as published to the governed clinical agent: (table, primary key, columns as
# (name, type, nullable)). Never edit this to match an edited v1.yaml: add v2.yaml (and
# FROZEN_V2) instead. Wording (descriptions, phi_rules) may change; nothing here may.
FROZEN_V1 = [
    ("member_eligibility", "member_id", [
        ("member_id", "bigint", False),
        ("year_of_birth", "integer", False),
        ("sex", "text", False),
        ("plan_code", "text", False),
        ("in_latest_file", "boolean", False),
    ]),
    ("claim_line", "claim_line_id", [
        ("claim_line_id", "bigint", False),
        ("claim_id", "bigint", False),
        ("line_number", "integer", False),
        ("member_id", "bigint", False),
        ("service_date", "date", False),
        ("place_of_service", "text", False),
        ("procedure_code", "text", False),
        ("procedure_system", "text", False),
        ("billed_amount", "numeric(12,2)", False),
        ("allowed_amount", "numeric(12,2)", False),
        ("paid_amount", "numeric(12,2)", False),
        ("coinsurance_amount", "numeric(12,2)", False),
        ("deductible_amount", "numeric(12,2)", False),
        ("payer", "text", False),
    ]),
]  # fmt: skip
FROZEN_V1_FORMAT = {
    "name": "healthcare_gold",
    "version": 1,
    "package_name": "dip-healthcare-gold",
    "package_version_pattern": r"^1\.[0-9]+\.[0-9]+$",
    "csv": {"encoding": "utf-8", "delimiter": ",", "quote": '"', "header": True,
            "line_terminator": "\n", "null_string": ""},
    "deid_reference_date": "2026-01-01",
}  # fmt: skip

# A row per table, as Postgres formats it (`::text`); None is NULL.
ROWS = {
    "member_eligibility": [
        ("481516234200", "1936", "F", "HMO", "true"),
        ("100000000001", "1980", "M", "PPO", "false"),
    ],
    "claim_line": [
        ("77", "5", "1", "481516234200", "2024-03-30", "11", "185349003", "SNOMED",
         "200.00", "150.00", "120.00", "30.00", "0.00", "Invented Health"),
    ],
}  # fmt: skip


class FakeConn:
    """Answers the builder's queries the way a warehouse built under the contract would."""

    def __init__(self, columns=None, rows=None, identifiers=("M000000001", "Alex")):
        self.columns = columns or {
            t["name"]: [(c["name"], gold_export.base_type(c["pg_type"])) for c in t["columns"]]
            for t in CONTRACT["tables"]
        }
        self.rows = rows or ROWS
        self.identifiers = identifiers
        self.result: list = []

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        pass

    def execute(self, sql, params=()):
        if "information_schema.columns" in sql:
            schema, table = params
            assert schema == "gold_shareable"
            self.result = list(self.columns.get(table, []))
        elif sql.startswith("select ") and " from gold_shareable." in sql:
            table = re.search(r"from gold_shareable\.(\w+) order by", sql).group(1)
            self.result = list(self.rows[table])
        elif "from ops.intake_file" in sql:
            assert params == (["healthcare.eligibility", "healthcare.claims"],)
            self.result = [("healthcare.claims", "b" * 64, 1), ("healthcare.eligibility", SHA, 1)]
        elif "ops_secret.deid_key" in sql:
            self.result = [(FINGERPRINT,)]
        elif sql == gold_export.IDENTIFIERS_SQL:
            self.result = [(v,) for v in self.identifiers] + [(None,)]
        else:
            raise AssertionError(f"unexpected query: {sql}")

    def fetchall(self):
        return self.result


def build(conn=None, version="1.0.0"):
    return gold_export.build_files(conn or FakeConn(), version, git_commit="0" * 40)


# The contract file


def test_contract_is_version_1_with_both_tables():
    assert CONTRACT["name"] == "healthcare_gold"
    assert CONTRACT["version"] == gold_export.CONTRACT_VERSION == 1
    assert [t["name"] for t in CONTRACT["tables"]] == ["member_eligibility", "claim_line"]
    assert re.fullmatch(CONTRACT["package_version_pattern"], "1.0.0")
    assert not re.fullmatch(CONTRACT["package_version_pattern"], "2.0.0")
    for table in CONTRACT["tables"]:
        names = [c["name"] for c in table["columns"]]
        assert len(names) == len(set(names))
        assert table["primary_key"] in names
        assert table["path"] == f"data/{table['name']}.csv"
        for c in table["columns"]:
            assert set(c) == {"name", "pg_type", "duckdb_type", "nullable", "deid", "description"}
            assert gold_export.base_type(c["pg_type"]) in extract.PG_TO_FRICTIONLESS
            assert c["deid"] in ("pseudonym", "shifted", "year only, 90+ top-coded", "none")


def test_v1_is_frozen():
    """v1.yaml's schema is what was published. Edit it and this fails: add v2.yaml."""
    v1 = gold_export.load_contract(1)
    got = [
        (
            t["name"],
            t["primary_key"],
            [(c["name"], c["pg_type"], c["nullable"]) for c in t["columns"]],
        )
        for t in v1["tables"]
    ]
    assert got == FROZEN_V1
    assert {k: v1[k] for k in FROZEN_V1_FORMAT} == FROZEN_V1_FORMAT
    duckdb = {"bigint": "BIGINT", "integer": "INTEGER", "text": "VARCHAR", "date": "DATE",
              "boolean": "BOOLEAN", "numeric(12,2)": "DECIMAL(12,2)"}  # fmt: skip
    for t in v1["tables"]:
        for c in t["columns"]:
            assert c["duckdb_type"] == duckdb[c["pg_type"]], c["name"]


def test_contract_holds_none_of_golds_identifying_columns():
    exported = {c["name"] for t in CONTRACT["tables"] for c in t["columns"]}
    # Coverage dates: the generators start coverage at max(dob, 2020-01-01) and end it at
    # death, so shifted coverage dates give away the shift, the birth date or the death date.
    forbidden = {"first_name", "last_name", "dob", "patient_ref", "file_date", "received_at",
                 "source_file_sha256", "coverage_start", "coverage_end"}  # fmt: skip
    assert not exported & forbidden
    # Every id is a pseudonym, every date shifted.
    for t in CONTRACT["tables"]:
        for c in t["columns"]:
            if c["name"].endswith("_id"):
                assert c["deid"] == "pseudonym", c
            if c["pg_type"] == "date":
                assert c["deid"] == "shifted", c


def test_reference_date_is_dbts():
    """dbt's var deid_reference_date is the date v1.yaml publishes (ages are top-coded, and
    the service-date window ends, there)."""
    project = yaml.safe_load((DBT / "dbt_project.yml").read_text(encoding="utf-8"))
    v1 = gold_export.load_contract(1)
    assert project["vars"]["deid_reference_date"] == v1["deid_reference_date"] == "2026-01-01"


# The dbt models: their enforced columns are the contract's


def test_dbt_model_contracts_match_the_export_contract():
    spec = yaml.safe_load(
        (DBT / "models/gold_shareable/_gold_shareable.yml").read_text(encoding="utf-8")
    )
    models = {m["name"]: m for m in spec["models"]}
    for table in CONTRACT["tables"]:
        model = models[f"share_{table['name']}"]
        declared = [
            (c["name"], c["data_type"].replace(" ", ""), "not_null" not in c.get("data_tests", []))
            for c in model["columns"]
        ]
        want = [(c["name"], c["pg_type"], c["nullable"]) for c in table["columns"]]
        assert declared == want, table["name"]
        sql = (DBT / f"models/gold_shareable/share_{table['name']}.sql").read_text("utf-8")
        assert f"alias='{table['name']}'" in sql


def test_dbt_project_enforces_the_contract_in_its_own_schema():
    project = yaml.safe_load((DBT / "dbt_project.yml").read_text(encoding="utf-8"))
    folder = project["models"]["dip"]["gold_shareable"]
    assert folder["+schema"] == gold_export.SCHEMA
    assert folder["+contract"] == {"enforced": True}
    assert "healthcare.gold_export" in folder["+tags"]
    # file_feed: the FHIR DAG (`--exclude tag:file_feed`) never builds it.
    assert "file_feed" in folder["+tags"]
    assert gold_export.DBT_SELECT == "tag:healthcare.gold_export"


def test_member_pseudonyms_have_their_own_hmac_domain():
    """Not 'person'/'shift' (OMOP): a member id cannot be joined to an OMOP person id."""
    sql = (DBT / "models/deid/deid_member_map.sql").read_text(encoding="utf-8")
    assert "deid_id('member_id', 'member')" in sql
    assert "deid_shift_days('member_id', 'member_shift')" in sql
    purposes = set()
    for path in (DBT / "models").rglob("*.sql"):
        text = path.read_text(encoding="utf-8")
        purposes |= set(re.findall(r"deid_id\([^,]+,\s*'(\w+)'\)", text))
        purposes |= set(re.findall(r"deid_shift_days\([^,)]+,\s*'(\w+)'\)", text))
    assert {"member", "member_shift", "claim", "claim_line"} <= purposes
    assert "person" in purposes  # the OMOP one, distinct


# The package


def test_package_matches_the_contract(tmp_path):
    files = build()
    descriptor = json.loads(files[extract.DESCRIPTOR])
    assert gold_export.check_descriptor(descriptor, CONTRACT) == []
    assert descriptor["dip_contract"] == {"name": "healthcare_gold", "version": 1}
    assert descriptor["licenses"] == [{"name": "CC0-1.0"}]
    assert descriptor["provenance"]["deid_key_fingerprint"] == FINGERPRINT
    assert descriptor["provenance"]["source_feeds"] == sorted(gold_export.FEEDS)
    assert descriptor["provenance"]["deid_reference_date"] == "2026-01-01"
    assert set(files) == {"data/member_eligibility.csv", "data/claim_line.csv",
                          extract.DESCRIPTOR, extract.MANIFEST}  # fmt: skip
    member = files["data/member_eligibility.csv"].decode("utf-8").splitlines()
    assert member[0] == ",".join(c["name"] for c in contract_columns("member_eligibility"))
    assert member[1] == "481516234200,1936,F,HMO,true"
    result = extract.write(files, tmp_path, "1.0.0")
    assert gold_export.check_package(result.path) == []


def test_builds_are_deterministic_and_versions_immutable(tmp_path):
    assert build() == build()
    assert not extract.write(build(), tmp_path, "1.0.0").reproduced_existing
    assert extract.write(build(), tmp_path, "1.0.0").reproduced_existing
    rows = {**ROWS, "claim_line": []}
    with pytest.raises(extract.ExtractExistsError, match="immutable"):
        extract.write(build(FakeConn(rows=rows)), tmp_path, "1.0.0")


@pytest.mark.parametrize("version", ["2.0.0", "1.0", "v1.0.0", "../1.0.0", "1.0.0/../x"])
def test_versions_follow_the_contract(version):
    with pytest.raises(ValueError, match="1.MINOR.PATCH"):
        build(version=version)


def test_a_changed_column_is_refused():
    columns = {t["name"]: [(c["name"], gold_export.base_type(c["pg_type"])) for c in t["columns"]]
               for t in CONTRACT["tables"]}  # fmt: skip
    for change in (
        lambda cols: cols.append(("first_name", "text")),  # a new column
        lambda cols: cols.pop(),  # a dropped one
        lambda cols: cols.__setitem__(1, ("year_of_birth", "text")),  # a new type
    ):
        changed = {k: list(v) for k, v in columns.items()}
        change(changed["member_eligibility"])
        with pytest.raises(gold_export.ContractMismatchError, match="the contract says"):
            build(FakeConn(columns=changed))


def test_a_missing_table_says_how_to_build_it():
    with pytest.raises(RuntimeError, match="tag:healthcare.gold_export"):
        build(FakeConn(columns={"member_eligibility": []}))


def test_a_raw_identifier_in_any_field_stops_the_build(tmp_path):
    rows = {**ROWS, "claim_line": [ROWS["claim_line"][0][:-1] + ("Alex",)]}
    with pytest.raises(gold_export.IdentifierLeakError) as err:
        build(FakeConn(rows=rows))
    # Where, never what.
    assert "data/claim_line.csv line 2 column payer" in str(err.value)
    assert "Alex" not in str(err.value)


def test_check_descriptor_names_each_difference():
    descriptor = json.loads(build()[extract.DESCRIPTOR])
    assert gold_export.check_descriptor(descriptor, CONTRACT) == []
    changed = json.loads(json.dumps(descriptor))
    changed["resources"][1]["schema"]["fields"][8]["type"] = "string"
    assert gold_export.check_descriptor(changed, CONTRACT)
    changed = {**descriptor, "dip_contract": {"name": "healthcare_gold", "version": 2}}
    assert any("dip_contract" in p for p in gold_export.check_descriptor(changed, CONTRACT))
    changed = {**descriptor, "resources": descriptor["resources"][:1]}
    assert any("resources differ" in p for p in gold_export.check_descriptor(changed, CONTRACT))


def test_check_package_finds_a_changed_or_extra_file(tmp_path):
    root = extract.write(build(), tmp_path, "1.0.0").path
    (root / "data/claim_line.csv").write_bytes(b"claim_line_id\n1\n")
    (root / "data/notes.csv").write_bytes(b"x\n")
    problems = gold_export.check_package(root)
    assert any("does not match its manifest" in p for p in problems)
    assert any("manifest lists" in p for p in problems)


def test_birth_dates_are_looked_for_outside_shifted_columns_only():
    files = {"data/claim_line.csv": b"member_id,service_date,payer\n1,1980-02-14,X\n"}
    births = {"1980-02-14"}
    assert gold_export.find_identifiers(files, births)
    assert not gold_export.find_identifiers(files, births, frozenset({"service_date"}))


def test_year_of_birth_top_codes_at_90():
    from datetime import date

    ref = date(2026, 1, 1)
    assert gold_export._year_of_birth(date(1980, 6, 1), 10, ref) == 1980
    assert gold_export._year_of_birth(date(1935, 12, 31), 1, ref) == 1936  # 90 that day
    assert gold_export._year_of_birth(date(1936, 1, 2), -1, ref) == 1936  # 90 that day
    assert gold_export._year_of_birth(date(1936, 1, 2), 1, ref) == 1936  # 89, born 1936
    assert gold_export._year_of_birth(date(1920, 1, 1), 5, ref) == 1936


# The reader's guide


def test_docs_show_the_duckdb_views_the_contract_gives():
    docs = (REPO_ROOT / "docs/exports.md").read_text(encoding="utf-8")
    assert gold_export.duckdb_sql("/path/to/healthcare_gold/1.0.0") in docs
    for table in CONTRACT["tables"]:
        for c in table["columns"]:
            assert f"`{c['name']}`" in docs, c["name"]


def test_cli_offers_the_package():
    main = Path(REPO_ROOT / "dip/__main__.py").read_text(encoding="utf-8")
    assert '"healthcare-gold"' in main
    assert gold_export.NAME == "healthcare-gold"


@pytest.mark.parametrize("action", ["build", "verify"])
def test_cli_refuses_a_bad_version_before_touching_anything(action, monkeypatch):
    from dip.__main__ import main

    monkeypatch.delenv("DIP_WAREHOUSE_DSN", raising=False)  # it must not get that far
    with pytest.raises(ValueError, match="1.MINOR.PATCH"):
        main(["extract", action, "--package", "healthcare-gold", "--version", "../../x"])
