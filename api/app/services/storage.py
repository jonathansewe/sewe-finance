"""Where receipt images live: Cloudflare R2 in production, memory locally.

Images never touch the API's disk (free hosts wipe it on every restart, and
SPEC 6.3 says user files don't belong there). R2 speaks the S3 API, so
boto3 talks to it with an R2 endpoint. Keys look like
`receipts/<user_id>/<uuid>.jpg`, so deleting an account removes everything
under one prefix. Images are never public: the app gets a signed URL that
expires after 5 minutes (D-04).

Without R2 credentials (local dev, CI), `MemoryStore` keeps images in the
process and hands out `data:` URLs instead of signed ones.
"""

import base64
import uuid
from functools import lru_cache
from typing import Any, Protocol

from app.config import get_settings

SIGNED_URL_SECONDS = 300


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def signed_url(self, key: str) -> str: ...
    def delete(self, key: str) -> None: ...
    def delete_prefix(self, prefix: str) -> int: ...


def receipt_key(user_id: uuid.UUID) -> str:
    return f"receipts/{user_id}/{uuid.uuid4()}.jpg"


def user_prefix(user_id: uuid.UUID) -> str:
    return f"receipts/{user_id}/"


class MemoryStore:
    """For local dev and tests. Lost on restart, on purpose: it's not storage."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    def get(self, key: str) -> bytes:
        return self.objects[key][0]

    def signed_url(self, key: str) -> str:
        data, content_type = self.objects[key]
        return f"data:{content_type};base64,{base64.b64encode(data).decode()}"

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    def delete_prefix(self, prefix: str) -> int:
        doomed = [k for k in self.objects if k.startswith(prefix)]
        for key in doomed:
            del self.objects[key]
        return len(doomed)


class R2Store:
    def __init__(
        self, account_id: str, access_key: str, secret_key: str, bucket: str, client: Any = None
    ) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client: Any = client or boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="auto",  # what R2 expects
            # R2 only accepts Signature Version 4 (also for signed URLs).
            config=Config(signature_version="s3v4"),
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        body: bytes = self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        return body

    def signed_url(self, key: str) -> str:
        url: str = self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=SIGNED_URL_SECONDS
        )
        return url

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def delete_prefix(self, prefix: str) -> int:
        deleted = 0
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if keys:
                # Up to 1,000 keys per call, which is what one page holds.
                self.client.delete_objects(Bucket=self.bucket, Delete={"Objects": keys})
                deleted += len(keys)
        return deleted


@lru_cache
def _memory_store() -> MemoryStore:
    return MemoryStore()


def get_store() -> ObjectStore:
    s = get_settings()
    if s.r2_account_id and s.r2_access_key_id and s.r2_secret_access_key and s.r2_bucket:
        return R2Store(s.r2_account_id, s.r2_access_key_id, s.r2_secret_access_key, s.r2_bucket)
    return _memory_store()
