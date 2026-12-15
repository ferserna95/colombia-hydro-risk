"""Where raw files land: local disk for development, a Unity Catalog volume in production.

Every key is relative, e.g. ``xm/PorcVoluUtilDiar/Embalse/2024-01-01_2024-01-31.json``.
Writing the same key again overwrites it, so a rerun of any window is safe.
"""

from __future__ import annotations

import os
import urllib.parse
from pathlib import Path
from typing import Protocol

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


def from_uri(uri: str) -> Sink:
    """``/Volumes/...`` uploads to Databricks; anything else is a local folder."""
    return VolumeSink(uri) if uri.startswith("/Volumes/") else LocalSink(uri)
