"""HTTP client shared by every extractor: JSON in, JSON out, retries with backoff."""

from __future__ import annotations

import http.client
import json
import logging
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

LOG = logging.getLogger(__name__)
USER_AGENT = "colombia-hydro-risk/0.1 (+https://github.com/ferserna95/colombia-hydro-risk)"

# Signature every extractor depends on, so tests can pass a fake.
Transport = Callable[[str, str, bytes | None, dict[str, str]], bytes]


def ssl_context() -> ssl.SSLContext:
    """TLS with certificate checks always on; uses the OS store when truststore is installed."""
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        return ssl.create_default_context()


def urllib_transport(method: str, url: str, body: bytes | None, headers: dict[str, str], timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, data=body, method=method, headers={"User-Agent": USER_AGENT, **headers})
    with urllib.request.urlopen(req, timeout=timeout, context=ssl_context()) as resp:
        return resp.read()


class HttpError(RuntimeError):
    pass


def request(
    method: str,
    url: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    transport: Transport = urllib_transport,
    attempts: int = 5,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """Send a request, retrying on 429, 5xx, timeouts and dropped connections.

    4xx other than 429 are raised at once: repeating a bad request does not fix it.
    """
    last: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return transport(method, url, body, headers or {})
        except urllib.error.HTTPError as exc:
            if exc.code < 500 and exc.code != 429:
                raise HttpError(f"{method} {url} -> HTTP {exc.code}") from exc
            last = exc
        # HTTPException covers IncompleteRead: the connection dropped while reading the body.
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, ssl.SSLError) as exc:
            last = exc
        wait = min(2**attempt, 60)
        LOG.warning("Attempt %s/%s failed for %s (%s); retrying in %ss", attempt, attempts, url, last, wait)
        sleep(wait)
    raise HttpError(f"{method} {url} failed after {attempts} attempts: {last}")


def post_json(url: str, payload: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    raw = request(
        "POST", url, body=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, **kwargs
    )
    return json.loads(raw) if raw else {}


def get_json(url: str, **kwargs: Any) -> Any:
    return json.loads(request("GET", url, **kwargs))
