"""Configurable storage abstraction for uploaded source documents.

The default implementation is local-disk storage, suitable for development.
Production deployments can provide an S3-compatible backend by implementing the
same interface and selecting it via the ``STORAGE_BACKEND`` setting.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol


class StorageBackend(Protocol):
    def save(self, key: str, content: bytes) -> str: ...

    def read(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...

    def exists(self, key: str) -> bool: ...


class LocalStorage:
    def __init__(self, root: str | None = None) -> None:
        self.root = Path(root or os.getenv("UPLOAD_DIR", "./uploads")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe(self, key: str) -> Path:
        # Prevent path traversal: only allow a single filename component.
        if not key or "/" in key or "\\" in key or ".." in key:
            raise ValueError("Invalid storage key.")
        path = (self.root / key).resolve()
        if not str(path).startswith(str(self.root)):
            raise ValueError("Path traversal detected.")
        return path

    def save(self, key: str, content: bytes) -> str:
        path = self._safe(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return key

    def read(self, key: str) -> bytes:
        path = self._safe(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        return path.read_bytes()

    def delete(self, key: str) -> None:
        path = self._safe(key)
        path.unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        try:
            return self._safe(key).is_file()
        except ValueError:
            return False


class S3Storage:
    """S3-compatible storage backend (optional, requires boto3)."""

    def __init__(self) -> None:
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("boto3 is required for S3 storage backend.") from exc
        bucket = os.getenv("S3_BUCKET", "").strip()
        if not bucket:
            raise RuntimeError("S3_BUCKET must be set for S3 storage backend.")
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=os.getenv("S3_ENDPOINT_URL"),
            aws_access_key_id=os.getenv("S3_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("S3_SECRET_ACCESS_KEY"),
            region_name=os.getenv("S3_REGION", "us-east-1"),
        )

    def _safe(self, key: str) -> str:
        if not key or "/" in key or "\\" in key or ".." in key:
            raise ValueError("Invalid storage key.")
        return key

    def save(self, key: str, content: bytes) -> str:
        safe = self._safe(key)
        self.client.put_object(Bucket=self.bucket, Key=safe, Body=content, ACL="private")
        return safe

    def read(self, key: str) -> bytes:
        safe = self._safe(key)
        resp = self.client.get_object(Bucket=self.bucket, Key=safe)
        return resp["Body"].read()

    def delete(self, key: str) -> None:
        safe = self._safe(key)
        self.client.delete_object(Bucket=self.bucket, Key=safe)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._safe(key))
            return True
        except Exception as exc:
            response = getattr(exc, "response", None)
            if not isinstance(response, dict):
                raise
            error = response.get("Error")
            code = error.get("Code") if isinstance(error, dict) else None
            metadata = response.get("ResponseMetadata")
            status = metadata.get("HTTPStatusCode") if isinstance(metadata, dict) else None
            if code in {"404", "NoSuchKey", "NotFound"} or status == 404:
                return False
            raise


def get_storage() -> StorageBackend:
    backend = os.getenv("STORAGE_BACKEND", "local").lower()
    if backend == "s3":
        return S3Storage()
    if backend == "local":
        return LocalStorage()
    raise ValueError(f"Unsupported storage backend: {backend}")
