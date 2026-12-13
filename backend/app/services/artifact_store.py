"""Artifact management: uploads, intermediate artifacts, outputs and audit records.

Local disk for development, S3 for deployed environments. Keys are always
`sessions/<session_id>/...` so retention and access policies can be applied per session.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol


class ArtifactStore(Protocol):
    def put_bytes(self, key: str, data: bytes) -> str: ...
    def get_bytes(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...

    def put_json(self, key: str, obj: Any) -> str: ...
    def get_json(self, key: str) -> Any: ...


class _JsonMixin:
    def put_json(self, key: str, obj: Any) -> str:
        return self.put_bytes(key, json.dumps(obj, indent=2, default=str).encode())  # type: ignore[attr-defined]

    def get_json(self, key: str) -> Any:
        return json.loads(self.get_bytes(key))  # type: ignore[attr-defined]


class LocalArtifactStore(_JsonMixin):
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir.resolve()

    def _path(self, key: str) -> Path:
        path = (self.base_dir / key).resolve()
        if self.base_dir not in path.parents:
            raise ValueError(f"artifact key escapes store root: {key!r}")
        return path

    def put_bytes(self, key: str, data: bytes) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class S3ArtifactStore(_JsonMixin):
    def __init__(self, bucket: str, prefix: str, region: str):
        import boto3

        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.s3 = boto3.client("s3", region_name=region)

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put_bytes(self, key: str, data: bytes) -> str:
        self.s3.put_object(
            Bucket=self.bucket, Key=self._key(key), Body=data, ServerSideEncryption="aws:kms"
        )
        return key

    def get_bytes(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=self._key(key))["Body"].read()

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.s3.head_object(Bucket=self.bucket, Key=self._key(key))
            return True
        except ClientError:
            return False
