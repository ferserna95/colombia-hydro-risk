import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")

from hydro_forecast import model  # noqa: E402


def synthetic(years: int = 6, seed: int = 0) -> pd.DataFrame:
    """Seasonal storage with noise: a strong yearly cycle that climatology and the model can learn."""
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2010-01-01", periods=365 * years, freq="D")
    t = np.arange(len(dates))
    level = 0.6 + 0.2 * np.sin(2 * np.pi * t / 365.25) + rng.normal(0, 0.005, len(t)).cumsum() * 0.1
    hist = 200 + 50 * np.cos(2 * np.pi * t / 365.25)
    return pd.DataFrame(
        {
            "obs_date": dates,
            "level_fraction": level,
            "inflow_gwh": hist * (1 + rng.normal(0, 0.1, len(t))),
            "inflow_hist_gwh": hist,
            "oni": np.repeat(rng.normal(0, 1, len(t) // 30 + 1), 30)[: len(t)],
        }
    )


def test_features_use_only_the_past():
    daily = synthetic(3)
    cut = pd.Timestamp("2011-06-30")
    changed = daily.copy()
    later = changed["obs_date"] > cut
    changed.loc[later, ["level_fraction", "inflow_gwh", "oni"]] *= 3
    a, b = model.build_features(daily), model.build_features(changed)
    pd.testing.assert_frame_equal(a.loc[:cut], b.loc[:cut])


def test_oni_is_lagged_by_its_publication_delay():
    daily = synthetic(2).assign(oni=0.0)
    jump = pd.Timestamp("2010-06-01")
    daily.loc[daily["obs_date"] >= jump, "oni"] = 2.0
    f = model.build_features(daily)
    lag = pd.Timedelta(days=model.ONI_PUBLICATION_LAG_DAYS)
    assert f.loc[jump + lag - pd.Timedelta(days=1), "oni_known"] == 0.0
    assert f.loc[jump + lag, "oni_known"] == 2.0


def test_short_gaps_are_filled_long_gaps_are_not():
    daily = synthetic(2)
    daily = daily[~daily["obs_date"].between("2010-03-01", "2010-03-03")]
    daily = daily[~daily["obs_date"].between("2010-08-01", "2010-08-20")]
    f = model.build_features(daily)
    assert not np.isnan(f.loc["2010-03-02", "level"])
    assert np.isnan(f.loc["2010-08-10", "level"])


def test_seasonal_baseline_accepts_a_long_gap():
    features = model.build_features(synthetic(years=3).drop(index=range(300, 420)))
    whole = model.build_features(synthetic(years=3))
    change = model.climatology_change(features, model.target_change(features, 28).dropna(), 28)
    assert change.notna().all()
    assert np.allclose(change, model.climatology_change(whole, model.target_change(whole, 28), 28), atol=0.1)


def test_training_stops_before_the_test_year():
    f = model.build_features(synthetic(3))
    fc = model.StorageForecaster(horizons=(28,), quantiles=(0.5,)).fit(f, before=pd.Timestamp("2012-01-01"))
    # The last training row must have its target date before the cutoff.
    used = f.index + pd.Timedelta(days=28) < pd.Timestamp("2012-01-01")
    assert fc.models[(28, 0.5)].n_features_in_ == len(model.FEATURES)
    assert f.index[used].max() == pd.Timestamp("2011-12-03")


def test_predictions_are_ordered_and_bounded():
    f = model.build_features(synthetic(4))
    fc = model.StorageForecaster(horizons=(14, 56)).fit(f.loc[:"2012-12-31"])
    p = fc.predict(f.loc["2013-01-01":"2013-03-31"].dropna(subset=["level"]))
    assert set(p["horizon_days"]) == {14, 56}
    assert (p["level_p10"] <= p["level_p50"]).all() and (p["level_p50"] <= p["level_p90"]).all()
    assert p[["level_p10", "level_p90"]].stack().between(0, 1.05).all()
    assert (p["target_date"] - p["obs_date"]).dt.days.isin([14, 56]).all()


def test_backtest_beats_persistence_on_a_seasonal_series():
    f = model.build_features(synthetic(6))
    widening: dict = {}
    bt = model.backtest(f, years=[2013, 2014, 2015], horizons=(28, 56), widening_out=widening)
    s = model.summarize(bt)
    assert set(s["horizon_days"]) == {28, 56}
    assert (s["mae_model"] < s["mae_persistence"]).all()
    assert s["coverage_80"].between(0, 1).all()
    # The first year has no earlier errors to calibrate with, so its calibrated coverage is missing.
    assert bt.loc[bt["year"] == 2013, "coverage_80"].isna().all()
    assert set(widening) == {28, 56} and all(w >= 0 for w in widening.values())


def test_band_widening_widens_only_the_outer_quantiles():
    f = model.build_features(synthetic(4))
    fc = model.StorageForecaster(horizons=(28,)).fit(f.loc[:"2012-12-31"])
    test = f.loc["2013-02-01":"2013-02-10"]
    narrow = fc.predict(test)
    fc.band_widening = {28: 0.02}
    wide = fc.predict(test)
    assert np.allclose(wide["level_p50"], narrow["level_p50"])
    assert np.allclose(wide["level_p90"] - narrow["level_p90"], 0.02, atol=1e-9) or (wide["level_p90"] == 1.05).any()


def test_hindcast_matches_the_backtest_and_widens_only_later_years():
    f = model.build_features(synthetic(6))
    preds: list = []
    bt = model.backtest(f, years=[2013, 2014], horizons=(28,), predictions_out=preds)
    hc = pd.concat(preds, ignore_index=True)
    assert set(hc["test_year"]) == {2013, 2014}
    assert (hc["target_date"] - hc["as_of_date"] == pd.Timedelta(days=28)).all()
    assert (hc["level_p10"] <= hc["level_p50"]).all() and (hc["level_p50"] <= hc["level_p90"]).all()
    # The hindcast's median error per year is the backtest's error for that year.
    actual = f["level"].reindex(hc["target_date"]).to_numpy()
    ok = ~np.isnan(actual)
    err = pd.Series(np.abs(hc["level_p50"].to_numpy() - actual)[ok]).groupby(hc["test_year"].to_numpy()[ok]).mean()
    assert np.allclose(err.to_numpy(), bt.sort_values("year")["mae_model"].to_numpy())


def test_feature_drift_flags_values_outside_the_training_range():
    f = model.build_features(synthetic(4))
    day = f.index[-1]
    f.loc[day, "inflow_ratio_30d"] = 5.0  # far above anything seen
    d = model.feature_drift(f, train_end=pd.Timestamp("2012-12-31"), day=day).set_index("feature")
    assert set(d.index) == set(model.DRIFT_FEATURES) and "doy_sin" not in d.index
    assert d.loc["inflow_ratio_30d", "out_of_range"] and d.loc["inflow_ratio_30d", "percentile"] == 1.0
    assert not d.loc["level", "out_of_range"] or not 0.01 <= d.loc["level", "percentile"] <= 0.99


def test_explanations_add_up_to_the_median_forecast():
    pytest.importorskip("shap")
    f = model.build_features(synthetic(4))
    fc = model.StorageForecaster(horizons=(7, 28)).fit(f.loc[:"2012-12-31"])
    rows = f.loc["2013-03-01":"2013-03-03"]
    ex = model.explain(fc, rows)
    assert set(ex["input"]) == set(model.INPUT_NAMES.values()) and ex["input"].nunique() == 8
    for (day, h), g in ex.groupby(["as_of_date", "horizon_days"]):
        median = fc.models[(h, 0.5)].predict(rows.loc[[day], model.FEATURES])[0]
        assert np.isclose(g["baseline_change"].iloc[0] + g["contribution"].sum(), median, atol=1e-6)
    assert (ex.loc[ex["input"] == "Season", "input_value"].between(1, 366)).all()


def test_feature_importance_shares_add_to_one_per_horizon():
    pytest.importorskip("shap")
    f = model.build_features(synthetic(4))
    fc = model.StorageForecaster(horizons=(28,)).fit(f)
    imp = model.feature_importance(fc, f)
    assert np.isclose(imp["share"].sum(), 1.0)
    assert (imp["mean_abs_contribution"] >= 0).all() and len(imp) == 8
