"""Forecast task of hydro-daily (ADR 0012).

Arguments: catalog, the bundle's src/ folder, MLflow experiment path, retrain age in days, and optionally --force.
Retrains when the `prod` model is missing or older than the retrain age, or when the monitor (ADR 0015) reports a
degraded horizon; then scores the latest day with `@prod` and records how today's inputs compare with its training data.
"""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime


def main(argv: list[str]) -> None:
    catalog, src, experiment, retrain_days = argv[0], argv[1], argv[2], int(argv[3])
    force = "--force" in argv[4:]
    sys.path.insert(0, src)

    import mlflow
    from mlflow import MlflowClient
    from pyspark.sql import SparkSession

    from hydro_forecast import model as m

    spark = SparkSession.builder.getOrCreate()
    name = f"{catalog}.gold.storage_forecast"
    daily = spark.sql(
        "SELECT obs_date, level_fraction, inflow_gwh, inflow_hist_gwh, oni "
        f"FROM {catalog}.gold.fct_system_daily WHERE NOT level_is_suspect"
    ).toPandas()
    features = m.build_features(daily)

    mlflow.set_registry_uri("databricks-uc")
    mlflow.set_experiment(experiment)
    client = MlflowClient()

    prod = _alias(client, name, "prod")
    age_days = (time.time() - prod.creation_timestamp / 1000) / 86400 if prod else float("inf")
    reason = _retrain_reason(spark, catalog, force, prod is not None, age_days, retrain_days)
    if reason:
        _train(spark, client, catalog, name, src, features, m, reason)
    else:
        print(f"prod is version {prod.version}, {age_days:.1f} days old, monitor not degraded: no retraining")
    _score(spark, client, catalog, name, features, m)


def _retrain_reason(spark, catalog: str, force: bool, has_prod: bool, age_days: float, retrain_days: int) -> str:
    if force:
        return "forced"
    if not has_prod:
        return "no_prod"
    if age_days >= retrain_days:
        return "age"
    if age_days >= 1 and _degraded_horizons(spark, catalog):
        return "degraded"
    return ""


def _degraded_horizons(spark, catalog: str) -> list[int]:
    try:
        rows = spark.sql(f"SELECT horizon_days FROM {catalog}.gold.fct_forecast_monitor WHERE status = 'degraded'")
        return [r.horizon_days for r in rows.collect()]
    except Exception:  # the monitor does not exist before its first dbt build
        return []


def _alias(client, name: str, alias: str):
    try:
        return client.get_model_version_by_alias(name, alias)
    except Exception:  # no model or no alias yet
        return None


def _train(spark, client, catalog: str, name: str, src: str, features, m, reason: str) -> None:
    import mlflow
    import numpy as np
    import pandas as pd
    import sklearn

    from hydro_forecast.pyfunc import ForecastModel

    last_day = features["level"].last_valid_index()
    years = list(range(2010, last_day.year))
    widening: dict = {}
    hindcast: list = []
    bt = m.backtest(features, years, widening_out=widening, predictions_out=hindcast)
    summary = m.summarize(bt)
    forecaster = m.StorageForecaster(band_widening=widening).fit(features)

    with mlflow.start_run(run_name=f"train-{last_day:%Y-%m-%d}"):
        mlflow.set_tag("retrain_reason", reason)
        mlflow.log_params(
            {
                **m.MODEL_PARAMS,
                "horizons": ",".join(map(str, m.HORIZONS)),
                "quantiles": ",".join(map(str, m.QUANTILES)),
                "features": ",".join(m.FEATURES),
                "train_end": f"{last_day:%Y-%m-%d}",
                "backtest_years": f"{years[0]}-{years[-1]}",
            }
        )
        for r in summary.itertuples():
            h = r.horizon_days
            mlflow.log_metrics(
                {
                    f"mae_model_pp_h{h}": 100 * r.mae_model,
                    f"mae_persistence_pp_h{h}": 100 * r.mae_persistence,
                    f"mae_climatology_pp_h{h}": 100 * r.mae_climatology,
                    f"skill_h{h}": r.skill,
                    f"coverage80_raw_h{h}": r.coverage_80_raw,
                    f"coverage80_h{h}": r.coverage_80,
                    f"band_widening_pp_h{h}": 100 * widening.get(h, 0.0),
                }
            )
        mlflow.log_table(bt, "backtest_by_year.json")
        importance = m.feature_importance(forecaster, features)
        mlflow.log_table(importance, "feature_importance.json")
        example = features.dropna(subset=["level"]).tail(3)[m.FEATURES].reset_index()
        info = mlflow.pyfunc.log_model(
            name="model",
            python_model=ForecastModel(forecaster),
            code_paths=[f"{src}/hydro_forecast"],
            input_example=example,
            registered_model_name=name,
            pip_requirements=[
                f"scikit-learn=={sklearn.__version__}",
                f"pandas=={pd.__version__}",
                f"numpy=={np.__version__}",
            ],
        )

    version = info.registered_model_version
    promoted = bool((summary["skill"] > 0).all())
    client.set_registered_model_alias(name, "prod" if promoted else "challenger", version)
    for r in summary.itertuples():
        client.set_model_version_tag(name, version, f"skill_h{r.horizon_days}", f"{r.skill:.3f}")
    print(summary.to_string(index=False))
    print(f"version {version} {'promoted to prod' if promoted else 'kept as challenger (does not beat baselines)'}")

    out = summary.assign(model_version=str(version), promoted=promoted, trained_at=datetime.now(UTC))
    spark.createDataFrame(out).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(
        f"{catalog}.gold.forecast_backtest"
    )
    if promoted:  # the dashboard explains prod, so a challenger's importance is kept on its MLflow run only
        imp = importance.assign(model_version=str(version), trained_at=datetime.now(UTC))
        spark.createDataFrame(imp.astype({"horizon_days": "int32"})).write.mode("overwrite").option(
            "overwriteSchema", "true"
        ).saveAsTable(f"{catalog}.gold.forecast_feature_importance")
    hc = pd.concat(hindcast, ignore_index=True).assign(model_version=str(version), promoted=promoted)
    hc["as_of_date"] = hc["as_of_date"].dt.date
    hc["target_date"] = hc["target_date"].dt.date
    spark.createDataFrame(hc.astype({"horizon_days": "int32", "test_year": "int32"})).write.mode("overwrite").option(
        "overwriteSchema", "true"
    ).saveAsTable(f"{catalog}.gold.forecast_hindcast")


def _score(spark, client, catalog: str, name: str, features, m) -> None:
    import mlflow

    prod = _alias(client, name, "prod")
    if prod is None:
        print("no prod model yet: nothing scored")
        return
    model = mlflow.pyfunc.load_model(f"models:/{name}@prod")
    latest = features.dropna(subset=["level"]).tail(1)[m.FEATURES].reset_index()
    pred = model.predict(latest).rename(columns={"obs_date": "as_of_date"})
    pred["as_of_date"] = pred["as_of_date"].dt.date
    pred["target_date"] = pred["target_date"].dt.date
    pred["model_version"] = str(prod.version)
    pred["scored_at"] = datetime.now(UTC)

    table = f"{catalog}.gold.fct_storage_forecast"
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {table} (as_of_date DATE, horizon_days INT, target_date DATE, "
        "level_p10 DOUBLE, level_p50 DOUBLE, level_p90 DOUBLE, model_version STRING, scored_at TIMESTAMP) "
        "COMMENT 'National storage forecast per day it was made (ADR 0012); 80% band from p10 to p90.'"
    )
    spark.createDataFrame(pred.astype({"horizon_days": "int32"})).createOrReplaceTempView("new_forecast")
    spark.sql(
        f"MERGE INTO {table} t USING new_forecast n "
        "ON t.as_of_date = n.as_of_date AND t.horizon_days = n.horizon_days "
        "WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *"
    )
    print(pred.to_string(index=False))
    _record_explanation(spark, catalog, prod, model, features, m)
    _record_drift(spark, client, catalog, prod, features, m)


def _record_explanation(spark, catalog: str, prod, model, features, m) -> None:
    forecaster = model.unwrap_python_model().forecaster
    day = features["level"].last_valid_index()
    ex = m.explain(forecaster, features.loc[[day]])
    ex["as_of_date"] = ex["as_of_date"].dt.date
    ex["model_version"] = str(prod.version)
    table = f"{catalog}.gold.forecast_explanation"
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {table} (as_of_date DATE, horizon_days INT, input STRING, input_value DOUBLE, "
        "contribution DOUBLE, baseline_change DOUBLE, level DOUBLE, model_version STRING) "
        "COMMENT 'SHAP contribution of each input to the median forecast, in level fraction (ADR 0017).'"
    )
    spark.createDataFrame(ex.astype({"horizon_days": "int32"})).createOrReplaceTempView("new_explanation")
    spark.sql(
        f"MERGE INTO {table} t USING new_explanation n "
        "ON t.as_of_date = n.as_of_date AND t.horizon_days = n.horizon_days AND t.input = n.input "
        "WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *"
    )
    top = ex.loc[ex["horizon_days"] == 28].sort_values("contribution", key=abs, ascending=False).head(3)
    reasons = ", ".join(f"{r.input} {100 * r.contribution:+.1f} pp" for r in top.itertuples())
    print(f"28-day forecast, largest reasons: {reasons}")


def _record_drift(spark, client, catalog: str, prod, features, m) -> None:
    import pandas as pd

    train_end = client.get_run(prod.run_id).data.params.get("train_end")
    if not train_end:
        print("prod run has no train_end: drift not recorded")
        return
    day = features["level"].last_valid_index()
    drift = m.feature_drift(features, pd.Timestamp(train_end), day)
    drift.insert(0, "as_of_date", day.date())
    drift["model_version"] = str(prod.version)
    table = f"{catalog}.gold.forecast_feature_drift"
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {table} (as_of_date DATE, feature STRING, value DOUBLE, train_p01 DOUBLE, "
        "train_p99 DOUBLE, percentile DOUBLE, out_of_range BOOLEAN, model_version STRING) "
        "COMMENT 'Each forecast input placed in the prod model training distribution (ADR 0015).'"
    )
    spark.createDataFrame(drift).createOrReplaceTempView("new_drift")
    spark.sql(
        f"MERGE INTO {table} t USING new_drift n ON t.as_of_date = n.as_of_date AND t.feature = n.feature "
        "WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *"
    )
    flagged = drift.loc[drift["out_of_range"], "feature"].tolist()
    print(f"drift on {day:%Y-%m-%d}: {', '.join(flagged) if flagged else 'none'}")


if __name__ == "__main__":
    main(sys.argv[1:])
