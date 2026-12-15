"""Command line entry point.

Full backfill to a local folder::

    python -m hydro_ingest.cli xm --start 2000-01-01 --sink ./data/raw --skip-existing

Daily run (last 10 days, XM revises recent values) into Databricks::

    python -m hydro_ingest.cli xm --lookback-days 10 --sink /Volumes/hydro/raw/landing
"""

from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from hydro_ingest import sinks, xm

BOGOTA = timezone(timedelta(hours=-5))
CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def yesterday_bogota() -> date:
    return datetime.now(BOGOTA).date() - timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hydro_ingest")
    sub = parser.add_subparsers(dest="source", required=True)

    p_xm = sub.add_parser("xm", help="Extract the XM API")
    p_xm.add_argument("--start", type=date.fromisoformat, help="First day (default: lookback window)")
    p_xm.add_argument("--end", type=date.fromisoformat, help="Last day (default: yesterday in Bogotá)")
    p_xm.add_argument("--lookback-days", type=int, default=10)
    p_xm.add_argument("--sink", required=True, help="Local folder or /Volumes/<catalog>/<schema>/<volume>")
    p_xm.add_argument("--config", default=CONFIG_DIR / "xm_metrics.json", type=Path)
    p_xm.add_argument("--skip-existing", action="store_true", help="Resume a backfill without refetching")
    p_xm.add_argument("--only", help="Comma-separated metric ids, for quick tests")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    end = args.end or yesterday_bogota()
    start = args.start or end - timedelta(days=args.lookback_days - 1)
    metrics, lists = xm.load_config(args.config)
    if args.only:
        wanted = set(args.only.split(","))
        metrics = [m for m in metrics if m.metric_id in wanted]
        lists = [m for m in lists if m.metric_id in wanted]
    stats = xm.extract(metrics, lists, sinks.from_uri(args.sink), start, end, skip_existing=args.skip_existing)
    logging.info(
        "XM %s..%s: %s files written, %s skipped, %s items", start, end, stats.files, stats.skipped, stats.items
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
