"""Features, baselines, quantile models and a leakage-safe yearly backtest for national storage.

Everything here is plain pandas and scikit-learn, so it is tested locally and runs unchanged on Databricks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HORIZONS = (7, 14, 28, 42, 56)
QUANTILES = (0.1, 0.5, 0.9)
FEATURES = [
    "level",
    "level_chg_7d",
    "level_chg_28d",
    "inflow_ratio_7d",
    "inflow_ratio_30d",
    "inflow_ratio_90d",
    "oni_known",
    "doy_sin",
    "doy_cos",
]
ONI_PUBLICATION_LAG_DAYS = 60
# Readable names for explanations (ADR 0017); the two calendar features add up to one "season" contribution.
INPUT_NAMES = {
    "level": "Storage today",
    "level_chg_7d": "Storage change, last 7 days",
    "level_chg_28d": "Storage change, last 28 days",
    "inflow_ratio_7d": "Inflows vs normal, 7 days",
    "inflow_ratio_30d": "Inflows vs normal, 30 days",
    "inflow_ratio_90d": "Inflows vs normal, 90 days",
    "oni_known": "El Nino index (ONI)",
    "doy_sin": "Season",
    "doy_cos": "Season",
}
# Features whose range can move outside the training data (day of year cannot).
DRIFT_FEATURES = [f for f in FEATURES if not f.startswith("doy_")]
MODEL_PARAMS = {"max_iter": 300, "learning_rate": 0.05, "max_leaf_nodes": 15, "min_samples_leaf": 40}


def build_features(daily: pd.DataFrame) -> pd.DataFrame:
    """One row per calendar day with features known on that day.

    ``daily`` has obs_date, level_fraction, inflow_gwh, inflow_hist_gwh and oni (suspect days already removed).
    Gaps of up to 7 days in the level are interpolated; longer gaps stay empty and those days are not used.
    """
    d = daily.assign(obs_date=pd.to_datetime(daily["obs_date"])).set_index("obs_date").sort_index()
    d = d[~d.index.duplicated(keep="last")].asfreq("D")
    level = d["level_fraction"].astype(float).interpolate(limit=7, limit_area="inside")

    def inflow_ratio(days: int) -> pd.Series:
        need = int(days * 0.8)
        got = d["inflow_gwh"].astype(float).rolling(days, min_periods=need).sum()
        normal = d["inflow_hist_gwh"].astype(float).rolling(days, min_periods=need).sum()
        return got / normal.where(normal > 0)

    doy = d.index.day_of_year.to_numpy()
    f = pd.DataFrame(index=d.index)
    f["level"] = level
    f["level_chg_7d"] = level - level.shift(7)
    f["level_chg_28d"] = level - level.shift(28)
    f["inflow_ratio_7d"] = inflow_ratio(7)
    f["inflow_ratio_30d"] = inflow_ratio(30)
    f["inflow_ratio_90d"] = inflow_ratio(90)
    f["oni_known"] = d["oni"].astype(float).ffill().shift(ONI_PUBLICATION_LAG_DAYS)
    f["doy_sin"] = np.sin(2 * np.pi * doy / 365.25)
    f["doy_cos"] = np.cos(2 * np.pi * doy / 365.25)
    f.index.name = "obs_date"
    return f


def target_change(features: pd.DataFrame, horizon: int) -> pd.Series:
    """Level ``horizon`` days later minus level today (NaN when the later day is unknown)."""
    return features["level"].shift(-horizon) - features["level"]


def climatology_change(train: pd.DataFrame, target: pd.Series, horizon: int) -> pd.Series:
    """Mean change over ``horizon`` days for each week of the year, from the training rows only.

    Rows whose later day falls in a gap of the history have no target and are left out.
    """
    target = target.reindex(train.index).dropna()
    week = (target.index.day_of_year - 1) // 7
    means = target.groupby(week).mean()
    return means.reindex(range(53)).interpolate(limit_direction="both")


@dataclass
class StorageForecaster:
    horizons: tuple[int, ...] = HORIZONS
    quantiles: tuple[float, ...] = QUANTILES
    params: dict = field(default_factory=lambda: dict(MODEL_PARAMS))
    models: dict = field(default_factory=dict)
    # Conformal widening of the p10-p90 band per horizon, learned from out-of-sample errors (see backtest).
    band_widening: dict = field(default_factory=dict)

    def fit(self, features: pd.DataFrame, before: pd.Timestamp | None = None) -> StorageForecaster:
        """Train on rows whose target date is known and, if ``before`` is set, earlier than ``before``."""
        from sklearn.ensemble import HistGradientBoostingRegressor

        self.models = {}
        for h in self.horizons:
            y = target_change(features, h)
            ok = y.notna() & features["level"].notna()
            if before is not None:
                ok &= features.index + pd.Timedelta(days=h) < before
            x, yy = features.loc[ok, FEATURES], y[ok]
            for q in self.quantiles:
                model = HistGradientBoostingRegressor(loss="quantile", quantile=q, random_state=0, **self.params)
                self.models[(h, q)] = model.fit(x, yy)
        return self

    def predict(self, features: pd.DataFrame) -> pd.DataFrame:
        """Long table: obs_date, horizon_days, target_date, level_p10/p50/p90 (quantiles sorted, clipped)."""
        rows = []
        x = features[FEATURES]
        base = features["level"].to_numpy()
        for h in self.horizons:
            preds = np.column_stack([self.models[(h, q)].predict(x) for q in self.quantiles])
            preds = np.sort(preds, axis=1) + base[:, None]
            widen = self.band_widening.get(h, 0.0)
            preds[:, 0] -= widen
            preds[:, -1] += widen
            preds = np.clip(preds, 0.0, 1.05)
            out = pd.DataFrame(preds, columns=[f"level_p{int(q * 100):02d}" for q in self.quantiles])
            out.insert(0, "target_date", features.index + pd.Timedelta(days=h))
            out.insert(0, "horizon_days", h)
            out.insert(0, "obs_date", features.index)
            rows.append(out)
        return pd.concat(rows, ignore_index=True)


def backtest(
    features: pd.DataFrame,
    years: list[int],
    horizons: tuple[int, ...] = HORIZONS,
    widening_out: dict | None = None,
    predictions_out: list | None = None,
) -> pd.DataFrame:
    """Expanding-window backtest: for each year, train on targets dated before Jan 1, test on that year.

    If ``widening_out`` is given, it receives per horizon the 80th percentile of all out-of-sample band misses:
    the conformal widening to apply to a model trained on all the data.
    If ``predictions_out`` is given, it receives one frame per year and horizon with the day-by-day forecasts
    (the hindcast), their band widened only with earlier years' errors, as a live forecast would have been.
    """
    results = []
    scores: dict[int, list[np.ndarray]] = {h: [] for h in horizons}
    for year in years:
        start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        fc = StorageForecaster(horizons=horizons).fit(features, before=start)
        test = features[(features.index >= start) & (features.index < end) & features["level"].notna()]
        if test.empty:
            continue
        pred = fc.predict(test)
        for h in horizons:
            actual = (test["level"] + target_change(features, h).reindex(test.index)).to_numpy()
            p = pred[pred["horizon_days"] == h]
            ok = ~np.isnan(actual)
            if not ok.any():
                continue
            train = features[(features.index + pd.Timedelta(days=h) < start) & features["level"].notna()]
            clim = climatology_change(train, target_change(features, h).reindex(train.index).dropna(), h)
            clim_pred = test["level"].to_numpy() + clim.reindex((test.index.day_of_year - 1) // 7).to_numpy()
            a = actual[ok]
            lo, hi = p["level_p10"].to_numpy()[ok], p["level_p90"].to_numpy()[ok]
            earlier = np.concatenate(scores[h]) if scores[h] else None
            widen = float(np.quantile(earlier, 0.8)) if earlier is not None else np.nan
            scores[h].append(np.maximum(lo - a, a - hi))
            if predictions_out is not None:
                w = 0.0 if np.isnan(widen) else widen
                predictions_out.append(
                    pd.DataFrame(
                        {
                            "as_of_date": test.index,
                            "horizon_days": h,
                            "target_date": test.index + pd.Timedelta(days=h),
                            "level_p10": np.clip(p["level_p10"].to_numpy() - w, 0.0, 1.05),
                            "level_p50": p["level_p50"].to_numpy(),
                            "level_p90": np.clip(p["level_p90"].to_numpy() + w, 0.0, 1.05),
                            "test_year": year,
                        }
                    )
                )
            results.append(
                {
                    "year": year,
                    "horizon_days": h,
                    "n_days": int(ok.sum()),
                    "mae_model": float(np.mean(np.abs(p["level_p50"].to_numpy()[ok] - a))),
                    "mae_persistence": float(np.mean(np.abs(test["level"].to_numpy()[ok] - a))),
                    "mae_climatology": float(np.mean(np.abs(clim_pred[ok] - a))),
                    "coverage_80_raw": float(np.mean((a >= lo) & (a <= hi))),
                    # Band widened with errors from earlier test years only; NaN for the first year.
                    "coverage_80": float(np.mean((a >= lo - widen) & (a <= hi + widen)))
                    if earlier is not None
                    else np.nan,
                    "band_widening": widen,
                }
            )
    if widening_out is not None:
        for h in horizons:
            if scores[h]:
                widening_out[h] = float(np.quantile(np.concatenate(scores[h]), 0.8))
    return pd.DataFrame(results)


def summarize(bt: pd.DataFrame) -> pd.DataFrame:
    """Day-weighted metrics per horizon, with skill against the better of the two baselines."""

    def weighted(col: str) -> pd.Series:
        d = bt.dropna(subset=[col])
        return (d[col] * d["n_days"]).groupby(d["horizon_days"]).sum() / d.groupby("horizon_days")["n_days"].sum()

    cols = ["mae_model", "mae_persistence", "mae_climatology", "coverage_80_raw", "coverage_80"]
    g = pd.DataFrame({c: weighted(c) for c in cols})
    g["n_days"] = bt.groupby("horizon_days")["n_days"].sum()
    g["skill"] = 1 - g["mae_model"] / g[["mae_persistence", "mae_climatology"]].min(axis=1)
    return g.reset_index()


def feature_drift(features: pd.DataFrame, train_end: pd.Timestamp, day: pd.Timestamp) -> pd.DataFrame:
    """Place each drift-prone feature of ``day`` in the distribution of the training rows (up to ``train_end``).

    A value below the 1st or above the 99th training percentile is flagged: tree models cannot extrapolate, so the
    forecast then rests on the edge of what the model has seen.
    """
    train = features.loc[features.index <= train_end, DRIFT_FEATURES]
    today = features.loc[day, DRIFT_FEATURES]
    rows = []
    for f in DRIFT_FEATURES:
        ref = train[f].dropna()
        value = today[f]
        lo, hi = float(ref.quantile(0.01)), float(ref.quantile(0.99))
        rows.append(
            {
                "feature": f,
                "value": float(value) if pd.notna(value) else np.nan,
                "train_p01": lo,
                "train_p99": hi,
                "percentile": float((ref < value).mean()) if pd.notna(value) else np.nan,
                "out_of_range": bool(pd.notna(value) and (value < lo or value > hi)),
            }
        )
    return pd.DataFrame(rows)


def _median_shap(fc: StorageForecaster, h: int, x: pd.DataFrame) -> tuple[np.ndarray, float]:
    import shap

    explainer = shap.TreeExplainer(fc.models[(h, 0.5)])
    values = np.asarray(explainer.shap_values(x[FEATURES]))
    return values, float(np.ravel(explainer.expected_value)[0])


def _by_input(values: np.ndarray) -> pd.DataFrame:
    """Sum SHAP columns that share a readable name (the two season features)."""
    return pd.DataFrame(values, columns=[INPUT_NAMES[f] for f in FEATURES]).T.groupby(level=0, sort=False).sum().T


def explain(fc: StorageForecaster, rows: pd.DataFrame) -> pd.DataFrame:
    """Why the median forecast of each row and horizon is what it is (SHAP, ADR 0017).

    One row per day, horizon and input: the input's value and its contribution to the predicted change, both
    in level fraction. level + baseline + sum(contributions) equals the median model's forecast.
    """
    out = []
    for h in fc.horizons:
        values, baseline = _median_shap(fc, h, rows)
        contrib = _by_input(values)
        for i, day in enumerate(rows.index):
            raw = rows.loc[day]
            shown = {name: raw[f] for f, name in INPUT_NAMES.items() if name != "Season"}
            shown["Season"] = float(day.dayofyear)
            for name in contrib.columns:
                out.append(
                    {
                        "as_of_date": day,
                        "horizon_days": h,
                        "input": name,
                        "input_value": float(shown[name]) if pd.notna(shown[name]) else np.nan,
                        "contribution": float(contrib.iloc[i][name]),
                        "baseline_change": baseline,
                        "level": float(raw["level"]),
                    }
                )
    return pd.DataFrame(out)


def feature_importance(fc: StorageForecaster, features: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute SHAP contribution per horizon and input over the days the model can be trained on."""
    rows = features.dropna(subset=["level"])
    out = []
    for h in fc.horizons:
        values, _ = _median_shap(fc, h, rows)
        mean_abs = _by_input(np.abs(values)).mean()
        share = mean_abs / mean_abs.sum()
        for name in mean_abs.index:
            out.append(
                {
                    "horizon_days": h,
                    "input": name,
                    "mean_abs_contribution": float(mean_abs[name]),
                    "share": float(share[name]),
                }
            )
    return pd.DataFrame(out)
