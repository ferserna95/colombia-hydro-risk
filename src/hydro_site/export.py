"""Export Gold to one JSON file for the public dashboard (ADR 0019).

Usage: DATABRICKS_HOST=... DATABRICKS_TOKEN=... DATABRICKS_WAREHOUSE_ID=... python -m hydro_site.export site/data.json
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from hydro_ingest.http import get_json, request

Row = dict[str, Any]
Query = Callable[[str], list[Row]]

NUMERIC = {"DOUBLE", "FLOAT", "DECIMAL", "INT", "LONG", "SHORT", "BYTE"}
POLL_SECONDS = 3
MAX_POLLS = 100
MIN_SEASON_YEARS = 10  # 29 February has too few years to describe a range

QUERIES = {
    "now": """
        WITH latest AS (SELECT max(obs_date) AS as_of FROM fct_hydro_risk_daily)
        SELECT r.obs_date AS as_of, r.risk_level, r.risk_drivers, r.level_fraction AS level,
               y.level_fraction AS level_year_ago, r.level_percentile_for_day AS percentile, r.inflow_ratio_30d, r.oni
        FROM fct_hydro_risk_daily AS r
        JOIN latest AS l ON r.obs_date = l.as_of
        LEFT JOIN fct_system_daily AS y ON y.obs_date = add_months(l.as_of, -12)""",
    "history": """
        WITH days AS (
          SELECT *, max(capacity_gwh) OVER (
            ORDER BY obs_date ROWS BETWEEN 180 PRECEDING AND 180 FOLLOWING) AS full_capacity
          FROM fct_system_daily)
        SELECT obs_date AS day, round(level_fraction, 4) AS level
        FROM days
        WHERE NOT level_is_suspect
          AND capacity_gwh >= 0.7 * full_capacity -- partial data, December 2001 to April 2002
        ORDER BY obs_date""",
    "prices": """
        SELECT date_format(obs_date, 'yyyy-MM-01') AS month, round(avg(spot_price_avg_cop_kwh), 1) AS spot,
               round(avg(scarcity_price_cop_kwh), 1) AS scarcity, max(obs_date) AS last_day
        FROM fct_system_daily WHERE spot_price_avg_cop_kwh IS NOT NULL GROUP BY 1 ORDER BY 1""",
    "reservoirs": """
        WITH latest AS (SELECT max(obs_date) AS as_of FROM fct_reservoir_daily)
        SELECT regexp_replace(regexp_replace(initcap(r.reservoir_name), ' Iii$', ' III'), ' Ii$', ' II') AS name,
               initcap(r.hydro_region) AS region, r.obs_date AS as_of,
               r.level_fraction AS level, y.level_fraction AS level_year_ago, r.capacity_gwh
        FROM fct_reservoir_daily AS r
        JOIN latest AS l ON r.obs_date = l.as_of
        LEFT JOIN fct_reservoir_daily AS y
          ON y.reservoir_code = r.reservoir_code AND y.obs_date = add_months(l.as_of, -12)
        WHERE r.capacity_gwh > 0 AND r.level_fraction IS NOT NULL
        ORDER BY r.capacity_gwh DESC""",
    "forecast": """
        SELECT as_of_date AS as_of, target_date AS day, horizon_days, level_p10 AS p10, level_p50 AS p50,
               level_p90 AS p90
        FROM fct_storage_forecast
        WHERE as_of_date = (SELECT max(as_of_date) FROM fct_storage_forecast) ORDER BY horizon_days""",
    "skill": """
        SELECT horizon_days, mae_model, mae_climatology, mae_persistence, coverage_80
        FROM forecast_backtest ORDER BY horizon_days""",
    "reasons": """
        SELECT horizon_days, input, contribution, baseline_change
        FROM forecast_explanation
        WHERE as_of_date = (SELECT max(as_of_date) FROM forecast_explanation) AND horizon_days = 56
        ORDER BY abs(contribution) DESC""",
    "sources": """
        SELECT source, latest_date, days_behind, max_delay_days, status FROM fct_source_freshness ORDER BY source""",
}


class ExportError(RuntimeError):
    pass


def parse_rows(columns: list[Row], data: list[list[str | None]]) -> list[Row]:
    """The API returns every value as text; numbers are converted from the column types."""

    def value(raw: str | None, kind: str) -> Any:
        return float(raw) if raw is not None and kind in NUMERIC else raw

    return [{c["name"]: value(v, c["type_name"]) for c, v in zip(columns, line, strict=True)} for line in data]


def warehouse_query(host: str, token: str, warehouse_id: str, catalog: str, schema: str) -> Query:
    base = "https://" + host.removeprefix("https://").rstrip("/")
    headers = {"Authorization": f"Bearer {token}"}

    def run(sql: str) -> list[Row]:
        body = {"warehouse_id": warehouse_id, "catalog": catalog, "schema": schema, "statement": sql}
        payload = json.dumps({**body, "wait_timeout": "30s"}).encode()
        post_headers = {**headers, "Content-Type": "application/json"}
        answer = json.loads(request("POST", f"{base}/api/2.0/sql/statements", body=payload, headers=post_headers))
        for _ in range(MAX_POLLS):
            if answer["status"]["state"] not in ("PENDING", "RUNNING"):
                break
            time.sleep(POLL_SECONDS)
            answer = get_json(f"{base}/api/2.0/sql/statements/{answer['statement_id']}", headers=headers)
        if answer["status"]["state"] != "SUCCEEDED":
            message = answer["status"].get("error", {}).get("message", "no message")
            raise ExportError(f"query {answer['status']['state']}: {message}")
        chunk = answer.get("result", {})
        data = list(chunk.get("data_array") or [])
        while link := chunk.get("next_chunk_internal_link"):
            chunk = get_json(base + link, headers=headers)
            data += chunk.get("data_array") or []
        return parse_rows(answer["manifest"]["schema"]["columns"], data)

    return run


def pack_history(rows: list[Row]) -> Row:
    """Daily series as a first day plus one value per calendar day (None where there is no reading)."""
    by_day = {date.fromisoformat(r["day"]): r["level"] for r in rows}
    if not by_day:
        return {"start": None, "levels": []}
    first, last = min(by_day), max(by_day)
    days = (first + timedelta(days=i) for i in range((last - first).days + 1))
    return {"start": first.isoformat(), "levels": [by_day.get(d) for d in days]}


def season(rows: list[Row], current_year: int) -> Row:
    """Range of storage on each calendar day in earlier years: [lowest, quarter, median, three quarters, highest]."""
    by_day: dict[str, list[float]] = {}
    years = set()
    for r in rows:
        if int(r["day"][:4]) < current_year:
            years.add(int(r["day"][:4]))
            by_day.setdefault(r["day"][5:], []).append(r["level"])
    days = {}
    for key, levels in sorted(by_day.items()):
        if len(levels) >= MIN_SEASON_YEARS:
            quarters = statistics.quantiles(levels, n=4, method="inclusive")
            days[key] = [round(v, 4) for v in (min(levels), *quarters, max(levels))]
    return {"first_year": min(years, default=None), "last_year": max(years, default=None), "days": days}


def build(query: Query) -> Row:
    rows = {name: query(sql) for name, sql in QUERIES.items()}
    empty = [name for name, found in rows.items() if not found]
    if empty:
        raise ExportError(f"no rows for: {', '.join(empty)}")
    lowest = min(rows["history"], key=lambda r: r["level"])
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **rows,
        "now": rows["now"][0],
        "history": pack_history(rows["history"]),
        "lowest": lowest,
        "season": season(rows["history"], int(rows["now"][0]["as_of"][:4])),
    }


def check(data: Row) -> list[str]:
    """Reasons not to publish. An empty list means the data is fit to show."""
    problems = []
    now, levels = data["now"], [v for v in data["history"]["levels"] if v is not None]
    if now["risk_level"] not in ("normal", "elevated", "high", "critical"):
        problems.append(f"unknown risk level {now['risk_level']!r}")
    if not all(0 <= v <= 1.1 for v in [now["level"], *levels]):
        problems.append("storage outside 0-110%")
    if any(not f["p10"] <= f["p50"] <= f["p90"] for f in data["forecast"]):
        problems.append("forecast band out of order")
    if data["forecast"][0]["as_of"] != now["as_of"]:
        problems.append(f"forecast made on {data['forecast'][0]['as_of']}, data as of {now['as_of']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--catalog", default="hydro")
    parser.add_argument("--schema", default="gold")
    args = parser.parse_args(argv)
    env = os.environ
    query = warehouse_query(
        env["DATABRICKS_HOST"], env["DATABRICKS_TOKEN"], env["DATABRICKS_WAREHOUSE_ID"], args.catalog, args.schema
    )
    data = build(query)
    if problems := check(data):
        print("Not published: " + "; ".join(problems), file=sys.stderr)
        return 1
    args.output.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{args.output}: data as of {data['now']['as_of']}, {args.output.stat().st_size / 1024:.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
