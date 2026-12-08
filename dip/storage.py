"""Object storage: MinIO/S3 in the cluster, a local directory for tests and laptops.

Objects can carry a few string metadata entries (S3 user metadata). The intake channels
use one: `dip-channel` says how a landed file arrived (`sftp`, `api`; none means it was put
into MinIO directly).

`modified` is when the object was last written (S3's LastModified): for a landed file, when
it landed (16.4, the landing-to-gold SLO in docs/slos.md)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol


class ObjectStore(Protocol):
    def get(self, bucket: str, key: str) -> bytes: ...
    def size(self, bucket: str, key: str) -> int: ...
    def put(
        self,
        bucket: str,
        key: str,
        data: bytes,
        metadata: dict[str, str] | None = None,
        if_absent: bool = False,
    ) -> None: ...
    def metadata(self, bucket: str, key: str) -> dict[str, str]: ...
    def modified(self, bucket: str, key: str) -> datetime: ...
    def exists(self, bucket: str, key: str) -> bool: ...
    def list(self, bucket: str, prefix: str = "") -> list[str]: ...
    def delete(self, bucket: str, key: str) -> None: ...


class LocalStore:
    """Buckets are subdirectories of `root`; keys are relative paths with `/`. Metadata
    lives beside the buckets, in `root/.meta/<bucket>/<key>.json`, so listings never see it."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, bucket: str, key: str) -> Path:
        p = (self.root / bucket / key).resolve()
        if not p.is_relative_to((self.root / bucket).resolve()):
            raise ValueError(f"key escapes bucket: {key!r}")
        return p

    def get(self, bucket: str, key: str) -> bytes:
        return self._path(bucket, key).read_bytes()

    def size(self, bucket: str, key: str) -> int:
        return self._path(bucket, key).stat().st_size

    def _meta_path(self, bucket: str, key: str) -> Path:
        self._path(bucket, key)  # the same escape check
        return self.root / ".meta" / bucket / f"{key}.json"

    def put(
        self,
        bucket: str,
        key: str,
        data: bytes,
        metadata: dict[str, str] | None = None,
        if_absent: bool = False,
    ) -> None:
        """With if_absent, raise FileExistsError instead of replacing an object."""
        p = self._path(bucket, key)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("xb" if if_absent else "wb") as f:
            f.write(data)
        m = self._meta_path(bucket, key)
        if metadata:
            m.parent.mkdir(parents=True, exist_ok=True)
            m.write_text(json.dumps(metadata, sort_keys=True), encoding="utf-8")
        else:
            m.unlink(missing_ok=True)

    def metadata(self, bucket: str, key: str) -> dict[str, str]:
        m = self._meta_path(bucket, key)
        return json.loads(m.read_text(encoding="utf-8")) if m.is_file() else {}

    def modified(self, bucket: str, key: str) -> datetime:
        return datetime.fromtimestamp(self._path(bucket, key).stat().st_mtime, UTC)

    def exists(self, bucket: str, key: str) -> bool:
        return self._path(bucket, key).is_file()

    def list(self, bucket: str, prefix: str = "") -> list[str]:
        base = self.root / bucket
        if not base.is_dir():
            return []
        keys = (p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())
        return sorted(k for k in keys if k.startswith(prefix))

    def delete(self, bucket: str, key: str) -> None:
        self._path(bucket, key).unlink(missing_ok=True)
        self._meta_path(bucket, key).unlink(missing_ok=True)


class S3Store:
    """Wraps a boto3 S3 client (in Airflow: `S3Hook(aws_conn_id="minio").get_conn()`)."""

    def __init__(self, client: Any):
        self.client = client

    def get(self, bucket: str, key: str) -> bytes:
        return self.client.get_object(Bucket=bucket, Key=key)["Body"].read()

    def size(self, bucket: str, key: str) -> int:
        return int(self.client.head_object(Bucket=bucket, Key=key)["ContentLength"])

    def put(
        self,
        bucket: str,
        key: str,
        data: bytes,
        metadata: dict[str, str] | None = None,
        if_absent: bool = False,
    ) -> None:
        """With if_absent, a conditional write (If-None-Match: *): FileExistsError if the
        object exists, decided by the store, so two writers cannot both succeed."""
        extra = {"IfNoneMatch": "*"} if if_absent else {}
        try:
            self.client.put_object(Bucket=bucket, Key=key, Body=data, Metadata=metadata or {},
                                   **extra)  # fmt: skip
        except Exception as exc:
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if if_absent and code in ("PreconditionFailed", "412"):
                raise FileExistsError(f"{bucket}/{key}") from exc
            raise

    def metadata(self, bucket: str, key: str) -> dict[str, str]:
        return dict(self.client.head_object(Bucket=bucket, Key=key).get("Metadata", {}))

    def modified(self, bucket: str, key: str) -> datetime:
        """LastModified from a HEAD (boto3 returns it timezone-aware, in UTC)."""
        t = self.client.head_object(Bucket=bucket, Key=key)["LastModified"]
        return t if t.tzinfo else t.replace(tzinfo=UTC)

    def exists(self, bucket: str, key: str) -> bool:
        resp = self.client.list_objects_v2(Bucket=bucket, Prefix=key, MaxKeys=1)
        return any(o["Key"] == key for o in resp.get("Contents", []))

    def list(self, bucket: str, prefix: str = "") -> list[str]:
        keys: list[str] = []
        for page in self.client.get_paginator("list_objects_v2").paginate(
            Bucket=bucket, Prefix=prefix
        ):
            keys.extend(o["Key"] for o in page.get("Contents", []))
        return sorted(keys)

    def delete(self, bucket: str, key: str) -> None:
        self.client.delete_object(Bucket=bucket, Key=key)
