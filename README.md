# colombia-hydro-risk

[![CI](https://github.com/ferserna95/colombia-hydro-risk/actions/workflows/ci.yml/badge.svg)](https://github.com/ferserna95/colombia-hydro-risk/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-blue)
![Databricks Free Edition](https://img.shields.io/badge/Databricks-Free%20Edition-orange)
![AWS](https://img.shields.io/badge/AWS-Lambda%20%C2%B7%20S3%20%C2%B7%20Athena-232F3E)
![Terraform](https://img.shields.io/badge/IaC-Terraform-7B42BC)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

A lakehouse on the hydrological risk of Colombia's power system, built from public data only.
About two thirds of Colombia's electricity is hydro; when reservoirs run low during El Niño, prices spike and
rationing becomes possible. This project measures that risk every day.

## What the data already shows
- On **18 April 2024** the national reservoir level fell to **28.6%**, the lowest since at least 2000.
  The next lowest years were 2020 (32%), 2013 (38%) and 2016 (39%), all El Niño or drought years.
- In December 2026 reservoirs are at 74%, while NOAA's Oceanic Niño Index reads **+2.73** (Sep-Nov),
  the highest value since the series began in 1950 (previous peak +2.59 in Nov-Jan 2015-16).

## Sources
| Source | Data | Since |
|--------|------|-------|
| [XM](https://www.xm.com.co/) API | Reservoir level, inflows, spills, demand (15 daily metrics) | 2000 |
| [SIMEM](https://www.simem.co/) | Reservoir storage and spills, hourly spot price, scarcity price | 2013 |
| [IDEAM](https://www.datos.gov.co/) (CC BY-SA 4.0) | Rain and river level per station | 2001-2003 |
| [NOAA CPC](https://www.cpc.ncep.noaa.gov/) | Oceanic Niño Index | 1950 |

The full backfill is about 3.6 million records (480 MB raw), checked for completeness window by window.

## Architecture
```
EventBridge Scheduler ─> AWS Lambda (Python extractors) ─┬─> S3 raw archive ─> Athena (ad hoc SQL)
                                                         └─> Unity Catalog volume (raw envelopes)
                                                                   │ Auto Loader
                                                                   v
                                     Bronze ─> Silver (Lakeflow + expectations) ─> Gold (dbt)
                                                                   │
                                                  AI/BI dashboard · Genie · MLflow forecast
```
- **Today the daily extraction runs inside Databricks**: the `hydro-daily` job (07:00 Bogotá) extracts XM, SIMEM and
  NOAA into the volume, refreshes Bronze/Silver and rebuilds Gold ([ADR 0011](docs/adr/0011-daily-extraction-in-databricks-job.md)).
- **AWS** is ready to take over ingestion and keep the long-term raw archive: Lambda, EventBridge Scheduler, S3,
  Athena, IAM with GitHub OIDC, a $1 budget alert, all in Terraform ([infra/aws](infra/aws/README.md)), not applied
  yet. Expected cost: about $0.02/month.
- **Databricks Free Edition** does the processing and analytics. **GitHub Actions** runs CI and deploys the Lambda.

The reasons behind each choice are in the [architecture decision records](docs/adr/README.md).

## Storage forecast
A `forecast` task at the end of the daily job predicts national storage 7, 14, 28, 42 and 56 days ahead
([src/hydro_forecast](src/hydro_forecast/model.py), [ADR 0012](docs/adr/0012-storage-forecast-with-mlflow.md)):
- Quantile gradient boosting (scikit-learn) on features known that day: storage and its recent change, inflows
  against normal over 7/30/90 days, the ONI lagged by its publication delay, and the season.
- Backtest 2010-2025, each year predicted only with earlier data. Mean absolute error in storage percentage points:

  | Days ahead | Model | Seasonal average | No change | 80% band coverage |
  |---|---|---|---|---|
  | 7 | 1.0 | 1.1 | 1.6 | 82% |
  | 28 | 2.8 | 3.0 | 5.3 | 78% |
  | 56 | 4.3 | 4.9 | 9.4 | 78% |

  The band is widened with conformal calibration from earlier years' errors, so it holds about 80% of outcomes.
- Every run is tracked in MLflow; the model is registered in Unity Catalog (`hydro.gold.storage_forecast`) and the
  `prod` alias moves only when a new version beats both baselines at every horizon. Retrained weekly, scored daily
  into `hydro.gold.fct_storage_forecast`.

## Dashboard
An AI/BI dashboard on the Gold tables ([dashboards/hydro_risk.lvdash.json](dashboards/hydro_risk.lvdash.json)),
deployed with the bundle:
- **National risk**: storage level against the same day last year, 30-day inflows against normal, ONI, spot price
  against the scarcity price, today's risk level with the rules that fired, and the history since 2000 (storage,
  days per risk level and year, prices, inflows, ENSO).
- **Reservoirs**: latest level of each reservoir, storage by hydrological region, and a detail table.
- **Storage outlook**: national storage 1 to 8 weeks ahead with an 80% band, next to a backtest table that compares
  the model with two simple baselines.
- Global filters for period and hydrological region.
- **Ask Genie**: a Genie space on the same Gold tables answers questions in plain language (for example, "Which
  reservoirs are below 40% of capacity right now?"). Its definition, with column descriptions, rules and example SQL,
  is built by [genie/build_space.py](genie/build_space.py).

The spot price series keeps XM's final settlement, including the one-day 7,233 COP/kWh price of 2024-09-30 set
when the shortage statute was activated; the chart marks it.

## Quality
- **Data contracts** ([config/contracts.toml](config/contracts.toml)): required fields, physical value ranges and
  freshness per source. `python -m hydro_quality.contracts ./data/raw` fails when a source changes shape or goes stale.
- **Silver expectations**: rows that cannot be read are dropped; suspicious rows are kept and flagged.
- **Pre-commit**: ruff, mypy, secret detection and commit-message checks, locally and in CI.
- **Tests**: pytest, including PySpark transforms on a local Spark session.
- **Gold tests** (dbt, 38 per run): keys, accepted values, reservoirs adding up to the national total every day,
  XM vs SIMEM reconciliation per reservoir (within 0.5% on 98.4% of reservoir-days) and a regression anchor on
  the 2024 national minimum.

## Quickstart
```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pre-commit install

# Last 10 days of every XM metric to local disk
python -m hydro_ingest.cli xm --sink ./data/raw
# Full SIMEM history, resumable
python -m hydro_ingest.cli simem --start 2013-01-01 --sink ./data/raw --skip-existing
# Completeness and contracts
python scripts/check_backfill.py ./data/raw
python -m hydro_quality.contracts ./data/raw

pytest -q   # needs Java 17 for the Spark tests

# Databricks: upload raw files, deploy and run the Bronze/Silver pipeline (CLI with OAuth login)
databricks fs cp -r ./data/raw dbfs:/Volumes/hydro/raw/landing --overwrite
databricks bundle deploy
databricks bundle run hydro_daily        # extract, pipeline, then dbt build of Gold (transform/)
```
Set `--sink /Volumes/<catalog>/<schema>/<volume>` with `DATABRICKS_HOST` and `DATABRICKS_TOKEN` to land files
in Databricks instead.

## Project layout
```
src/hydro_forecast/    storage forecast: features, quantile models, backtest, MLflow wrapper
src/hydro_ingest/      extractors: xm, simem, ideam, noaa; HTTP retries; local and volume sinks
src/hydro_transforms/  Silver transforms (PySpark)
src/hydro_pipeline/    Lakeflow pipeline: Auto Loader Bronze, AUTO CDC and materialized-view Silver
src/hydro_quality/     data contracts
infra/aws/             Terraform: Lambda, Scheduler, S3, Athena, OIDC, budget
config/                XM metric catalogue, data contracts
scripts/               backfill completeness check
transform/             dbt project: Gold staging, dimension and fact models, tests
dashboards/            AI/BI dashboard definition
resources/             bundle resources: pipeline, daily job, dashboard
docs/adr/              architecture decision records
```

## License
Code: [MIT](LICENSE). Data belongs to its publishers; IDEAM data is CC BY-SA 4.0.
