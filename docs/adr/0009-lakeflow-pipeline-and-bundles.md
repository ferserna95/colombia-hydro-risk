# 0009. One Lakeflow pipeline for Bronze and Silver, deployed as an Asset Bundle

- Status: Accepted
- Date: 2026-12-17

## Context
Free Edition allows one pipeline per type and a daily compute quota. Raw month files are overwritten when
sources revise data (ADR 0003). The Silver logic already exists as tested PySpark functions.

## Decision
- A single serverless Lakeflow Declarative Pipeline (`src/hydro_pipeline/pipeline.py`) publishes to
  `hydro.bronze` and `hydro.silver`.
- **Bronze**: Auto Loader with `cloudFiles.allowOverwrites`, one row per landed file (whole text plus path), so
  a re-downloaded month is ingested again and a parsing fix only needs a Silver refresh.
- **Silver**:
  - `xm_daily` (2 million rows) uses AUTO CDC as SCD type 1, keyed by metric, entity and day and sequenced by
    extraction time: incremental, and the newest extraction wins.
  - Smaller or wider tables (SIMEM, IDEAM, ONI, reservoir lists) are materialized views over Bronze.
  - Expectations come from the same dictionaries the local tests use.
- The pipeline imports `hydro_transforms` from the bundle's `src` (pipeline `root_path`), so the code that runs in
  Databricks is the code tested locally on Spark.
- Everything is deployed with `databricks bundle deploy`; nothing is created by hand in the console.
- Parsing inside the pipeline is pure Spark: no `collect()` at analysis time, when Bronze may still be empty.

## Consequences
- First full run over 27 years: about 2 minutes of serverless compute.
- Results match the independent local checks: national minimum 28.564% on 2024-04-18; ONI SON 2026 = +2.73.
- The catalog had to be created with SQL (`CREATE CATALOG`), because the CLI cannot create catalogs on
  Free Edition's default storage.
