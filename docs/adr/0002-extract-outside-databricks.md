# 0002. Extract in GitHub Actions, land raw files in a Unity Catalog volume

- Status: Accepted
- Date: 2026-12-11

## Context
Free Edition restricts outbound internet to an unpublished list of trusted domains. The sources (servapibi.xm.com.co,
simem.co, datos.gov.co, cpc.ncep.noaa.gov) may not be on it, and the list can change without notice.

## Decision
Extraction is plain Python (`hydro_ingest`, standard library only) that runs in GitHub Actions. It writes raw files
to a Unity Catalog volume through the Files API (`PUT /api/2.0/fs/files/...`). Databricks only reads from the volume,
with Auto Loader.

## Consequences
- Ingestion does not depend on Databricks' network allow-list.
- The extractor also writes to local disk, so the full history can be downloaded and checked without Databricks.
- A Databricks token lives in GitHub secrets; it is never written to the repository (a pre-commit hook rejects it).
- Two systems to monitor instead of one: the GitHub Actions run and the Databricks pipeline.
