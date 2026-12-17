"""Extractor for the public XM API (https://servapibi.xm.com.co).

One raw file per (metric, entity, window). The API answers at most 31 days per
call, so a full backfill from 2000-01-01 is ~320 calls per metric. Each file keeps
XM's response untouched inside an envelope with the request and extraction time,
so Bronze can always be rebuilt from what XM actually returned.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from hydro_ingest import http
from hydro_ingest.sinks import Sink

LOG = logging.getLogger(__name__)

BASE_URL = "https://servapibi.xm.com.co"
MAX_DAYS_PER_CALL = 31
HISTORY_START = date(2000, 1, 1)  # first day with data in the API (checked 2026-12-15)
SOURCE = "xm"


@dataclass(frozen=True)
class Metric:
    metric_id: str
    entity: str
    unit: str | None = None
    description: str = ""


def load_config(path: str | Path) -> tuple[list[Metric], list[Metric]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    daily = [Metric(**m) for m in raw["metrics"]]
    lists = [Metric(**m) for m in raw.get("lists", [])]
    return daily, lists


def windows(start: date, end: date, size: int = MAX_DAYS_PER_CALL) -> Iterator[tuple[date, date]]:
    """Split [start, end] (both included) into windows of at most ``size`` days.

    Windows are aligned to calendar months when ``size`` allows it, so the same
    window always maps to the same file and reruns overwrite instead of duplicating.
    """
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    cursor = start
    while cursor <= end:
        next_month = (cursor.replace(day=1) + timedelta(days=32)).replace(day=1)
        stop = min(next_month - timedelta(days=1), cursor + timedelta(days=size - 1), end)
        yield cursor, stop
        cursor = stop + timedelta(days=1)


def raw_key(metric: Metric, month: date) -> str:
    """One file per calendar month, so every rerun of a month overwrites the same key."""
    return f"{SOURCE}/{metric.metric_id}/{metric.entity}/{month:%Y}/{month:%Y-%m}.json"


def envelope(metric: Metric, request: dict, response: dict, extracted_at: datetime) -> bytes:
    doc = {
        "source": SOURCE,
        "metric_id": metric.metric_id,
        "entity": metric.entity,
        "unit": metric.unit,
        "request": request,
        "extracted_at": extracted_at.isoformat(),
        "item_count": len(response.get("Items") or []),
        "response": response,
    }
    return json.dumps(doc, ensure_ascii=False).encode("utf-8")


def fetch_daily(metric: Metric, start: date, end: date, **http_kwargs) -> tuple[dict, dict]:
    request = {
        "MetricId": metric.metric_id,
        "StartDate": start.isoformat(),
        "EndDate": end.isoformat(),
        "Entity": metric.entity,
    }
    return request, http.post_json(f"{BASE_URL}/daily", request, **http_kwargs)


def fetch_list(metric: Metric, **http_kwargs) -> tuple[dict, dict]:
    request = {"MetricId": metric.metric_id, "Entity": metric.entity}
    return request, http.post_json(f"{BASE_URL}/lists", request, **http_kwargs)


@dataclass
class RunStats:
    files: int = 0
    skipped: int = 0
    items: int = 0


def extract(
    metrics: list[Metric],
    lists: list[Metric],
    sink: Sink,
    start: date,
    end: date,
    *,
    skip_existing: bool = False,
    now=lambda: datetime.now(UTC),
    **http_kwargs,
) -> RunStats:
    """Extract every metric for [start, end] and every list as of today.

    ``skip_existing`` lets an interrupted backfill resume. Leave it off for the
    daily run, because XM revises recent days and those windows must be rewritten.
    """
    stats = RunStats()
    for metric in lists:
        request, response = fetch_list(metric, **http_kwargs)
        today = now().date()
        sink.put(f"{SOURCE}/{metric.metric_id}/{today.isoformat()}.json", envelope(metric, request, response, now()))
        stats.files += 1
    for metric in metrics:
        # Start at the first of the month: the file then always holds the whole month up to ``end``.
        for w_start, w_end in windows(start.replace(day=1), end):
            key = raw_key(metric, w_start)
            if skip_existing and sink.exists(key):
                stats.skipped += 1
                continue
            request, response = fetch_daily(metric, w_start, w_end, **http_kwargs)
            sink.put(key, envelope(metric, request, response, now()))
            stats.files += 1
            stats.items += len(response.get("Items") or [])
        LOG.info("%s/%s done: %s files so far", metric.metric_id, metric.entity, stats.files)
    return stats
