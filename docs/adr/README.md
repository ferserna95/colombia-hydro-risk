# Architecture Decision Records

Short records of the decisions that shape this project: the context, what was decided, and what it costs.
Format: [Michael Nygard's ADR template](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions).
A decision is never edited after it is accepted; a new ADR supersedes it.

| # | Decision | Status |
|---|----------|--------|
| [0001](0001-zero-cost-stack.md) | Zero-cost stack: Databricks Free Edition and GitHub Actions | Amended by 0008 |
| [0002](0002-extract-outside-databricks.md) | Extract in GitHub Actions, land raw files in a Unity Catalog volume | Accepted |
| [0003](0003-raw-envelopes-and-idempotent-windows.md) | Keep raw responses in envelopes, one file per calendar-month window | Accepted |
| [0004](0004-medallion-with-expectations.md) | Medallion layers with expectations that warn before they drop | Accepted |
| [0005](0005-sources-of-truth.md) | XM for history since 2000, SIMEM for operating limits and prices | Accepted |
| [0006](0006-data-contracts.md) | Data contracts and freshness checks on raw files | Accepted |
| [0007](0007-sole-author-guardrails.md) | Pre-commit guardrails enforced locally and in CI | Accepted |
| [0008](0008-aws-at-near-zero-cost.md) | AWS for ingestion and the raw archive, at near-zero cost | Accepted |
| [0009](0009-lakeflow-pipeline-and-bundles.md) | One Lakeflow pipeline for Bronze and Silver, deployed as an Asset Bundle | Accepted |
| [0010](0010-gold-with-dbt.md) | Gold layer in dbt, run by one daily Databricks job | Accepted |
| [0011](0011-daily-extraction-in-databricks-job.md) | Daily extraction runs as the first task of the Databricks job | Accepted |
| [0012](0012-storage-forecast-with-mlflow.md) | National storage forecast: quantile gradient boosting, tracked in MLflow, judged against baselines | Accepted |
| [0013](0013-ideam-rain-in-reservoir-basins.md) | IDEAM rain in the reservoir basins is not integrated (measured coverage and value) | Rejected |
| [0014](0014-aws-lambda-is-the-single-ingestion.md) | The AWS Lambda is the single daily ingestion; alarm on failures, dbt test on stale data | Accepted |
| [0015](0015-forecast-monitoring.md) | Forecast monitoring: live error against the backtest, input drift, retraining on degradation | Accepted |
| [0016](0016-continuous-deployment.md) | Continuous deployment from main: bundle validated in CI and deployed after it passes; Lambda code via OIDC | Accepted |
| [0017](0017-forecast-explainability.md) | Explain each forecast with SHAP: contributions per input and importance per horizon | Accepted |
| [0018](0018-data-quality-visible.md) | Data quality you can see: expectations and freshness as tables, a daily alert and a dashboard page | Accepted |
| [0019](0019-public-dashboard-on-github-pages.md) | A public dashboard on GitHub Pages: a static page rebuilt daily from Gold | Accepted |
| [0020](0020-days-that-cover-part-of-the-system.md) | Days that cover only part of the system are marked as suspect | Accepted |
