"""Extractor for SIMEM (https://www.simem.co), the wholesale market data portal run by XM.

Adds what the XM API lacks for a risk indicator: each reservoir's operating
minimum, the hourly spot price with its settlement versions, the regulatory
scarcity price, and the hydrological series behind each inflow.

The API answers at most one month per request for daily and hourly datasets
(an explicit error otherwise), and history starts in 2013. One raw file per
(dataset, month) keeps the response untouched, including SIMEM's metadata.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
from dataclasses import dataclass
from datetime import UTC, date, datetime

from hydro_ingest import http
from hydro_ingest.sinks import Sink
from hydro_ingest.xm import windows

LOG = logging.getLogger(__name__)

BASE_URL = "https://www.simem.co/backend-files/api/PublicData"
SOURCE = "simem"
HISTORY_START = date(2013, 1, 1)  # first year with data (checked 2026-12-15)


@dataclass(frozen=True)
class Dataset:
    dataset_id: str
    name: str


DATASETS = [
    Dataset("c51127", "reservas_hidraulicas"),  # usable volume, capacity, operating minimums per reservoir
    Dataset("BA1C55", "aportes_energia"),  # inflows per hydrological series, with historical mean
    Dataset("EC6945", "precio_bolsa_horario"),  # hourly spot price, every settlement version
    Dataset("ae3f23", "precio_escasez"),  # monthly scarcity price (regulatory ceiling)
    Dataset("A0CF2A", "embalses"),  # reservoirs serving the national grid
]
BY_NAME = {d.name: d for d in DATASETS}


class SimemError(RuntimeError):
    pass


def url(dataset: Dataset, start: date, end: date) -> str:
    query = urllib.parse.urlencode(
        {"startdate": start.isoformat(), "enddate": end.isoformat(), "datasetId": dataset.dataset_id}
    )
    return f"{BASE_URL}?{query}"


def fetch(dataset: Dataset, start: date, end: date, **http_kwargs) -> dict:
    """Return the ``result`` block. SIMEM reports range errors in the body with HTTP 200."""
    body = http.get_json(url(dataset, start, end), **http_kwargs)
    if not isinstance(body, dict):
        raise SimemError(f"SIMEM {dataset.dataset_id} {start}..{end}: unexpected body {str(body)[:300]}")
    result = body.get("result")
    if not body.get("success") or not isinstance(result, dict) or not isinstance(result.get("records"), list):
        raise SimemError(f"SIMEM {dataset.dataset_id} {start}..{end}: {str(body)[:300]}")
    return result


def raw_key(dataset: Dataset, month: date) -> str:
    """One file per calendar month, so every rerun of a month overwrites the same key."""
    return f"{SOURCE}/{dataset.name}/{month:%Y}/{month:%Y-%m}.json"


@dataclass
class RunStats:
    files: int = 0
    skipped: int = 0
    records: int = 0


def extract(
    datasets: list[Dataset],
    sink: Sink,
    start: date,
    end: date,
    *,
    skip_existing: bool = False,
    now=lambda: datetime.now(UTC),
    **http_kwargs,
) -> RunStats:
    stats = RunStats()
    for ds in datasets:
        for w_start, w_end in windows(max(start, HISTORY_START).replace(day=1), end):
            key = raw_key(ds, w_start)
            if skip_existing and sink.exists(key):
                stats.skipped += 1
                continue
            result = fetch(ds, w_start, w_end, **http_kwargs)
            doc = {
                "source": SOURCE,
                "dataset_id": ds.dataset_id,
                "dataset": ds.name,
                "request": {"startdate": w_start.isoformat(), "enddate": w_end.isoformat()},
                "extracted_at": now().isoformat(),
                "record_count": len(result["records"]),
                "result": result,
            }
            sink.put(key, json.dumps(doc, ensure_ascii=False).encode("utf-8"))
            stats.files += 1
            stats.records += len(result["records"])
        LOG.info("SIMEM %s done: %s files, %s records so far", ds.name, stats.files, stats.records)
    return stats
