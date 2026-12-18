# 0011. Daily extraction runs as the first task of the Databricks job

- Status: Accepted (amends [0002](0002-extract-outside-databricks.md) and [0008](0008-aws-at-near-zero-cost.md))
- Date: 2026-12-17

## Context
The daily job `hydro-daily` refreshed Bronze/Silver and Gold from the raw volume, but nothing landed new files
every day: the AWS Lambda of ADR 0008 is written in Terraform and not applied, and no GitHub Actions schedule
exists while the repository is not on GitHub. Turning the schedule on would only have rebuilt the same data.
ADR 0002's egress test showed that Free Edition serverless compute reaches all four sources.

## Decision
- `hydro-daily` gets a first task, `ingest_raw` (`src/jobs/ingest_daily.py`), that runs the same standard-library
  extractors: XM and SIMEM for the last 10 days (both revise recent values) and a NOAA ONI snapshot.
- On Databricks the volume is mounted as a folder, so the extractor writes to it directly; no token is stored.
- One source failing does not stop the others; the task fails at the end and the owner gets an email.
- Schedule: every day at 07:00 Bogotá, unpaused. Free Edition has no billing; exceeding the daily quota stops
  compute until the next day.

## Consequences
- The project refreshes daily at $0 with one system to monitor instead of two.
- Ingestion now shares the daily compute quota with processing, and depends on Databricks' outbound allow-list,
  which can change without notice (the reasons ADR 0002 kept it outside).
- The Lambda (ADR 0008) remains the path for an archive outside the workspace; if it is deployed, `ingest_raw`
  is removed from the job so files are not fetched twice.
