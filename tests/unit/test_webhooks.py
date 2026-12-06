"""16.2: signed "file ready" webhooks. A good call is accepted once; a bad key, a bad or old
signature, a replay and a bad body are refused; every call is written down, and sftp_sync's
audit turns each into one ops.audit_log row and names the feeds to trigger."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from dip import BUCKET_LANDING, webhooks
from dip.contracts import load_contracts
from dip.intake_api import create_app, load_clients
from dip.storage import LocalStore

KEY = "test-api-key-not-a-secret"
HOOK = "test-webhook-key-not-a-secret"  # gitleaks:allow
FEED = "healthcare.eligibility"


def _app(tmp: Path) -> tuple[TestClient, LocalStore]:
    spec = {"sha256": hashlib.sha256(KEY.encode()).hexdigest(), "feeds": ["healthcare.*"]}
    store = LocalStore(tmp)
    app = create_app(store, load_contracts(), load_clients(json.dumps({"vendor": spec})),
                     webhook_keys={"vendor": HOOK}, auth_fails_per_minute=10_000)  # fmt: skip
    return TestClient(app), store


def _post(c: TestClient, body: bytes, ts: str | None = None, sig: str | None = None,
          key: str = HOOK, feed: str = FEED):  # fmt: skip
    ts = ts or str(int(time.time()))
    sig = sig or webhooks.sign(key, ts, feed, body)
    return c.post(f"/v1/feeds/{feed}/ready", content=body,
                  headers={"Authorization": f"Bearer {KEY}", "X-DIP-Timestamp": ts,
                           "X-DIP-Signature": sig})  # fmt: skip


def _events(store: LocalStore) -> list[dict]:
    return [json.loads(store.get(BUCKET_LANDING, k))
            for k in sorted(store.list(BUCKET_LANDING, webhooks.PREFIX))
            if not k.startswith(webhooks.SEEN)]  # fmt: skip


BODY = json.dumps({"filename": "elig_20261203.csv"}).encode()


def test_a_signed_call_is_accepted_once_and_a_replay_refused(tmp_path):
    c, store = _app(tmp_path)
    ts = str(int(time.time()))
    assert _post(c, BODY, ts).status_code == 202
    again = _post(c, BODY, ts)
    assert again.status_code == 409 and "replay" in again.json()["detail"]
    decisions = sorted(e["decision"] for e in _events(store))
    assert decisions == ["allowed", "denied"]


def test_a_wrong_key_an_old_timestamp_and_a_bad_header_are_refused(tmp_path):
    c, store = _app(tmp_path)
    assert _post(c, BODY, key="another-key").status_code == 401
    assert _post(c, BODY, ts=str(int(time.time()) - 600)).status_code == 401
    assert _post(c, BODY, sig="md5=abc").status_code == 401
    assert all(e["decision"] == "denied" for e in _events(store)) and len(_events(store)) == 3


def test_a_bad_body_is_refused_and_written_down(tmp_path):
    c, store = _app(tmp_path)
    assert _post(c, b"not json").status_code == 422
    assert _post(c, json.dumps({"filename": "../etc"}).encode()).status_code == 422
    assert [e["decision"] for e in _events(store)] == ["denied", "denied"]


def test_no_key_and_no_secret_is_ever_written_down(tmp_path):
    c, store = _app(tmp_path)
    _post(c, BODY)
    _post(c, BODY, key="another-key")
    for k in store.list(BUCKET_LANDING, webhooks.PREFIX):
        text = store.get(BUCKET_LANDING, k).decode()
        assert KEY not in text and HOOK not in text and "sha256=" not in text


class _Conn:
    def __init__(self) -> None:
        self.rows: list[tuple] = []

    def cursor(self):
        conn = self

        class Cur:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, sql, params):
                assert sql.startswith("insert into ops.audit_log")
                conn.rows.append(params)

        return Cur()

    def commit(self) -> None:
        pass


def test_the_audit_writes_one_row_per_call_and_names_accepted_feeds(tmp_path):
    c, store = _app(tmp_path)
    _post(c, BODY)
    _post(c, BODY, key="another-key")
    store.put(BUCKET_LANDING, f"{webhooks.PREFIX}refused/x/garbled.json", b"{not json")
    conn = _Conn()
    assert webhooks.audit_events(store, conn) == [FEED]
    assert sorted((p[0], p[1], p[3]) for p in conn.rows) == [
        ("vendor:unknown", webhooks.TOOL, "denied"),
        ("vendor:vendor", webhooks.TOOL, "allowed"),
        ("vendor:vendor", webhooks.TOOL, "denied"),
    ]
    # audited, so removed; only the replay guard stays, while its timestamp is in the window
    assert all(k.startswith(webhooks.SEEN) for k in store.list(BUCKET_LANDING, webhooks.PREFIX))
    webhooks.audit_events(store, conn, now=time.time() + 3 * webhooks.WINDOW_SECONDS)
    assert store.list(BUCKET_LANDING, webhooks.PREFIX) == []


def test_a_replay_after_the_audit_is_still_refused(tmp_path):
    c, store = _app(tmp_path)
    ts = str(int(time.time()))
    assert _post(c, BODY, ts).status_code == 202
    webhooks.audit_events(store, _Conn())  # sftp_sync ran in between
    assert _post(c, BODY, ts).status_code == 409


def test_the_signature_covers_the_feed(tmp_path):
    c, _ = _app(tmp_path)
    ts = str(int(time.time()))
    signed_for_claims = webhooks.sign(HOOK, ts, "healthcare.claims", BODY)
    assert _post(c, BODY, ts, sig=signed_for_claims).status_code == 401


def test_an_oversized_body_is_413_and_a_strange_timestamp_401(tmp_path):
    c, _ = _app(tmp_path)
    assert _post(c, json.dumps({"filename": "x" * 5000}).encode()).status_code == 413
    # "²".isdigit() is true; the check takes ASCII digits only (no HTTP client sends it)
    reason = webhooks.check(HOOK, "²", "sha256=" + "0" * 64, FEED, BODY, time.time())
    assert reason == "X-DIP-Timestamp must be unix seconds"


def test_the_agent_denial_metric_leaves_vendors_out():
    src = (Path(__file__).resolve().parents[2] / "dip" / "metrics.py").read_text("utf-8")
    assert "principal not like 'vendor:%'" in src
