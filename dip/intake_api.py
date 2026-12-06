"""Intake API (Stage 2): the `api` channel. Vendors POST a file; it lands in MinIO.

    POST /v1/feeds/{feed}/files?filename=elig_20261022.csv     body: the file's bytes
    Authorization: Bearer <api key>

  202  {"feed", "key", "sha256", "bytes"}: the file is in landing/<feed>/<filename> with
       the metadata dip-channel: api and dip-api-client: <client>. The feed's intake DAG
       validates it like any other landed file (contract, quarantine, bronze).
  401  no key, or a key that matches no client
  403  the client may not send this feed, or the feed's contract does not list `api`
  404  no contract for the feed
  409  landing already holds an unprocessed file of that name
  413  the body is over the size limit (DIP_API_MAX_BYTES, default 20 MB)
  422  a missing or unsafe filename (only letters, digits, `.`, `_` and `-`; no paths)
  429  24.32, with Retry-After: the client sent more than DIP_API_RATE_PER_MIN uploads (60)
       in the last minute; or DIP_API_MAX_INFLIGHT uploads (4) are being received already,
       which bounds the memory they take; or this address had DIP_API_AUTH_FAILS_PER_MIN
       (20) requests refused with 401 in the last minute (dip/ratelimit.py); or (16.1)
       DIP_API_MAX_BACKLOG files (50) of this feed are already waiting in landing

  GET /healthz   200 {"status": "ok"}
  GET /metrics   counts only (no feed or client names): refused uploads by reason, (16.4)
                 every other request by status class (the availability SLO, docs/slos.md),
                 and the landing backlog

Clients and their keys: DIP_API_CLIENTS is JSON, `{"<client>": {"sha256": "<hex sha256
of the key>", "feeds": ["healthcare.*"]}}`. Only hashes are stored; the API compares in
constant time. Terraform generates one key per pack and writes the hashes to a Secret.
A client may send the feeds matching its patterns (shell-style, `fnmatch`).
"""

from __future__ import annotations

import fnmatch
import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from dip import BUCKET_LANDING, CHANNEL_KEY
from dip.contracts import Contract
from dip.ratelimit import FailedAuthLimit, Window
from dip.storage import ObjectStore

SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,199}$")
DEFAULT_MAX_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True)
class Client:
    name: str
    key_sha256: str
    feeds: tuple[str, ...]

    def may_send(self, feed: str) -> bool:
        return any(fnmatch.fnmatchcase(feed, p) for p in self.feeds)


def load_clients(raw: str) -> list[Client]:
    return [
        Client(name, spec["sha256"].lower(), tuple(spec["feeds"]))
        for name, spec in sorted(json.loads(raw).items())
    ]


def _client_for(clients: list[Client], authorization: str | None) -> Client | None:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    digest = hashlib.sha256(authorization[len("Bearer ") :].strip().encode()).hexdigest()
    found = None
    for c in clients:  # compare against every client, so timing says nothing
        if hmac.compare_digest(digest, c.key_sha256):
            found = c
    return found


class RequestCounter:
    """16.4: ASGI middleware counting answered requests by status class (2xx, 3xx, 4xx, 5xx)
    for the intake API's availability SLO: good = not 5xx. Outermost, so it also counts the
    429s FailedAuthLimit answers itself. `/healthz` and `/metrics` are left out: the probes
    and the scrapes (thousands a day) would drown the vendors' requests. A request that
    raised before it was answered, or got no answer, counts as 5xx (Starlette answers 500)."""

    EXEMPT = ("/healthz", "/metrics")

    def __init__(self, app: Any, counts: dict[str, int]):
        self.app = app
        self.counts = counts

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope.get("path") in self.EXEMPT:
            await self.app(scope, receive, send)
            return
        status = {"code": 0}

        async def watching_send(message: dict) -> None:
            if message["type"] == "http.response.start":
                status["code"] = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, watching_send)
        finally:
            code = status["code"]
            cls = f"{code // 100}xx" if 200 <= code < 600 else "5xx"
            self.counts[cls] = self.counts.get(cls, 0) + 1


def create_app(
    store: ObjectStore,
    contracts: dict[str, Contract],
    clients: list[Client],
    max_bytes: int = DEFAULT_MAX_BYTES,
    rate_per_minute: int = 60,
    max_inflight: int = 4,
    auth_fails_per_minute: int = 20,
    max_backlog: int = 50,
    webhook_keys: dict[str, str] | None = None,
) -> FastAPI:
    # 24.34: no /docs, /redoc or /openapi.json: they answer without a key and list every
    # route and parameter to anyone who can reach the Service.
    app = FastAPI(title="dip intake API", version="1", docs_url=None, redoc_url=None,
                  openapi_url=None)  # fmt: skip
    # 24.18: refused requests, by why, for Prometheus (the IntakeApiAuthFailures alert).
    # In this process only: a restart starts them at zero, which increase() handles.
    refused = {
        "unauthorized": 0,
        "forbidden": 0,
        "rate_limited": 0,
        "busy": 0,
        "backlog": 0,
        "webhook_refused": 0,
    }
    app.add_middleware(FailedAuthLimit, limit=auth_fails_per_minute)
    # 16.4: added last, so it is the outermost and sees FailedAuthLimit's own answers too.
    requests = {"2xx": 0, "3xx": 0, "4xx": 0, "5xx": 0}
    app.add_middleware(RequestCounter, counts=requests)
    per_client = Window(rate_per_minute, 60.0)
    inflight = {"n": 0}

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        """Counts only, no feed or client names: safe without a key, like /healthz."""
        lines = [
            "# HELP dip_intake_api_refused_total Upload requests refused, by reason.",
            "# TYPE dip_intake_api_refused_total counter",
        ]
        lines += [f'dip_intake_api_refused_total{{reason="{k}"}} {v}' for k, v in refused.items()]
        lines += [
            "# HELP dip_intake_api_requests_total Requests answered, by status class"
            " (not /healthz or /metrics).",
            "# TYPE dip_intake_api_requests_total counter",
        ]
        lines += [f'dip_intake_api_requests_total{{code="{k}"}} {v}' for k, v in requests.items()]
        # 16.1: files waiting in landing, all feeds together (no feed names here). Left out
        # when MinIO cannot be listed, so a gap is not read as an empty queue.
        try:
            # Keys under `_` (onboarding samples) wait for no intake DAG.
            waiting = sum(1 for k in store.list(BUCKET_LANDING, "") if not k.startswith("_"))
        except Exception:  # any storage error: no reading this scrape
            waiting = None
        if waiting is not None:
            lines += [
                "# HELP dip_intake_backlog_files Files in landing waiting for their intake DAG.",
                "# TYPE dip_intake_backlog_files gauge",
                f"dip_intake_backlog_files {waiting}",
            ]
        return "\n".join(lines) + "\n"

    @app.post("/v1/feeds/{feed}/files", status_code=202)
    async def upload(
        feed: str,
        request: Request,
        filename: str = "",
        authorization: str | None = Header(default=None),
    ) -> Any:
        client = _client_for(clients, authorization)
        if client is None:
            refused["unauthorized"] += 1
            raise HTTPException(401, "missing or unknown API key", {"WWW-Authenticate": "Bearer"})
        # Authorization first: a client learns nothing about feeds outside its own patterns.
        if not client.may_send(feed):
            refused["forbidden"] += 1
            raise HTTPException(403, f"client {client.name!r} may not send {feed!r}")
        contract = contracts.get(feed)
        if contract is None:
            raise HTTPException(404, f"no contract for feed {feed!r}")
        if "api" not in contract.spec["source"]["channels"]:
            raise HTTPException(403, f"feed {feed!r} does not accept the api channel")
        if not SAFE_NAME.match(filename) or ".." in filename:
            raise HTTPException(422, "filename: letters, digits, '.', '_' and '-' only")
        # Counted only for an upload that would otherwise be taken (a typo does not use it up).
        if not per_client.hit(client.name):
            refused["rate_limited"] += 1
            wait = str(per_client.retry_after(client.name) or 60)
            raise HTTPException(
                429, f"over {rate_per_minute} uploads a minute", {"Retry-After": wait}
            )
        # 16.1: backpressure. A feed whose intake is behind takes no more until it catches up
        # (after the rate check: a client over its rate costs no MinIO listing).
        if len(store.list(BUCKET_LANDING, f"{feed}/")) >= max_backlog:
            refused["backlog"] += 1
            raise HTTPException(429, f"{max_backlog} files of {feed!r} are waiting to be"
                                " processed; send it later", {"Retry-After": "60"})  # fmt: skip
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > max_bytes:
            raise HTTPException(413, f"over the {max_bytes}-byte limit")
        # 24.32: each upload is held in memory until it is stored, so only so many at once.
        if inflight["n"] >= max_inflight:
            refused["busy"] += 1
            raise HTTPException(429, "too many uploads in progress; send it again shortly",
                                {"Retry-After": "5"})  # fmt: skip
        inflight["n"] += 1
        try:  # the slot is held until the file is stored, while its bytes are in memory
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > max_bytes:
                    raise HTTPException(413, f"over the {max_bytes}-byte limit")
            data = bytes(body)
            del body
            key = f"{feed}/{filename}"
            try:
                # Conditional: two uploads of one name at once cannot overwrite each other.
                store.put(BUCKET_LANDING, key, data, if_absent=True,
                          metadata={CHANNEL_KEY: "api", "dip-api-client": client.name})  # fmt: skip
            except FileExistsError:
                raise HTTPException(
                    409, f"{key} is waiting to be processed; send it later"
                ) from None
            return JSONResponse(
                {
                    "feed": feed,
                    "key": key,
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "bytes": len(data),
                },
                status_code=202,
            )
        finally:
            inflight["n"] -= 1

    # 16.2: a signed "file ready" call (dip/webhooks.py). Every call is written down in MinIO,
    # accepted or refused; sftp_sync audits it into ops.audit_log and triggers the feed.
    @app.post("/v1/feeds/{feed}/ready", status_code=202)
    async def file_ready(
        feed: str,
        request: Request,
        authorization: str | None = Header(default=None),
        x_dip_timestamp: str | None = Header(default=None),
        x_dip_signature: str | None = Header(default=None),
    ) -> Any:
        from dip import webhooks

        client = _client_for(clients, authorization)
        if client is None:
            refused["unauthorized"] += 1
            raise HTTPException(401, "missing or unknown API key", {"WWW-Authenticate": "Bearer"})
        if not client.may_send(feed):
            refused["forbidden"] += 1
            raise HTTPException(403, f"client {client.name!r} may not send {feed!r}")
        if feed not in contracts:
            raise HTTPException(404, f"no contract for feed {feed!r}")
        # The client's upload rate (24.32) counts these too: each call writes an object.
        if not per_client.hit(client.name):
            refused["rate_limited"] += 1
            wait = str(per_client.retry_after(client.name) or 60)
            raise HTTPException(
                429, f"over {rate_per_minute} calls a minute", {"Retry-After": wait}
            )
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > webhooks.MAX_BODY:
            raise HTTPException(413, f"over the {webhooks.MAX_BODY}-byte limit")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > webhooks.MAX_BODY:
                raise HTTPException(413, f"over the {webhooks.MAX_BODY}-byte limit")
        raw = bytes(body)
        now = webhooks.now_utc()
        filename = None
        reason, status = None, 401
        try:
            filename = json.loads(raw).get("filename")
        except (ValueError, AttributeError):
            reason, status = 'the body must be JSON: {"filename": "<a file name>"}', 422
        if not reason and (not isinstance(filename, str) or not SAFE_NAME.match(filename)
                           or ".." in filename):  # fmt: skip
            reason, status = "filename: letters, digits, '.', '_' and '-' only", 422
        if not reason:
            reason = webhooks.check((webhook_keys or {}).get(client.name), x_dip_timestamp,
                                    x_dip_signature, feed, raw, now.timestamp())  # fmt: skip
        if not reason:
            try:  # the replay guard: the same signed call again finds it taken
                store.put(BUCKET_LANDING, webhooks.seen_key(x_dip_timestamp, x_dip_signature),
                          b"", if_absent=True)  # fmt: skip
            except FileExistsError:
                reason, status = "this signed call was already received (a replay)", 409
        accepted = reason is None
        key = webhooks.event_key(feed, accepted, now, x_dip_signature or "")
        store.put(BUCKET_LANDING, key, webhooks.event(client.name, feed, filename, reason, now))
        if accepted:
            return JSONResponse({"feed": feed, "filename": filename, "accepted": True},
                                status_code=202)  # fmt: skip
        refused["webhook_refused"] += 1
        raise HTTPException(status, reason)

    return app


def app_from_env() -> FastAPI:  # pragma: no cover - wiring for the container
    import boto3

    from dip.contracts import load_contracts
    from dip.storage import S3Store

    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["DIP_MINIO_URL"],
        aws_access_key_id=os.environ["DIP_MINIO_USER"],
        aws_secret_access_key=os.environ["DIP_MINIO_PASSWORD"],
        region_name="us-east-1",
    )
    return create_app(
        S3Store(s3),
        load_contracts(),
        load_clients(os.environ["DIP_API_CLIENTS"]),
        int(os.environ.get("DIP_API_MAX_BYTES", DEFAULT_MAX_BYTES)),
        rate_per_minute=int(os.environ.get("DIP_API_RATE_PER_MIN", "60")),
        max_inflight=int(os.environ.get("DIP_API_MAX_INFLIGHT", "4")),
        auth_fails_per_minute=int(os.environ.get("DIP_API_AUTH_FAILS_PER_MIN", "20")),
        max_backlog=int(os.environ.get("DIP_API_MAX_BACKLOG", "50")),
        webhook_keys=json.loads(os.environ.get("DIP_WEBHOOK_KEYS") or "{}"),
    )
