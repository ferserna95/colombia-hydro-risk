# 0003. Keep raw responses in envelopes, one file per calendar-month window

- Status: Accepted
- Date: 2026-12-12

## Context
XM accepts at most 31 days per request and SIMEM at most one month. Sources revise recent data, connections drop,
and a backfill of 27 years has to be resumable.

## Decision
- Each request covers one calendar-month window and lands as one file with a deterministic key, e.g.
  `xm/{metric}/{entity}/{YYYY}/{YYYY-MM}.json`; the request inside always starts on the 1st of the month.
- The file is an envelope: the untouched response plus source, request, unit, item count and `extracted_at`.
- Writes are atomic and overwrite the same key, so re-running a month (including the daily run) is idempotent. `--skip-existing` resumes a backfill.
- Silver keeps the latest extraction per business key (`extracted_at` desc), so a re-download of a revised month wins.

## Consequences
- Bronze is a faithful replay log: any Silver bug can be fixed and recomputed without calling the sources again.
- `scripts/check_backfill.py` can prove completeness: expected windows vs files present.
- More small files than a bulk dump; Auto Loader handles that well at this volume (about 5,700 files, 480 MB).
