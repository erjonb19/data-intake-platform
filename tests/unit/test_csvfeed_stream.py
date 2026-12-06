"""19.3: the CSV intake reads a file in passes instead of holding its rows, so a large file
fits in a task pod. Same results as before, much less memory."""

from __future__ import annotations

import json
import tracemalloc
from datetime import date
from pathlib import Path

from dip.contracts import load_contracts
from dip.csvfeed import AcceptedRows, CsvResult, Row, check_rows, validate_csv
from dip.volume import generate
from tests.unit.test_csvfeed_rules import contract

TODAY = date(2026, 12, 5)


def test_accepted_rows_are_read_again_on_each_iteration(tmp_path: Path):
    c = contract(tmp_path)
    r = validate_csv(b"id,amount,flag,code,note\n1,1.00,true,a,x\n2,2.00,true,b,y\n", c)
    assert isinstance(r.accepted, AcceptedRows) and len(r.accepted) == 2
    first, second = list(r.accepted), list(r.accepted)
    assert first == second == r.accepted
    assert [row.row_number for row in first] == [1, 2]
    assert r.accepted[-1].record["code"] == "b" and r.accepted[0:1] == first[:1]


def test_duplicates_rows_and_blank_lines_as_before(tmp_path: Path):
    """A repeated key rejects every copy (the copy that failed another check keeps its own
    reason); row numbers skip blank lines; the rejected rows come back in file order."""
    data = (
        b"id,amount,flag,code,note\n"
        b"1,1.00,true,a,\n"  # 1: duplicate code a
        b"\n"
        b"2,x,true,a,\n"  # 2: bad amount (keeps VALUE.TYPE), still makes code a ambiguous
        b"3,3.00,true,c,\n"  # 3: fine
        b"4,4.00\n"  # 4: field count
        b"3,5.00,true,d,\n"  # 5: duplicate id 3, which also rejects row 3
    )
    r = validate_csv(data, contract(tmp_path))
    assert [(row.row_number, v.reason_code) for row, v in r.rejected] == [
        (1, "KEY.DUPLICATE:code"),
        (2, "VALUE.TYPE:amount"),
        (3, "KEY.DUPLICATE:id"),
        (4, "ROW.FIELD_COUNT"),
        (5, "KEY.DUPLICATE:id"),
    ]
    assert list(r.accepted) == [] and len(r.accepted) == 0
    assert r.skipped["blank_line"] == 1


def test_a_parse_error_after_a_drifted_header_is_still_a_parse_error(tmp_path: Path):
    r = validate_csv(b'wrong,header\n"unclosed,1\n', contract(tmp_path))
    assert [v.reason_code for v in r.file_violations] == ["FILE.PARSE_ERROR"]


def test_an_encoding_error_anywhere_rejects_the_file(tmp_path: Path):
    data = b"id,amount,flag,code,note\n" + b"1,1.00,true,a,x\n" * 70_000 + b"2,2.00,true,\xff,y\n"
    r = validate_csv(data, contract(tmp_path))
    assert [v.reason_code for v in r.file_violations] == ["FILE.ENCODING"]
    assert r.accepted == []


def test_lists_from_other_readers_still_work():
    spec = {"columns": [{"name": "a", "unique": True}], "on_row_violation": "quarantine_row",
            "max_bad_row_ratio": 1}  # fmt: skip
    r = check_rows([["a"], ["1"], ["1"], ["2"]], spec, TODAY, CsvResult())
    assert [row.row_number for row, _ in r.rejected] == [1, 2]
    assert list(r.accepted) == [Row(3, {"a": "2"})]


def test_memory_stays_flat_with_file_size(tmp_path: Path):
    """Before 19.3 validating the 100k-member eligibility file peaked at 164 MB (17 times
    the file) and the 1M file was OOMKilled in a 768 MiB pod. Now the peak is about the
    size of the file, most of it the unique keys."""
    generate(20_000, tmp_path, TODAY)
    data = next(tmp_path.glob("elig_*.csv")).read_bytes()
    c = load_contracts()["healthcare.eligibility"]
    tracemalloc.start()
    try:
        r = validate_csv(data, c)
        loaded = sum(len(json.dumps(row.record)) for row in r.accepted)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(r.accepted) == 20_000 and not r.rejected and loaded
    assert peak < 3 * len(data), f"peak {peak} bytes for a {len(data)}-byte file"
