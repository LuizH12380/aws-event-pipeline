"""Dublê em memória do cliente S3 com só as operações usadas pelo handler."""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from typing import Any

from botocore.exceptions import ClientError


def _not_found(operation: str) -> ClientError:
    return ClientError({"Error": {"Code": "404", "Message": "Not Found"}}, operation)


@dataclass
class StoredObject:
    body: bytes
    metadata: dict[str, str] = field(default_factory=dict)
    content_type: str = "binary/octet-stream"

    @property
    def etag(self) -> str:
        return hashlib.md5(self.body).hexdigest()  # noqa: S324 - igual ao ETag do S3


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], StoredObject] = {}
        self.puts: list[tuple[str, str]] = []
        self.gets: list[tuple[str, str]] = []

    # utilitários de teste
    def add(self, bucket: str, key: str, body: str | bytes) -> str:
        data = body.encode() if isinstance(body, str) else body
        self.objects[(bucket, key)] = StoredObject(body=data)
        return self.objects[(bucket, key)].etag

    def json(self, bucket: str, key: str) -> Any:
        import json

        return json.loads(self.objects[(bucket, key)].body)

    # API boto3
    def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        self.gets.append((Bucket, Key))
        obj = self.objects.get((Bucket, Key))
        if obj is None:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "x"}}, "GetObject")
        return {"Body": io.BytesIO(obj.body), "ETag": f'"{obj.etag}"'}

    def head_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        obj = self.objects.get((Bucket, Key))
        if obj is None:
            raise _not_found("HeadObject")
        return {"ETag": f'"{obj.etag}"', "Metadata": dict(obj.metadata)}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs: Any) -> dict[str, Any]:  # noqa: N803
        self.puts.append((Bucket, Key))
        self.objects[(Bucket, Key)] = StoredObject(
            body=Body if isinstance(Body, bytes) else Body.encode(),
            metadata=kwargs.get("Metadata", {}),
            content_type=kwargs.get("ContentType", "binary/octet-stream"),
        )
        return {}

    def delete_object(self, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        self.objects.pop((Bucket, Key), None)
        return {}
