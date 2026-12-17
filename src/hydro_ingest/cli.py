"""Command line entry point.

Full backfill to a local folder::

    python -m hydro_ingest.cli xm --start 2000-01-01 --sink ./data/raw --skip-existing

Daily run (last 10 days, XM revises recent values) into Databricks::

    python -m hydro_ingest.cli xm --lookback-days 10 --sink /Volumes/hydro/raw/landing

IDEAM precipitation for two basins, and the NOAA El Niño index::

    python -m hydro_ingest.cli ideam --datasets precipitacion --start 2024-04-01 --end 2024-04-30 \
        --zones "NECHÍ,ALTO MAGDALENA" --sink ./data/raw
    python -m hydro_ingest.cli noaa --sink ./data/raw
"""

from __future__ import annotations

import argparse
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from hydro_ingest import ideam, noaa, simem, sinks, xm

BOGOTA = timezone(timedelta(hours=-5))
CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def yesterday_bogota() -> date:
    return datetime.now(BOGOTA).date() - timedelta(days=1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hydro_ingest")
    sub = parser.add_subparsers(dest="source", required=True)

    def window_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("--start", type=date.fromisoformat, help="First day (default: lookback window)")
        p.add_argument("--end", type=date.fromisoformat, help="Last day (default: yesterday in Bogotá)")
        p.add_argument("--lookback-days", type=int, default=10)
        p.add_argument("--skip-existing", action="store_true", help="Resume a backfill without refetching")

    def sink_arg(p: argparse.ArgumentParser) -> None:
        p.add_argument("--sink", required=True, help="Local folder or /Volumes/<catalog>/<schema>/<volume>")

    p_xm = sub.add_parser("xm", help="Extract the XM API")
    window_args(p_xm)
    sink_arg(p_xm)
    p_xm.add_argument("--config", default=CONFIG_DIR / "xm_metrics.json", type=Path)
    p_xm.add_argument("--only", help="Comma-separated metric ids, for quick tests")

    p_ideam = sub.add_parser("ideam", help="Extract IDEAM station data from datos.gov.co")
    window_args(p_ideam)
    sink_arg(p_ideam)
    p_ideam.add_argument(
        "--datasets", default=",".join(ideam.DATASETS), help="Comma-separated: precipitacion,nivel_rio"
    )
    p_ideam.add_argument("--zones", help="Comma-separated zonahidrografica values (default: all of Colombia)")

    p_simem = sub.add_parser("simem", help="Extract SIMEM datasets (reservoir minimums, prices)")
    window_args(p_simem)
    sink_arg(p_simem)
    p_simem.add_argument("--datasets", default=",".join(simem.BY_NAME), help="Comma-separated dataset names")

    p_noaa = sub.add_parser("noaa", help="Snapshot NOAA's Oceanic Niño Index")
    sink_arg(p_noaa)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    sink = sinks.from_uri(args.sink)
    if args.source == "noaa":
        logging.info("NOAA ONI: %s rows", noaa.extract(sink))
        return 0

    end = args.end or yesterday_bogota()
    start = args.start or end - timedelta(days=args.lookback_days - 1)
    if args.source == "ideam":
        zones = [z.strip() for z in args.zones.split(",")] if args.zones else None
        ideam_stats = ideam.extract(
            args.datasets.split(","), sink, start, end, zones=zones, skip_existing=args.skip_existing
        )
        logging.info(
            "IDEAM %s..%s: %s files, %s skipped, %s rows",
            start,
            end,
            ideam_stats.files,
            ideam_stats.skipped,
            ideam_stats.rows,
        )
        return 0

    if args.source == "simem":
        chosen = [simem.BY_NAME[n] for n in args.datasets.split(",")]
        simem_stats = simem.extract(chosen, sink, start, end, skip_existing=args.skip_existing)
        logging.info(
            "SIMEM %s..%s: %s files, %s skipped, %s records",
            start,
            end,
            simem_stats.files,
            simem_stats.skipped,
            simem_stats.records,
        )
        return 0

    metrics, lists = xm.load_config(args.config)
    if args.only:
        wanted = set(args.only.split(","))
        metrics = [m for m in metrics if m.metric_id in wanted]
        lists = [m for m in lists if m.metric_id in wanted]
    stats = xm.extract(metrics, lists, sink, start, end, skip_existing=args.skip_existing)
    logging.info(
        "XM %s..%s: %s files written, %s skipped, %s items", start, end, stats.files, stats.skipped, stats.items
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
