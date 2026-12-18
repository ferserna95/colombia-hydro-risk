"""Where raw files land: local disk for development, a Unity Catalog volume in production.

Every key is relative, e.g. ``xm/PorcVoluUtilDiar/Embalse/2024/2024-01.json``.
Writing the same key again overwrites it, so a rerun of any window is safe.
"""

from __future__ import annotations

import os
import urllib.parse
from pathlib import Path
from typing import Any, Protocol

from hydro_ingest import http


class Sink(Protocol):
    def put(self, key: str, data: bytes) -> str: ...

    def exists(self, key: str) -> bool: ...


class LocalSink:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def put(self, key: str, data: bytes) -> str:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)  # atomic: a crash never leaves a half-written file
        return str(path)

    def exists(self, key: str) -> bool:
        return (self.root / key).exists()


class VolumeSink:
    """Upload to a Unity Catalog volume through the Databricks Files API.

    ``volume_path`` looks like ``/Volumes/<catalog>/<schema>/<volume>``.
    Host and token come from DATABRICKS_HOST and DATABRICKS_TOKEN.
    """

    def __init__(self, volume_path: str, host: str | None = None, token: str | None = None, **http_kwargs) -> None:
        self.volume_path = volume_path.rstrip("/")
        self.host = (host or os.environ["DATABRICKS_HOST"]).rstrip("/")
        self._token = token or os.environ["DATABRICKS_TOKEN"]
        self._http = http_kwargs

    def _url(self, key: str) -> str:
        path = urllib.parse.quote(f"{self.volume_path}/{key}")
        return f"{self.host}/api/2.0/fs/files{path}"

    def put(self, key: str, data: bytes) -> str:
        http.request(
            "PUT",
            self._url(key) + "?overwrite=true",
            body=data,
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/octet-stream"},
            **self._http,
        )
        return f"{self.volume_path}/{key}"

    def exists(self, key: str) -> bool:
        try:
            http.request("HEAD", self._url(key), headers={"Authorization": f"Bearer {self._token}"}, **self._http)
            return True
        except http.HttpError as exc:
            if "HTTP 404" in str(exc):
                return False
            raise


class S3Sink:
    """Write to an S3 bucket under an optional prefix. Uses boto3, which the Lambda runtime provides.

    ``client`` can be injected for tests; otherwise a default boto3 client is created on first use.
    """

    def __init__(self, bucket: str, prefix: str = "", client: Any = None) -> None:
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("s3")
        return self._client

    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}" if self.prefix else key

    def put(self, key: str, data: bytes) -> str:
        content_type = "application/json" if key.endswith(".json") else "application/octet-stream"
        self.client.put_object(Bucket=self.bucket, Key=self._key(key), Body=data, ContentType=content_type)
        return f"s3://{self.bucket}/{self._key(key)}"

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            return True
        except Exception as exc:  # botocore ClientError; avoid importing botocore at module level
            status = getattr(exc, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status == 404:
                return False
            raise


class TeeSink:
    """Write every file to several sinks (e.g. S3 archive and Databricks volume).

    A key exists only if it exists in every sink, so ``--skip-existing`` refills whichever sink is behind.
    """

    def __init__(self, *sinks: Sink) -> None:
        if not sinks:
            raise ValueError("TeeSink needs at least one sink")
        self.sinks = sinks

    def put(self, key: str, data: bytes) -> str:
        return ", ".join(sink.put(key, data) for sink in self.sinks)

    def exists(self, key: str) -> bool:
        return all(sink.exists(key) for sink in self.sinks)


def from_uri(uri: str) -> Sink:
    """``/Volumes/...`` writes to a Databricks volume, ``s3://bucket/prefix`` to S3; anything else is a local folder."""
    if uri.startswith("/Volumes/"):
        # On Databricks compute the volume is mounted as a folder: no host or token needed.
        return LocalSink(uri) if Path(uri).is_dir() else VolumeSink(uri)
    if uri.startswith("s3://"):
        bucket, _, prefix = uri.removeprefix("s3://").partition("/")
        return S3Sink(bucket, prefix)
    return LocalSink(uri)
