"""19.3: the bronze load's COPY waits for each chunk to reach Postgres.

Run 47609815194 logged the intake pod at 619 MiB after validating the 1M-member file, then
it was OOMKilled during the load: psycopg's writer flushes only on macOS, so libpq's output
buffer (C memory) grew while Postgres was slower than the rows coming in."""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg.generators
import pytest

from dip import warehouse
from dip.csvfeed import Row
from dip.warehouse import COPY_CHUNK, IntakeRecord, Warehouse, flushing_writer


class FakeConnection:
    def __init__(self):
        self.pgconn = object()
        self.waited = 0
        self.rolled_back = False

    def wait(self, gen):
        self.waited += 1
        return gen

    def rollback(self):
        self.rolled_back = True


class FakeCursor:
    def __init__(self, conn):
        self.connection = conn


def test_every_chunk_is_flushed_and_none_is_larger_than_the_chunk(monkeypatch):
    calls = []
    monkeypatch.setattr(psycopg.generators, "copy_to",
                        lambda pgconn, data, flush: calls.append((len(data), flush)))  # fmt: skip
    conn = FakeConnection()
    writer = flushing_writer(FakeCursor(conn))
    writer.write(b"x" * (COPY_CHUNK * 2 + 10))
    writer.write(b"small")
    assert calls == [(COPY_CHUNK, True), (COPY_CHUNK, True), (10, True), (5, True)]
    assert conn.waited == 4


class _Stop(Exception):
    pass


class RecordingCursor:
    def __init__(self, conn):
        self.connection = conn
        self.writers = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def copy(self, statement, params=None, *, writer=None):
        self.writers.append(writer)
        raise _Stop  # enough: the load's COPY was opened with this writer


class RecordingConnection(FakeConnection):
    def __init__(self):
        super().__init__()
        self.cur = RecordingCursor(self)

    def cursor(self):
        return self.cur


def test_the_bronze_load_uses_the_flushing_writer():
    conn = RecordingConnection()
    now = datetime(2026, 12, 6, tzinfo=UTC)
    intake = IntakeRecord("a" * 64, "healthcare.eligibility", 1, "k", "r", "loaded", 1, 0, 0, now)
    with pytest.raises(_Stop):
        Warehouse(conn).record_outcome(intake, [], [], None, now, csv_rows=[Row(1, {"a": "1"})])
    [writer] = conn.cur.writers
    assert type(writer).__name__ == "FlushingWriter" and writer.write.__qualname__.startswith(
        "flushing_writer"
    )
    assert conn.rolled_back
    assert warehouse.COPY_CHUNK <= 128 * 1024
