# 0015. Forecast monitoring: live error against the backtest, input drift, retraining on degradation

- Status: Accepted (amends [0012](0012-storage-forecast-with-mlflow.md))
- Date: 2026-12-20

## Context
ADR 0012 judges the model once, in a backtest at training time, and then scores every day. Nothing checks
whether the forecasts that are published turn out right, whether today's inputs look like anything the model
was trained on, or whether retraining should happen sooner than the weekly schedule. Forecasts are stored per day
since 2026-12-17, so a 7-day forecast can first be checked on 2026-12-24 and a 56-day one in February 2027.

## Decision
- **Hindcast**: each training run also stores the backtest's day-by-day predictions in
  `gold.forecast_hindcast` (2010 to the last full year, each year predicted only with earlier data, with the band
  widened by earlier years' errors as in ADR 0012). It is the reference the live error is compared with, and it
  gives the dashboard a track record from day one. It is labelled as a backtest everywhere it is shown.
- **Evaluation** (dbt, `fct_forecast_evaluation`): every stored forecast whose target date has a non-suspect
  observed level, with the error of the median and whether the observed level fell inside the 80% band. Live
  forecasts and the hindcast share the table, told apart by `source`.
- **Monitor** (dbt, `fct_forecast_monitor`, one row per horizon): over the last 90 days of live forecasts that
  matured, the number checked, MAE and band coverage, next to the hindcast's MAE and coverage. Status:
  - `collecting` while fewer than 20 forecasts matured;
  - `degraded` when live MAE exceeds 1.5 times the hindcast MAE, or, with 30 or more, coverage falls below 60%;
  - `ok` otherwise.
- **Input drift**: when scoring, each feature of the day is placed in the distribution of the data the `prod`
  model was trained on. Values below the 1st or above the 99th percentile are flagged in
  `gold.forecast_feature_drift`. Tree models cannot extrapolate, so a flagged input means the forecast rests on
  the edge of what the model has seen; the dashboard says so.
- **Retraining**: besides the weekly age rule, the forecast task retrains when any horizon is `degraded` and
  `prod` is at least a day old. The reason (`age`, `degraded`, `forced`, `no_prod`) is logged on the MLflow run.
  Promotion still requires positive skill at every horizon.
- A dashboard page shows the monitor, the error over time (hindcast and live) and today's drift flags.

## Consequences
- The project answers "how do you know the model still works" with tables that refresh every day.
- For the first weeks the live monitor says `collecting`; the hindcast carries the comparison until then.
- Thresholds are judgement calls sized to this series (hindcast MAE is 1 to 4.3 points from 7 to 56 days ahead);
  they live in one dbt model and can be tuned there.
- No extra compute: the hindcast comes from the backtest that training already runs, and the rest is SQL.
