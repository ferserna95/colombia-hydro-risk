# 0017. Explain each forecast with SHAP

- Status: Accepted (amends [0012](0012-storage-forecast-with-mlflow.md))
- Date: 2026-12-21

## Context
The forecast says where national storage is heading and how sure it is (ADR 0012), and the monitor says
whether it still works (ADR 0015). It does not say why. A planner who reads "28 days ahead: 55%" needs to know
whether that comes from today's level, from weak inflows or from El Niño, and a reviewer needs to see that the
model leans on inputs that make physical sense.

## Decision
- **SHAP on the median model.** `shap.TreeExplainer` on the p50 gradient-boosting model of each horizon. The
  decomposition is exact for trees: today's level, plus the baseline change, plus the contributions, equals
  the median forecast before the band is applied. Contributions are in storage percentage points.
- **Readable inputs.** The two calendar features (`doy_sin`, `doy_cos`) are added up into one "season"
  contribution; SHAP values are additive, so the sum is exact.
- **Two tables, written by the forecast task:**
  - `gold.forecast_explanation`: every scored day, horizon and input, with its value and contribution (merged
    daily, so history accumulates).
  - `gold.forecast_feature_importance`: mean absolute contribution per horizon and input over all training
    days, written when a new version is promoted (logged on the MLflow run too).
- **Dashboard**: the Model health page shows why the latest forecast moved and which inputs matter at each
  horizon.
- **Dependency**: `shap` (MIT) in the forecast job environment and in the dev extras. It is used only for
  explanation; the registered model does not need it to predict.

## Consequences
- Every forecast can be read as a sum of reasons, and the importance table is a sanity check on the model.
- SHAP explains the model, not the hydrology: a large contribution means the model relies on that input, not
  that the input causes the change.
- The p50 is sorted against p10 and p90 before publishing; in the rare case quantiles cross, the published
  median can differ slightly from the explained one.
- A few seconds more per run (TreeExplainer on about 10,000 training days, once per retraining).
