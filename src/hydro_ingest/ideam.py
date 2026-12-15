"""Extractor for IDEAM station observations published on datos.gov.co (Socrata).

Datasets (licence CC BY-SA 4.0, attribution: IDEAM):

* ``s54a-sgyg`` precipitation: ~165 M rows since 2003, ~26 k rows (4 MB CSV) per day.
* ``bdmn-sqnh`` instantaneous river level: ~22 M rows since 2001.

One gzipped CSV per (dataset, day), paged with a stable ``$order=:id`` so pages
never skip or repeat rows. A day is small enough to fit in one or two pages and
cheap to re-download, which makes the backfill resumable and idempotent.
An optional filter on ``zonahidrografica`` limits the load to basins that feed
reservoirs, which matters under Databricks Free Edition's daily quota.
"""

from __future__ import annotations

import csv
import gzip
import io
import logging
import urllib.parse
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from hydro_ingest import http
from hydro_ingest.sinks import Sink

LOG = logging.getLogger(__name__)

BASE_URL = "https://www.datos.gov.co/resource"
SOURCE = "ideam"
PAGE_SIZE = 50_000
DATASETS = {
    "precipitacion": ("s54a-sgyg", date(2003, 1, 20)),
    "nivel_rio": ("bdmn-sqnh", date(2001, 1, 1)),
}


def soql_where(day: date, zones: Iterable[str] | None) -> str:
    where = f"fechaobservacion between '{day.isoformat()}T00:00:00' and '{day.isoformat()}T23:59:59'"
    zones = sorted(set(zones or []))
    if zones:
        quoted = ", ".join("'" + z.replace("'", "''") + "'" for z in zones)
        where += f" AND zonahidrografica in ({quoted})"
    return where


def page_url(dataset_id: str, day: date, zones: Iterable[str] | None, offset: int) -> str:
    params = {
        "$where": soql_where(day, zones),
        "$order": ":id",
        "$limit": str(PAGE_SIZE),
        "$offset": str(offset),
    }
    return f"{BASE_URL}/{dataset_id}.csv?{urllib.parse.urlencode(params)}"


def fetch_day(dataset_id: str, day: date, zones: Iterable[str] | None = None, **http_kwargs) -> tuple[bytes, int]:
    """Return the day's rows as one CSV (single header) and the row count."""
    header: list[str] | None = None
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    rows = 0
    offset = 0
    while True:
        text = http.request("GET", page_url(dataset_id, day, zones, offset), **http_kwargs).decode("utf-8")
        reader = csv.reader(io.StringIO(text))
        page_header = next(reader, None)
        if page_header is None:
            break
        if header is None:
            header = page_header
            writer.writerow(header)
        elif page_header != header:
            raise ValueError(f"{dataset_id} {day}: columns changed between pages")
        page_rows = 0
        for row in reader:
            writer.writerow(row)
            page_rows += 1
        rows += page_rows
        if page_rows < PAGE_SIZE:
            break
        offset += PAGE_SIZE
    return out.getvalue().encode("utf-8"), rows


def raw_key(name: str, day: date) -> str:
    return f"{SOURCE}/{name}/{day:%Y}/{day:%m}/{day.isoformat()}.csv.gz"


@dataclass
class RunStats:
    files: int = 0
    skipped: int = 0
    rows: int = 0


def extract(
    names: Iterable[str],
    sink: Sink,
    start: date,
    end: date,
    *,
    zones: Iterable[str] | None = None,
    skip_existing: bool = False,
    **http_kwargs,
) -> RunStats:
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    stats = RunStats()
    for name in names:
        dataset_id, first_day = DATASETS[name]
        day = max(start, first_day)
        while day <= end:
            key = raw_key(name, day)
            if skip_existing and sink.exists(key):
                stats.skipped += 1
            else:
                body, rows = fetch_day(dataset_id, day, zones, **http_kwargs)
                sink.put(key, gzip.compress(body, mtime=0))  # mtime=0: same data, same bytes
                stats.files += 1
                stats.rows += rows
            day += timedelta(days=1)
        LOG.info("IDEAM %s done: %s files, %s rows so far", name, stats.files, stats.rows)
    return stats
