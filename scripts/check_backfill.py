"""Check a local backfill: every expected window landed, and how many hold data.

    python scripts/check_backfill.py ./data/raw --end 2026-12-14   # --end defaults to yesterday

Prints one line per XM metric and SIMEM dataset: expected windows, missing
windows, empty windows (the source returned nothing) and the first month with
data. Exits with code 1 if any window is missing.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from hydro_ingest import simem, xm  # noqa: E402
from hydro_ingest.cli import yesterday_bogota  # noqa: E402


def check(label: str, expected_keys: list[str], raw: Path, count_field: str) -> int:
    missing, empty, first = 0, 0, None
    for key in expected_keys:
        path = raw / key
        if not path.exists():
            missing += 1
            continue
        n = json.loads(path.read_text(encoding="utf-8")).get(count_field, 0)
        if n == 0:
            empty += 1
        elif first is None:
            first = key.rsplit("/", 1)[-1].removesuffix(".json")
    print(f"{label:<40} windows={len(expected_keys):>4} missing={missing:>3} empty={empty:>4} first_data={first}")
    return missing


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("raw", type=Path)
    parser.add_argument(
        "--end", type=date.fromisoformat, default=yesterday_bogota(), help="Last day (default: yesterday in Bogotá)"
    )
    args = parser.parse_args()

    missing = 0
    metrics, _ = xm.load_config(ROOT / "config" / "xm_metrics.json")
    for m in metrics:
        keys = [xm.raw_key(m, s) for s, _ in xm.windows(xm.HISTORY_START, args.end)]
        missing += check(f"xm {m.metric_id}/{m.entity}", keys, args.raw, "item_count")
    for ds in simem.DATASETS:
        keys = [simem.raw_key(ds, s) for s, _ in xm.windows(simem.HISTORY_START, args.end)]
        missing += check(f"simem {ds.name}", keys, args.raw, "record_count")
    print("OK: nothing missing" if missing == 0 else f"MISSING windows: {missing}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
