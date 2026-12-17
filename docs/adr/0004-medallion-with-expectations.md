# 0004. Medallion layers with expectations that warn before they drop

- Status: Accepted
- Date: 2026-12-13

## Context
Real data has real defects: in January 2000 the reservoir level exceeds 100% (up to 149%); XM returns `Value` as a
number or as text; reservoir lists contain duplicates. Silently dropping rows hides these facts, while keeping them
unflagged poisons the analysis.

## Decision
Bronze (raw) -> Silver (typed, deduplicated, one row per business key) -> Gold (dbt models for analysis).
Silver uses Lakeflow expectations in two tiers:
- **drop** only rows that cannot be interpreted (no date, value not a number);
- **warn** on rows that are interpretable but suspicious (a fraction above 1.05, negative energy).
The transforms are plain PySpark functions, tested locally with pytest on Spark 4.

## Consequences
- Quality problems are counted in the pipeline's event log instead of disappearing.
- The analysis decides explicitly what to do with flagged rows (e.g. exclude January 2000 from level statistics).
- Local tests need Java 17; CI installs it.
