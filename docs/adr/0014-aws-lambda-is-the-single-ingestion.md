# 0014. The AWS Lambda is the single daily ingestion

- Status: Accepted (amends [0011](0011-daily-extraction-in-databricks-job.md))
- Date: 2026-12-20

## Context
ADR 0011 moved the daily extraction into the Databricks job because the AWS stack of ADR 0008 was not deployed.
It was deployed on 2026-12-20: a Lambda, scheduled by EventBridge at 06:00, 06:15 and 06:30 Bogotá time, lands
XM, SIMEM and NOAA in S3, and the full backfill was synced there. Running both extractions would fetch every
file twice, and ADR 0011 already said `ingest_raw` leaves the job once the Lambda is running.

Two gaps came with the move. A failed Lambda run alerts nobody: the Scheduler retries and gives up silently,
while the Databricks job emails on failure. And if ingestion stops for any reason, the job still succeeds on
yesterday's files, so the dashboard and the forecast go stale without an error.

## Decision
- The Lambda writes each file to S3 and to the Unity Catalog volume through the Files API, with a Databricks
  personal access token stored by the owner as an SSM SecureString (never in Terraform state or git). The token
  is created for this use only, with a one-year lifetime.
- `ingest_raw` is removed from `hydro-daily`, which now starts with the Bronze/Silver refresh at 07:00, after
  the last extraction. `src/jobs/ingest_daily.py` stays as a manual fallback.
- A CloudWatch alarm on the Lambda's `Errors` metric emails the owner through SNS. Both are inside the
  always-free tier (10 alarms, 1,000 email notifications a month).
- A dbt test fails `hydro-daily` when the newest national storage day is more than three days old, so a stale
  pipeline becomes a failed run and an email, whatever the cause.

## Consequences
- One ingestion path, outside the Databricks quota, with S3 as the long-term copy and the volume as the working
  copy.
- The project depends on the token: when it expires or is revoked the Lambda fails on the volume write, the
  alarm fires, and the owner stores a new one (`aws ssm put-parameter ... --overwrite`).
- Ingestion now depends on AWS and the Databricks Files API together; if AWS is down for a day, the volume
  still holds everything until then and the job can be fed manually with `ingest_daily.py`.
