"""19.1: the volume generator writes files every contract and DQ rule accepts, the same files
for the same arguments, and a flood of small files on request."""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from dip.contract_author import dry_run
from dip.contracts import load_contracts
from dip.volume import generate

AS_OF = date(2026, 12, 2)
RECEIVED = datetime(2026, 12, 2, 12, tzinfo=UTC)


@pytest.fixture(scope="module")
def files(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("volume")
    generate(3000, out, AS_OF, claims_per_file=2000)
    return out


def _rows(path: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(path.read_text("utf-8"))))


def test_every_file_passes_its_contract_with_nothing_rejected(files):
    contracts = load_contracts()
    for path, feed in [(p, "healthcare.eligibility") for p in files.glob("elig_*.csv")] + [
        (p, "healthcare.claims") for p in files.glob("claims_*.csv")
    ]:
        run = dry_run(contracts[feed], path.read_bytes(), RECEIVED, path.name)
        assert not run["file_rejected"] and run["rejected"] == 0, (path.name, run)
        assert run["accepted"] > 0


def test_claims_pass_the_packs_dq_rules(files):
    members = {r["member_id"]: r for r in _rows(next(files.glob("elig_*.csv")))}
    lines = [r for p in sorted(files.glob("claims_*.csv")) for r in _rows(p)]
    assert len({r["claim_line_id"] for r in lines}) == len(lines)
    for r in lines:
        billed, allowed, paid = (Decimal(r[k]) for k in ("billed_amount", "allowed_amount",
                                                          "paid_amount"))  # fmt: skip
        share = Decimal(r["coinsurance_amount"]) + Decimal(r["deductible_amount"])
        assert paid <= allowed <= billed and paid + share <= allowed + Decimal("0.01"), r
        m = members[r["member_id"]]  # claims_within_coverage: a known member
        assert m["coverage_start"] <= r["service_date"] <= (m["coverage_end"] or "9999-12-31")
        assert r["service_date"] <= AS_OF.isoformat()


def test_the_same_arguments_give_the_same_files(files, tmp_path):
    generate(3000, tmp_path, AS_OF, claims_per_file=2000)
    for path in files.iterdir():
        assert (tmp_path / path.name).read_bytes() == path.read_bytes(), path.name


def test_members_are_distinct_and_the_count_is_right(files):
    rows = _rows(next(files.glob("elig_*.csv")))
    assert len(rows) == 3000 == len({r["member_id"] for r in rows})


def test_a_flood_writes_that_many_small_files_and_stops(tmp_path):
    got = generate(500, tmp_path, AS_OF, claims_per_file=10, flood=7)
    assert got["claim_files"] == 7 and got["claim_lines"] == 70
    assert len(list(tmp_path.glob("claims_*.csv"))) == 7
