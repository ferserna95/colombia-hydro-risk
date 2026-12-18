# 0012. National storage forecast: quantile gradient boosting, tracked in MLflow, judged against baselines

- Status: Accepted
- Date: 2026-12-17

## Context
The risk level says where the system is today. Operators, traders and analysts also ask where storage is heading in
the next weeks, when the dry season or an El Niño can push it toward the 40% and 30% thresholds. The data is one
national series since 2000 (about 9,800 days), so the question is less "which model" than "does any model beat the
simple answers": storage stays where it is (persistence), or moves as it usually does at this time of year
(climatology).

## Decision
- **Target**: national useful storage (`fct_system_daily.level_fraction`, suspect days removed) 7, 14, 28, 42 and
  56 days ahead. The models predict the change from today, then add today's level.
- **Features known on the forecast day only**: today's level and its 7- and 28-day change; inflows over the last
  7, 30 and 90 days as a share of XM's historical mean; the ONI lagged 60 days (NOAA publishes a 3-month season
  about a month after it ends); day of year as sine and cosine.
- **Model**: scikit-learn `HistGradientBoostingRegressor` with quantile loss, one model per horizon and quantile
  (10%, 50%, 90%), so each forecast comes with an 80% band.
- **Evaluation**: expanding-window backtest by calendar year (2010 to the last full year). For test year Y, training
  uses only rows whose target date is before Jan 1 of Y. Reported per horizon: MAE in percentage points for the model,
  persistence and climatology; skill = 1 - MAE(model) / MAE(best baseline); and the band's coverage.
- **Tracking and registry**: each training run logs parameters, backtest metrics and the backtest table to an MLflow
  experiment, and registers the model in Unity Catalog as `hydro.gold.storage_forecast`. The `prod` alias moves to a
  new version only if its skill is positive at every horizon; otherwise the version is tagged `challenger`.
- **Operation**: a `forecast` task at the end of `hydro-daily`. It retrains when `prod` is missing or older than 7 days,
  and every day scores the latest date with `@prod` into `hydro.gold.fct_storage_forecast`, keyed by
  (`as_of_date`, `horizon_days`), so past forecasts stay available to check against what happened.
- The experiment and the registered model are declared in the bundle; nothing is created by hand.

## Consequences
- Every forecast in the dashboard is traceable to a model version, its backtest and its training run.
- If the model stops beating the baselines, it is not promoted, and the dashboard keeps the last promoted version.
- Weekly retraining keeps the registry small (about 52 versions a year) and fits the Free Edition compute quota.
- Rainfall forecasts and IDEAM data are not used yet; they are the next candidates once their scope is decided.
- This is an analytical forecast from public data, not an operational forecast by XM.
