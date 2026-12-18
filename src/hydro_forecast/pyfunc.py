"""MLflow wrapper so the registered model takes a plain table: obs_date plus the feature columns."""

from __future__ import annotations

import mlflow.pyfunc
import pandas as pd

from hydro_forecast.model import FEATURES, StorageForecaster


class ForecastModel(mlflow.pyfunc.PythonModel):
    def __init__(self, forecaster: StorageForecaster) -> None:
        self.forecaster = forecaster

    def predict(self, context, model_input: pd.DataFrame, params=None) -> pd.DataFrame:  # noqa: ARG002
        df = model_input.assign(obs_date=pd.to_datetime(model_input["obs_date"])).set_index("obs_date")
        return self.forecaster.predict(df[FEATURES])
