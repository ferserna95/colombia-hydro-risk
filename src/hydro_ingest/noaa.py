"""Extractor for NOAA's Oceanic Niño Index (ONI), the official El Niño / La Niña indicator.

The source is one small text file with the whole history since 1950, rewritten by
NOAA every month (recent values can be revised). Each run stores a full snapshot
named by extraction date; Silver keeps the latest snapshot.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

from hydro_ingest import http
from hydro_ingest.sinks import Sink

ONI_URL = "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"
SOURCE = "noaa"
SEASONS = ("DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ")


def parse_oni(text: str) -> list[dict]:
    """Parse the ONI table. ``season`` is a 3-month running mean; ``month`` is its centre month."""
    rows = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 4 or parts[0] not in SEASONS:
            continue  # header or blank line
        season, year, total, anom = parts
        rows.append(
            {
                "season": season,
                "year": int(year),
                "month": SEASONS.index(season) + 1,  # DJF -> January ... NDJ -> December
                "sst_c": float(total),
                "oni": float(anom),
            }
        )
    if not rows:
        raise ValueError("ONI file has no data rows: the format may have changed")
    return rows


def extract(sink: Sink, *, now=lambda: datetime.now(UTC), **http_kwargs) -> int:
    raw = http.request("GET", ONI_URL, **http_kwargs).decode("utf-8")
    rows = parse_oni(raw)  # fail loudly here, not later in Databricks, if the format changes
    extracted_at = now()
    sink.put(f"{SOURCE}/oni/{extracted_at.date().isoformat()}.txt", raw.encode("utf-8"))
    meta = {"source": SOURCE, "url": ONI_URL, "extracted_at": extracted_at.isoformat(), "rows": len(rows)}
    sink.put(f"{SOURCE}/oni/{extracted_at.date().isoformat()}.meta.json", json.dumps(meta).encode())
    return len(rows)
