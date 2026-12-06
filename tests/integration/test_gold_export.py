"""22.1: the healthcare gold export on Postgres. The eligibility and claims fixtures go
through intake and their feeds' dbt builds, then `dbt build --select
tag:healthcare.gold_export` and the package builder; the package must match the contract
and gold (recomputed independently), hold no raw identifier, and rebuild byte for byte."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dip import BUCKET_LANDING, extract, gold_export
from dip.contracts import load_contracts
from dip.dbt_runner import run_dbt
from dip.deid import install_key
from dip.intake import process_landing
from dip.storage import LocalStore
from tests.integration.conftest import DSN, rows, scalar

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
AT = datetime(2026, 10, 21, 6, 0, tzinfo=UTC)
KEY = "ci-test-key-0123456789abcdef0123456789abcdef"
COMMIT = "0" * 40


def build(*args: str) -> None:
    assert run_dbt(DSN, "build", *args, check=False).returncode == 0


@pytest.fixture(scope="module")
def gold(module_warehouse, tmp_path_factory):
    wh = module_warehouse
    store = LocalStore(tmp_path_factory.mktemp("store"))
    for feed, path in (("healthcare.eligibility", "eligibility/good/elig_good.csv"),
                       ("healthcare.claims", "claims/good/claims_good.csv")):  # fmt: skip
        store.put(BUCKET_LANDING, f"{feed}/{Path(path).name}", (FIXTURES / path).read_bytes())
    process_landing(store, wh, load_contracts(), AT)
    build("--select", "tag:healthcare.eligibility", "tag:healthcare.claims")
    install_key(wh.conn, KEY)
    build("--select", gold_export.DBT_SELECT)
    return wh


@pytest.fixture(scope="module")
def package(gold, tmp_path_factory):
    out = tmp_path_factory.mktemp("export")
    return out, gold_export.build(gold.conn, out, "1.0.0", git_commit=COMMIT)


def test_package_matches_the_contract_and_gold(gold, package):
    _, result = package
    assert not result.reproduced_existing
    assert gold_export.check_package(result.path) == []
    assert gold_export.check_against_gold(gold.conn, result.path) == []
    members = scalar(gold, "select count(*) from gold.member_eligibility")
    lines = scalar(gold, "select count(*) from gold.claim_line")
    assert members > 0 and lines > 0
    csv_rows = (result.path / "data/member_eligibility.csv").read_text("utf-8").splitlines()
    assert len(csv_rows) == members + 1
    descriptor = json.loads((result.path / extract.DESCRIPTOR).read_text("utf-8"))
    assert descriptor["provenance"]["source_feeds"] == sorted(gold_export.FEEDS)
    assert KEY not in json.dumps(descriptor)


def test_no_raw_identifier_or_name_in_any_file(gold, package):
    _, result = package
    text = "\n".join(p.read_text("utf-8") for p in sorted(result.path.rglob("*")) if p.is_file())
    for member_id, first, last in rows(
        gold, "select member_id, first_name, last_name from gold.member_eligibility"
    ):
        assert member_id not in text
        assert f",{first}," not in text and f",{last}," not in text
    for (claim_id,) in rows(gold, "select claim_id from gold.claim_line"):
        assert claim_id not in text


def test_member_pseudonyms_are_not_omop_pseudonyms(gold):
    """Own HMAC domain: the same source value under 'person' gives a different id."""
    same = scalar(
        gold,
        "select count(*) from deid.member_map as m"
        " where m.pseudo_member_id = ('x' || substr(encode(hmac('person:' || m.member_id,"
        " (select key from ops_secret.deid_key where key_id = 'default'), 'sha256'), 'hex'),"
        " 1, 15))::bit(60)::bigint",
    )
    assert same == 0
    assert scalar(gold, "select count(*) from deid.member_map where shift_days = 0") == 0


def test_rebuild_is_byte_identical_and_versions_immutable(gold, package):
    out, result = package
    again = gold_export.build(gold.conn, out, "1.0.0", git_commit=COMMIT)
    assert again.reproduced_existing and again.manifest_sha256 == result.manifest_sha256
    with pytest.raises(extract.ExtractExistsError, match="immutable"):
        gold_export.build(gold.conn, out, "1.0.0", git_commit="1" * 40)


def test_the_feed_dags_builds_leave_the_export_alone(gold):
    """A feed's own build (`tag:<feed>`) selects none of the export's models or tests."""
    before = scalar(gold, "select count(*) from gold_shareable.member_eligibility")
    with gold.conn.cursor() as cur:
        cur.execute("drop table gold_shareable.claim_line")
    gold.conn.commit()
    build("--select", "tag:healthcare.eligibility", "tag:healthcare.claims")
    assert scalar(gold, "select to_regclass('gold_shareable.claim_line') is null")
    assert scalar(gold, "select count(*) from gold_shareable.member_eligibility") == before
    build("--select", gold_export.DBT_SELECT)
    assert scalar(gold, "select to_regclass('gold_shareable.claim_line') is not null")
