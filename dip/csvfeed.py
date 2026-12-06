"""Validate a delimited text file (CSV) against a `csv` data contract (Stage 1).

File-level violations quarantine the whole file: it cannot be decoded, has no header, or
its header drifted from the contract (`SCHEMA.MISSING_COLUMN:<col>`,
`SCHEMA.UNEXPECTED_COLUMN:<col>`, `SCHEMA.DUPLICATE_COLUMN:<col>`). Schema drift is caught
here by plain code; nothing downstream guesses at a changed layout.

Row-level checks run per column (`VALUE.REQUIRED`, `VALUE.TYPE`, `VALUE.PATTERN`,
`VALUE.NOT_ALLOWED`, `VALUE.OUT_OF_RANGE`, `KEY.DUPLICATE`, each suffixed with the column)
plus `ROW.FIELD_COUNT`. With `on_row_violation: quarantine_row` the bad rows are
quarantined and the good rows continue, unless more than `max_bad_row_ratio` of the rows
are bad, which rejects the file (`FILE.BAD_ROW_RATIO`). With `reject_file`, any bad row
rejects the file (`FILE.ROW_VIOLATIONS`). Either way every bad row keeps its own reason.

Values are checked and stored trimmed of surrounding whitespace, otherwise as received
(text); silver models type them. `check_contract` catches contract mistakes (a bad regex,
an unknown encoding, a bound or allowed value of the wrong type) when the contract loads,
not when a file arrives.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from dip.fhir import Violation

BOM = "\ufeff"


@dataclass(frozen=True)
class Row:
    row_number: int  # 1-based data row (the header is row 0)
    record: dict[str, str]


@dataclass
class CsvResult:
    file_violations: list[Violation] = field(default_factory=list)
    accepted: Sequence[Row] = field(default_factory=list)
    rejected: list[tuple[Row, Violation]] = field(default_factory=list)
    skipped: Counter[str] = field(default_factory=Counter)

    @property
    def file_rejected(self) -> bool:
        return bool(self.file_violations)

    @property
    def patient_id(self) -> str | None:
        return None


def _parse(value: str, col_type: str) -> Any:
    """The typed value, or raises ValueError."""
    if col_type == "string":
        return value
    if col_type == "integer":
        if not re.fullmatch(r"[+-]?[0-9]+", value):
            raise ValueError(value)
        return int(value)
    if col_type == "decimal":
        try:
            d = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(value) from exc
        if not d.is_finite():
            raise ValueError(value)
        return d
    if col_type == "date":
        # ISO 8601 calendar dates only: one unambiguous format per contract.
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError(value)
        return date.fromisoformat(value)
    if col_type == "boolean":
        if value.lower() not in ("true", "false"):
            raise ValueError(value)
        return value.lower() == "true"
    raise ValueError(f"unknown type {col_type}")


def _bound(raw: Any, col_type: str, today: date) -> Any:
    """A contract `min`/`max` as a value comparable with the column's typed values.
    `today` (date columns) is the UTC date the file was received."""
    if col_type == "date" and raw == "today":
        return today
    if isinstance(raw, bool) or col_type in ("string", "boolean"):
        raise ValueError(f"min/max does not apply to {col_type} columns")
    return _parse(str(raw), col_type)


def _allowed(col: dict[str, Any]) -> list[Any]:
    col_type = col.get("type", "string")
    return [_parse(str(a).lower() if col_type == "boolean" else str(a), col_type)
            for a in col["allowed"]]  # fmt: skip


def check_contract(spec: dict[str, Any]) -> list[str]:
    """Problems with a csv or excel contract that the JSON Schema cannot express."""
    problems = []
    encoding = spec["format"].get("encoding", "utf-8")
    try:
        codecs.lookup(encoding)
    except LookupError:
        problems.append(f"format.encoding: unknown encoding {encoding!r}")
    today = date(2000, 1, 1)
    for col in spec.get("columns", []):
        where, col_type = f"columns.{col['name']}", col.get("type", "string")
        if "pattern" in col:
            try:
                re.compile(col["pattern"])
            except re.error as exc:
                problems.append(f"{where}.pattern: {exc}")
        for key in ("min", "max"):
            if key in col:
                try:
                    _bound(col[key], col_type, today)
                except ValueError:
                    problems.append(f"{where}.{key}: {col[key]!r} is not a valid {col_type} bound")
        if "allowed" in col:
            try:
                _allowed(col)
            except ValueError:
                problems.append(f"{where}.allowed: values must be valid {col_type} values")
    return problems


def _check_value(col: dict[str, Any], value: str, today: date) -> Violation | None:
    name, col_type = col["name"], col.get("type", "string")
    if value == "":
        if col.get("required"):
            return Violation(f"VALUE.REQUIRED:{name}", f"{name} is empty")
        return None
    try:
        typed = _parse(value, col_type)
    except ValueError:
        return Violation(f"VALUE.TYPE:{name}", f"{name} is not a valid {col_type}")
    if "pattern" in col and not re.fullmatch(col["pattern"], value):
        return Violation(f"VALUE.PATTERN:{name}", f"{name} does not match {col['pattern']}")
    if "allowed" in col and typed not in _allowed(col):
        return Violation(f"VALUE.NOT_ALLOWED:{name}", f"{name} is not one of {col['allowed']}")
    if "min" in col and typed < _bound(col["min"], col_type, today):
        return Violation(f"VALUE.OUT_OF_RANGE:{name}", f"{name} is below {col['min']}")
    if "max" in col and typed > _bound(col["max"], col_type, today):
        return Violation(f"VALUE.OUT_OF_RANGE:{name}", f"{name} is above {col['max']}")
    return None


def _header_violations(header: list[str], spec: dict[str, Any]) -> list[Violation]:
    expected = [c["name"] for c in spec["columns"]]
    out = [
        Violation(f"SCHEMA.DUPLICATE_COLUMN:{name}", f"column {name!r} appears {n} times")
        for name, n in sorted(Counter(header).items())
        if n > 1
    ]
    out += [
        Violation(f"SCHEMA.MISSING_COLUMN:{name}", f"column {name!r} is missing")
        for name in expected
        if name not in header
    ]
    if not spec.get("allow_extra_columns", False):
        out += [
            Violation(f"SCHEMA.UNEXPECTED_COLUMN:{name}", f"column {name!r} is not in the contract")
            for name in header
            if name not in expected
        ]
    return out


class _ParseError(Exception):
    pass


class AcceptedRows(Sequence[Row]):
    """19.3: the accepted rows of a file without holding them all. Each iteration reads the
    rows again from the source (for a CSV file, its bytes) and yields those that passed, so
    a million-row file costs no more memory than one row; `len` is counted while checking.
    Indexing walks the rows, which is meant for tests and small files only."""

    def __init__(self, scan: Callable[[], Iterator[Row]], count: int):
        self._scan = scan
        self._count = count

    def __len__(self) -> int:
        return self._count

    def __iter__(self) -> Iterator[Row]:
        return self._scan()

    def __getitem__(self, index):  # type: ignore[override]
        if isinstance(index, slice):
            return list(self)[index]
        if index < 0:
            index += self._count
        for n, row in enumerate(self):
            if n == index:
                return row
        raise IndexError(index)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, (list, tuple, AcceptedRows)):
            return list(self) == list(other)
        return NotImplemented

    def __repr__(self) -> str:
        return f"AcceptedRows({self._count} rows)"


def _check_decodes(data: bytes, encoding: str) -> None:
    """Raises UnicodeDecodeError if the bytes are not valid in the encoding, decoding a
    megabyte at a time instead of holding the whole text."""
    decoder = codecs.getincrementaldecoder(encoding)()
    step = 1 << 20
    for i in range(0, len(data), step):
        decoder.decode(data[i : i + step])
    decoder.decode(b"", final=True)


def _csv_rows(data: bytes, fmt: dict[str, Any], blank: Counter[str] | None = None):
    """The file's non-blank rows (the header first), parsed one at a time from the bytes."""

    def lines() -> Iterator[str]:
        stream = io.TextIOWrapper(io.BytesIO(data), encoding=fmt.get("encoding", "utf-8"),
                                  newline="")  # fmt: skip
        first = True
        for line in stream:
            yield line.removeprefix(BOM) if first else line
            first = False

    reader = csv.reader(lines(), delimiter=fmt.get("delimiter", ","),
                        quotechar=fmt.get("quotechar", '"'), strict=True)  # fmt: skip
    try:
        for values in reader:
            if values:
                yield values
            elif blank is not None:
                blank["blank_line"] += 1
    except csv.Error as exc:
        raise _ParseError(f"line {reader.line_num}: {exc}") from None


def validate_csv(data: bytes, contract: Any, received_at: datetime | None = None) -> CsvResult:
    spec = contract.spec
    fmt = spec["format"]
    today = (received_at or datetime.now(UTC)).astimezone(UTC).date()
    result = CsvResult()
    try:
        _check_decodes(data, fmt.get("encoding", "utf-8"))
    except UnicodeDecodeError as exc:
        result.file_violations.append(
            Violation("FILE.ENCODING", f"not valid {fmt.get('encoding', 'utf-8')}: {exc.reason}")
        )
        return result
    # Only truly blank lines (often a trailing newline) are dropped and counted. A row of
    # empty fields such as ",,,," is data and goes through the checks.
    blank: Counter[str] = Counter(blank_line=0)
    try:
        result = check_rows(lambda: _csv_rows(data, fmt, None), spec, today, result,
                            first_pass=lambda: _csv_rows(data, fmt, blank))  # fmt: skip
    except _ParseError as exc:
        return CsvResult(file_violations=[Violation("FILE.PARSE_ERROR", str(exc))])
    result.skipped.update(blank)
    return result


def _check_row(
    n: int,
    values: list[str],
    header: list[str],
    columns: list[dict[str, Any]],
    today: date,
    row_violations: dict[int, Violation] | None,
) -> tuple[Row, Violation | None]:
    values = [v.strip() for v in values]
    if len(values) != len(header):
        row = Row(n, dict(zip(header, values, strict=False)))
        return row, Violation("ROW.FIELD_COUNT", f"{len(values)} fields, header has {len(header)}")
    row = Row(n, dict(zip(header, values, strict=True)))
    violation = (row_violations or {}).get(n)
    for col in columns if violation is None else ():
        violation = _check_value(col, row.record[col["name"]], today)
        if violation:
            break
    return row, violation


def check_rows(
    rows: list[list[str]] | Callable[[], Iterator[list[str]]],
    spec: dict[str, Any],
    today: date,
    result: CsvResult,
    row_violations: dict[int, Violation] | None = None,
    first_pass: Callable[[], Iterator[list[str]]] | None = None,
) -> CsvResult:
    """Header, row and file checks on rows of text, the first being the header. Shared by
    the CSV and Excel readers, so both give the same reason codes for the same problems.
    `row_violations` are rows (1-based) the reader already found bad, such as Excel error
    cells; they count like any other bad row.

    19.3: `rows` may be a function that reads the rows again on each call (the CSV reader
    passes one), so no pass holds them all: the first pass checks every row and counts the
    unique columns' keys, a second (only when a key repeats) marks the duplicates, and the
    accepted rows are read a last time as they are loaded. Only the rejected rows and the
    keys stay in memory. `first_pass`, if given, is used for the first read (the CSV reader
    counts blank lines there)."""
    scan = rows if callable(rows) else (lambda: iter(rows))
    it = (first_pass or scan)()
    first = next(it, None)
    if first is None:
        result.file_violations.append(Violation("FILE.EMPTY", "no header row"))
        return result

    header = [h.strip() for h in first]
    result.file_violations.extend(_header_violations(header, spec))
    if result.file_violations:
        for _ in it:  # the whole file is still read: a parse error later in it wins
            pass
        return result

    columns = spec["columns"]
    unique = [c["name"] for c in columns if c.get("unique")]
    keys: dict[str, Counter[str]] = {name: Counter() for name in unique}
    rejected: dict[int, tuple[Row, Violation]] = {}
    total = 0
    for n, values in enumerate(it, start=1):
        total = n
        row, violation = _check_row(n, values, header, columns, today, row_violations)
        # Keys are counted over all rows that have a value for the column, so a copy that
        # fails another check still makes the other copy ambiguous.
        for name in unique:
            key = row.record.get(name, "")
            if key:
                keys[name][key] += 1
        if violation is not None:
            rejected[n] = (row, violation)
    repeated = {name: {k for k, c in counts.items() if c > 1} for name, counts in keys.items()}
    del keys

    def clean_rows() -> Iterator[Row]:
        """The rows no check rejected (each has as many fields as the header)."""
        data = scan()
        next(data)  # the header
        for n, values in enumerate(data, start=1):
            if n not in rejected:
                yield Row(n, dict(zip(header, [v.strip() for v in values], strict=True)))

    if any(repeated.values()):
        # Every row sharing a non-empty key is rejected, because the file does not say
        # which one is right; a row already rejected keeps its first reason.
        for row in clean_rows():
            for name in unique:
                if row.record[name] in repeated[name]:
                    rejected[row.row_number] = (
                        row,
                        Violation(f"KEY.DUPLICATE:{name}", f"{name} appears more than once"),
                    )
                    break

    result.rejected = [rejected[n] for n in sorted(rejected)]
    done = frozenset(rejected)

    def accepted_rows() -> Iterator[Row]:
        data = scan()
        next(data)
        for n, values in enumerate(data, start=1):
            if n not in done:
                yield Row(n, dict(zip(header, [v.strip() for v in values], strict=True)))

    result.accepted = AcceptedRows(accepted_rows, total - len(rejected))
    min_rows = spec.get("min_rows", 1)
    max_ratio = float(spec.get("max_bad_row_ratio", 0.0))
    if total < min_rows:
        result.file_violations.append(
            Violation("FILE.TOO_FEW_ROWS", f"{total} data rows, contract requires {min_rows}")
        )
    elif result.rejected and spec["on_row_violation"] == "reject_file":
        first_code = result.rejected[0][1].reason_code
        result.file_violations.append(
            Violation(
                "FILE.ROW_VIOLATIONS",
                f"{len(result.rejected)} of {total} rows failed (first: {first_code})",
            )
        )
    elif total and len(result.rejected) / total > max_ratio:
        result.file_violations.append(
            Violation(
                "FILE.BAD_ROW_RATIO",
                f"{len(result.rejected)} of {total} rows failed, above the contract's"
                f" max_bad_row_ratio of {max_ratio}",
            )
        )
    if result.file_violations:
        # The file is quarantined whole: nothing loads, and the intake records each bad
        # row's reason alongside the file-level one.
        result.accepted = []
    return result
