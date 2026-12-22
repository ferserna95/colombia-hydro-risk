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

**[Open the live dashboard](https://ferserna95.github.io/colombia-hydro-risk/)**: today's risk level, storage since 2000 and the
8-week forecast. No account needed.

| Layer | What runs every day |
|---|---|
| **Ingestion (AWS)** | Lambda on EventBridge Scheduler lands XM, SIMEM and NOAA in S3 and Databricks; Athena on the raw archive; Terraform, OIDC, CloudWatch alarm, $1 budget |
| **Lakehouse (Databricks)** | Lakeflow pipeline (Auto Loader, Auto CDC, expectations) for Bronze and Silver in Unity Catalog; dbt Gold with 46 tests, SCD2 and incremental models |
| **Machine learning** | Quantile gradient boosting 1 to 8 weeks ahead, MLflow and the Unity Catalog registry, backtest 2010-2025, live monitoring, input drift, SHAP explanations |
| **Consumption** | [Public dashboard](https://ferserna95.github.io/colombia-hydro-risk/) rebuilt daily; AI/BI dashboard (risk, reservoirs, model health, data quality) and a Genie space for questions in plain language |
| **Engineering** | GitHub Actions CI/CD to both clouds, pre-commit, pytest with PySpark, SQL alert on data quality, 19 decision records |
| **Cost** | About $0.02/month on AWS; Databricks Free Edition |

![Risk today: high, as of 19 Dec 2026](docs/figures/risk-status.png)
![National reservoir storage since 2000, lowest 28.6% on 18 Apr 2024](docs/figures/level-history.png)

## What the data already shows
- On **18 April 2024** the national reservoir level fell to **28.6%**, the lowest since at least 2000.
  The next lowest years were 2020 (32%), 2013 (38%) and 2016 (39%), all El Niño or drought years.
- On 19 December 2026 reservoirs are at 72.9%, while NOAA's Oceanic Niño Index reads **+2.73** (Sep-Nov),
  the highest value since the series began in 1950 (previous peak +2.59 in Nov-Jan 2015-16). The forecast expects
  about 55% by mid-February 2027 (80% band 50% to 60%), driven by the dry season and El Niño.

## Sources
| Source | Data | Since |
|--------|------|-------|
| [XM](https://www.xm.com.co/) API | Reservoir level, inflows, spills, demand (15 daily metrics) | 2000 |
| [SIMEM](https://www.simem.co/) | Reservoir storage and spills, hourly spot price, scarcity price | 2013 |
| [IDEAM](https://www.datos.gov.co/) (CC BY-SA 4.0) | Rain per station: evaluated and not integrated ([ADR 0013](docs/adr/0013-ideam-rain-in-reservoir-basins.md)) | - |
| [NOAA CPC](https://www.cpc.ncep.noaa.gov/) | Oceanic Niño Index | 1950 |

The full backfill is about 3.6 million records (480 MB raw), checked for completeness window by window.

## Architecture
```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'lineColor': '#7A848D', 'clusterBkg': '#FFFFFF', 'clusterBorder': '#C9D1D9', 'titleColor': '#1B2733', 'edgeLabelBackground': '#FFFFFF'}, 'flowchart': {'wrappingWidth': 400}}}%%
flowchart TB
    XM["<b>XM API</b><br/>storage, inflows,<br/>demand since 2000"]
    SIMEM["<b>SIMEM</b><br/>spot and<br/>scarcity prices"]
    NOAA["<b>NOAA</b><br/>El Niño index<br/>(ONI)"]

    subgraph AWSG["AWS, Terraform, about $0.02/month"]
        LAM["<b>Lambda</b><br/>06:00 Bogotá, last 10 days<br/>alarm on failure"]
        S3[("<b>S3</b><br/>raw archive<br/>since 2000")]
        ATH["<b>Athena</b><br/>SQL on raw JSON"]
        LAM --> S3 --> ATH
    end

    subgraph DBX["Databricks Free Edition, 07:00, $0"]
        VOL[("<b>Raw</b><br/>JSON in a volume")]
        BR["<b>Bronze</b><br/>Auto Loader"]
        SI["<b>Silver</b><br/>Lakeflow + expectations"]
        GO["<b>Gold</b><br/>dbt, 46 tests<br/>daily risk level"]
        FC["<b>Forecast</b><br/>1 to 8 weeks, MLflow<br/>monitored vs backtest"]
        VOL --> BR --> SI --> GO --> FC
    end

    DASH["<b>AI/BI dashboard</b><br/>risk, history,<br/>outlook"]
    GEN["<b>Genie</b><br/>questions in<br/>plain language"]
    WEB["<b>Public dashboard</b><br/>GitHub Pages,<br/>rebuilt 07:40"]

    GHA["<b>GitHub Actions</b><br/>CI on every push,<br/>deploy from main"]

    XM --> LAM
    SIMEM --> LAM
    NOAA --> LAM
    LAM --> VOL
    GO --> GEN
    GO --> DASH
    FC --> DASH
    GO --> WEB
    FC --> WEB
    GHA -. deploys .-> DBX
    GHA -. deploys .-> LAM

    classDef source fill:#EEF4FB,stroke:#0072B2,color:#1B2733
    classDef raw fill:#F4F1EC,stroke:#8C7B66,color:#1B2733
    classDef bronze fill:#F6E3D1,stroke:#B0703A,color:#1B2733
    classDef silver fill:#ECEFF2,stroke:#8592A0,color:#1B2733
    classDef gold fill:#FBEFC8,stroke:#C9A227,color:#1B2733
    classDef ml fill:#FDE7D6,stroke:#D55E00,color:#1B2733
    classDef use fill:#E3F2EC,stroke:#009E73,color:#1B2733
    classDef aws fill:#FFF4E5,stroke:#FF9900,color:#1B2733
    class XM,SIMEM,NOAA source
    class LAM,S3,ATH aws
    class VOL raw
    class BR bronze
    class SI silver
    class GO gold
    class FC ml
    class DASH,GEN,WEB use
    class GHA silver
```
Everything shown runs every day. Colors follow the lakehouse layers.

- **AWS does the ingestion and keeps the long-term archive** ([ADR 0014](docs/adr/0014-aws-lambda-is-the-single-ingestion.md)):
  EventBridge Scheduler runs a Lambda every morning that lands XM, SIMEM and NOAA in S3 (versioned, encrypted,
  TLS-only) and in the Databricks volume through the Files API, with a scoped token kept in SSM. Athena queries the
  raw JSON through the Glue Data Catalog with a 1 GiB per-query scan limit. A CloudWatch alarm emails any failed
  run, IAM roles are least-privilege, GitHub Actions deploys through OIDC (no stored keys), and a $1 budget alerts
  on any spend. All of it is Terraform ([infra/aws](infra/aws/README.md)); about $0.02/month.
- **Databricks then processes it at 07:00**: the `hydro-daily` job refreshes Bronze/Silver, rebuilds and tests Gold,
  and forecasts storage. A dbt test fails the run if the newest data is more than three days old.
- **Databricks Free Edition** does the processing and analytics. **GitHub Actions** tests every push and deploys
  `main` to both ([ADR 0016](docs/adr/0016-continuous-deployment.md)).

The reasons behind each choice are in the [architecture decision records](docs/adr/README.md).

## Storage forecast
![Storage outlook: last 12 months and the next 8 weeks](docs/figures/storage-forecast.png)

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

### Model monitoring
![Forecast error by year in the hindcast](docs/figures/forecast-error-by-year.png)

How do we know the model still works? ([ADR 0015](docs/adr/0015-forecast-monitoring.md))
- **Live vs backtest**: every published forecast is checked once its target day is observed
  (`fct_forecast_evaluation`). Over the last 90 days, each horizon's live error and band coverage are compared with
  the hindcast, the backtest kept day by day (`fct_forecast_monitor`): `collecting`, `ok` or `degraded`.
- **Input drift**: each day's inputs are placed in the distribution the `prod` model was trained on; values outside
  the 1st-99th percentile are flagged, since tree models cannot extrapolate. On 2026-12-19 two inputs were at the edge: the ONI
  (2.73, above the 99th percentile) and 90-day inflows (55% of normal, at the 1st percentile).
- **Retraining on degradation**: besides the weekly schedule, a `degraded` horizon triggers retraining; the reason
  is logged on the MLflow run, and promotion still requires beating both baselines.
- **What the hindcast already shows**: the 2024 drought is the hardest year from 28 days ahead. In 2024 the 28-day
  error was 4.3 points and only 47% of outcomes fell inside the 80% band: the forecast followed the
  direction but trailed both the fast decline and the fast recovery. A "Model health" dashboard page tracks all of this daily.

### Why the model forecasts what it does
![SHAP contributions to the latest forecast](docs/figures/forecast-explanation.png)

Every forecast is broken down with SHAP (`TreeExplainer` on the median model, exact for trees;
[ADR 0017](docs/adr/0017-forecast-explainability.md)): today's level plus the typical change plus each input's
contribution equals the forecast. Stored daily in `hydro.gold.forecast_explanation`, with importance per horizon
in `forecast_feature_importance`, and shown on the Model health page.
- **Which inputs matter**: over all training days, the last week's change in storage explains 35% of the 7-day
  forecast; at 56 days the season explains 52%, storage today 17% and El Niño 14%.
- **The forecast made on 2026-12-19**: the dry season (−14.1 points) and El Niño (ONI 2.73, −3.5 points) account
  for the expected fall at 56 days.
- **What SHAP revealed about the model**: with inflows at about half of normal, the inflow inputs add +0.9 points
  at 28 days instead of pulling storage down. It is not an artefact of the method (interventional SHAP agrees,
  and the model alone predicts a larger fall the higher the 7-day inflows); in December the model learned that
  recent high inflows come before larger drawdowns. A candidate fix is a monotonic constraint on the inflow
  inputs, to be judged by the backtest before adoption.

## Dashboard
<p>
  <img alt="Share of days per risk level, by year" src="docs/figures/risk-by-year.png" width="49%">
  <img alt="Spot price vs scarcity price, monthly average" src="docs/figures/prices.png" width="49%">
</p>

The [public dashboard](https://ferserna95.github.io/colombia-hydro-risk/) is a static page that GitHub Actions rebuilds
every morning from Gold ([ADR 0019](docs/adr/0019-public-dashboard-on-github-pages.md)): one export with read-only
queries, checked before publishing, so a bad day leaves the previous page online.

The working view is an AI/BI dashboard on the Gold tables ([dashboards/hydro_risk.lvdash.json](dashboards/hydro_risk.lvdash.json)),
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

The spot price series keeps XM's final settlement, including the one-day 7,235 COP/kWh price of 2024-09-30 set
when the shortage statute was activated; the chart marks it.

## Quality
![Every data-quality check of the last 60 days](docs/figures/data-quality.png)

- **Data contracts** ([config/contracts.toml](config/contracts.toml)): required fields, physical value ranges and
  freshness per source. `python -m hydro_quality.contracts ./data/raw` fails when a source changes shape or goes stale.
- **Silver expectations**: rows that cannot be read are dropped; suspicious rows are kept and flagged. Every result
  is read from the pipeline event log into `gold.fct_pipeline_expectations` and kept after the log expires
  ([ADR 0018](docs/adr/0018-data-quality-visible.md)); a dbt seed labels each check, and a unit test keeps it in
  step with the pipeline code.
- **Freshness per source**: `gold.fct_source_freshness` compares each source's newest day with the delay it
  normally publishes with (XM 3 days, SIMEM 5, scarcity price 45, ONI 110). A SQL alert declared in the bundle
  emails the owner at 08:30 if a source is late or a check failed; the "Data quality" dashboard page shows both,
  with every check of the last 60 days.
- **Partial days**: XM publishes yesterday in pieces (at 06:00 on 2026-12-21, 6 of 24 reservoirs). Gold leaves
  out recent days with under 90% of reservoirs reporting until a later extraction completes them; the first
  automatic run caught this through the regression test below.
- **Pre-commit**: ruff, mypy, secret detection and commit-message checks, locally and in CI.
- **Tests**: pytest, including PySpark transforms on a local Spark session.
- **Continuous deployment** ([ADR 0016](docs/adr/0016-continuous-deployment.md)): CI lints, tests, parses dbt,
  validates Terraform and validates the Databricks bundle against the workspace. When it passes on `main`, one
  workflow deploys the bundle and another updates the Lambda code through OIDC. Infrastructure changes
  (`terraform apply`) stay manual and reviewed.
- **Gold tests** (dbt, 45 per run): keys, accepted values, reservoirs adding up to the national total every day,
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
databricks bundle run hydro_daily        # pipeline, dbt build of Gold (transform/), then forecast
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
src/hydro_site/        export of Gold for the public dashboard
site/                  public dashboard: static page and charts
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
