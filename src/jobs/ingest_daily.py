"""Manual fallback for the daily extraction on Databricks serverless compute (ADR 0014: the AWS Lambda does it daily).

Lands the last days of XM and SIMEM (both revise recent values) and a fresh NOAA ONI snapshot in the raw volume.
Arguments: the volume path (e.g. /Volumes/hydro/raw/landing) and the bundle's src/ folder. Serverless runs this
file without __file__, so the job passes src/ explicitly.
"""

from __future__ import annotations

import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    sink = argv[0] if argv else "/Volumes/hydro/raw/landing"
    src = argv[1] if len(argv) > 1 else str(Path(__file__).resolve().parents[1])
    sys.path.insert(0, src)
    from hydro_ingest import cli

    failures = []
    for args in (["xm", "--lookback-days", "10"], ["simem", "--lookback-days", "10"], ["noaa"]):
        try:
            code = cli.main([*args, "--sink", sink])
        except Exception as exc:  # one source down must not hide the others' fresh data
            print(f"{args[0]} failed: {exc!r}", file=sys.stderr)
            code = 1
        if code:
            failures.append(args[0])
    if failures:
        raise SystemExit(f"extraction failed for: {', '.join(failures)}")
    return 0


if __name__ == "__main__":
    main(sys.argv[1:])
