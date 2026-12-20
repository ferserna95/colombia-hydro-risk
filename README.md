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

![Risk today: high, as of 16 Dec 2026](docs/figures/risk-status.png)
![National reservoir storage since 2000, lowest 28.6% on 18 Apr 2024](docs/figures/level-history.png)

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

    subgraph DBX["Databricks Free Edition: job hydro-daily, 07:00 Bogotá, $0"]
        ING["<b>Extract</b><br/>Python, last 10 days"]
        VOL[("<b>Raw</b><br/>JSON in a volume")]
        BR["<b>Bronze</b><br/>Auto Loader"]
        SI["<b>Silver</b><br/>Lakeflow + expectations"]
        GO["<b>Gold</b><br/>dbt, 38 tests<br/>daily risk level"]
        FC["<b>Forecast</b><br/>1 to 8 weeks<br/>MLflow, model @prod"]
        ING --> VOL --> BR --> SI --> GO --> FC
    end

    DASH["<b>AI/BI dashboard</b><br/>risk, history,<br/>outlook"]
    GEN["<b>Genie</b><br/>questions in<br/>plain language"]

    GHA["<b>GitHub Actions</b><br/>CI on every push"]
    AWS["<b>AWS</b>, Terraform<br/>Lambda 06:00 → S3<br/>archive, Athena SQL"]

    XM --> ING
    SIMEM --> ING
    NOAA --> ING
    GO --> GEN
    GO --> DASH
    FC --> DASH
    GHA -. tests .-> DBX
    XM --> AWS
    SIMEM --> AWS
    NOAA --> AWS
    AWS -. "next: feed<br/>the volume" .-> VOL

    classDef source fill:#EEF4FB,stroke:#0072B2,color:#1B2733
    classDef raw fill:#F4F1EC,stroke:#8C7B66,color:#1B2733
    classDef bronze fill:#F6E3D1,stroke:#B0703A,color:#1B2733
    classDef silver fill:#ECEFF2,stroke:#8592A0,color:#1B2733
    classDef gold fill:#FBEFC8,stroke:#C9A227,color:#1B2733
    classDef ml fill:#FDE7D6,stroke:#D55E00,color:#1B2733
    classDef use fill:#E3F2EC,stroke:#009E73,color:#1B2733
    classDef aws fill:#FFF4E5,stroke:#FF9900,color:#1B2733
    class XM,SIMEM,NOAA source
    class AWS aws
    class ING,VOL raw
    class BR bronze
    class SI silver
    class GO gold
    class FC ml
    class DASH,GEN use
    class GHA silver
```
Solid boxes and arrows run every day; dashed ones are ready but not running yet. Colors follow the lakehouse layers.

- **Today the daily extraction runs inside Databricks**: the `hydro-daily` job (07:00 Bogotá) extracts XM, SIMEM and
  NOAA into the volume, refreshes Bronze/Silver and rebuilds Gold ([ADR 0011](docs/adr/0011-daily-extraction-in-databricks-job.md)).
- **AWS keeps the long-term raw archive**, outside the Databricks workspace: EventBridge Scheduler runs a Lambda
  every morning that lands XM, SIMEM and NOAA in S3 (versioned, encrypted, TLS-only), and Athena queries the raw
  JSON through the Glue Data Catalog with a 1 GiB per-query scan limit. IAM roles are least-privilege, GitHub
  Actions deploys through OIDC (no stored keys), and a $1 budget alerts on any spend. All of it is Terraform
  ([infra/aws](infra/aws/README.md)); deployed 2026-12-20, expected cost about $0.02/month. Once a Databricks token
  is stored in SSM the Lambda also feeds the volume and the extraction task leaves the Databricks job.
- **Databricks Free Edition** does the processing and analytics. **GitHub Actions** runs CI and deploys the Lambda.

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

## Dashboard
<p>
  <img alt="Share of days per risk level, by year" src="docs/figures/risk-by-year.png" width="49%">
  <img alt="Spot price vs scarcity price, monthly average" src="docs/figures/prices.png" width="49%">
</p>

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
