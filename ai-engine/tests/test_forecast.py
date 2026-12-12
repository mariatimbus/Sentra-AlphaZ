"""Forecasting: causality, split, horizons, fallbacks and offline use. Uses
hand-made series and rows of the committed crowd data; nothing is generated."""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from sentra_ai.crowd import forecast, forecast_experiment, synthetic
from sentra_ai.crowd.density import MAX_PEOPLE, Observation
from sentra_ai.crowd.forecast import (
    BASELINE, HISTORY_POINTS, Forecaster, features, forecast_zone, linear_predictor,
    load_forecaster,
)

START = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


def history(counts, *, capacity=200, step_s=60, source="staff_observation"):
    return [Observation("s", "z", START + timedelta(seconds=i * step_s), c, 100.0, capacity,
                        source) for i, c in enumerate(counts)]


def run(counts, forecaster=BASELINE, **kwargs):
    series = history(counts, **kwargs)
    return forecast_zone(series, series[-1].observed_at, forecaster)


def constant_model(change):
    return Forecaster("linear_regression", "test-model", lambda row: [change] * 3,
                      (0.1, 0.2, 0.3))


# --- causality and split -------------------------------------------------------

def test_features_and_samples_never_use_the_future():
    rows = [r for r in synthetic.load()
            if r["scenario_id"] == "syn-concert_peak-1" and r["zone_id"] == "syn-merch"]
    changed = [dict(r) for r in rows]
    for r in changed[100:]:
        r["people_count"] += 999
    before, after = (forecast_experiment.samples(v) for v in (rows, changed))
    cut = 100 - (HISTORY_POINTS - 1)  # samples whose "now" is before minute 100
    assert (before["x"][:cut] == after["x"][:cut]).all()
    assert (before["linear_trend"][:cut] == after["linear_trend"][:cut]).all()
    assert (before["y"][:cut] != after["y"][:cut]).any()  # only the targets moved


def test_labels_and_identifiers_are_not_features():
    assert not any(word in name for name in forecast.FEATURE_NAMES
                   for word in ("scenario", "zone", "type", "time", "area"))
    assert len(features([10] * 16, 100)) == len(forecast.FEATURE_NAMES)
    with pytest.raises(ValueError):
        features([10] * 15, 100)


def test_observations_after_the_forecast_time_are_ignored():
    series = history(list(range(0, 400, 10)))
    at = series[19].observed_at
    assert forecast_zone(series, at) == forecast_zone(series[:20], at)
    nothing = forecast_zone(series, START - timedelta(minutes=1))
    assert (nothing.quality, nothing.horizons, nothing.people_count) == ("unknown", (), None)


def test_the_split_is_by_whole_scenario():
    ids = {r["scenario_id"] for r in synthetic.load()}
    development = {i for i in ids if i.endswith("-1")}
    held_out = {i for i in ids if i.endswith("-2")}
    assert len(development) == len(held_out) == 5 and development | held_out == ids


# --- forecasts and fallbacks ------------------------------------------------------

def test_three_horizons_with_targets_and_trend():
    result = run([10, 20, 30, 40, 50, 60])
    assert [h.horizon_minutes for h in result.horizons] == [5, 10, 15]
    assert [h.estimated_count for h in result.horizons] == [110, 160, 210]
    assert result.horizons[0].target_at == result.observed_at + timedelta(minutes=5)
    assert (result.method, result.value_kind, result.count_basis, result.simulation) == (
        "linear_trend", "forecast", "observed", False)
    assert result.horizons[2].over_capacity and result.horizons[2].over_capacity_by == 10
    assert result.uncertainty is None and result.horizons[0].interval_low is None


def test_predictions_are_never_negative_nor_capped():
    falling = run([60, 40, 20, 5])
    assert [h.estimated_count for h in falling.horizons] == [0, 0, 0]
    rising = run([100] * 16, constant_model(5.0), source="synthetic")
    assert rising.horizons[0].estimated_count == 1100
    assert rising.horizons[0].occupancy_ratio == 5.5 and rising.simulation is True
    assert rising.horizons[0].interval_low == 1080 and rising.horizons[0].interval_high == 1120


def test_missing_capacity_gives_counts_but_no_occupancy_and_no_model():
    result = run([100] * 15 + [100], constant_model(0.5), capacity=None)
    assert result.method == "linear_trend"
    first = result.horizons[0]
    assert (first.estimated_count, first.occupancy_ratio, first.over_capacity,
            first.interval_low) == (100, None, None, None)


@pytest.mark.parametrize("counts,step,method", [
    ([10] * 16, 60, "linear_regression"),
    ([10] * 15, 60, "linear_trend"),  # too short for the model
    ([10] * 16, 120, "linear_trend"),  # not one-minute data
    ([10], 60, "persistence"),  # too short for a trend
    ([10, 12], 1, "persistence"),  # seconds apart
])
def test_insufficient_history_falls_back(counts, step, method):
    assert run(counts, constant_model(0.0), step_s=step).method == method


def test_persistence_can_be_the_selected_method():
    result = run([10, 20, 30], Forecaster("persistence", "v", None, (0.0, 0.0, 0.0)))
    assert (result.method, result.horizons[2].estimated_count) == ("persistence", 30)


def test_stale_data_is_not_extrapolated():
    series = history([10, 20, 30])
    result = forecast_zone(series, series[-1].observed_at + timedelta(seconds=91))
    assert result.quality == "stale" and result.method is None
    assert [h.estimated_count for h in result.horizons] == [None, None, None]
    fresh = forecast_zone(series, series[-1].observed_at + timedelta(seconds=90))
    assert fresh.quality == "known"


def test_earliest_utc_has_valid_forecast_targets():
    at = datetime.min.replace(tzinfo=timezone.utc)
    reading = Observation("s", "z", at, 105, None, 100, "synthetic")
    result = forecast_zone([reading], at)
    assert (result.quality, result.method) == ("known", "persistence")
    assert [p.target_at for p in result.horizons] == [
        at + timedelta(minutes=h) for h in (5, 10, 15)]
    assert all(p.estimated_count == 105 and p.over_capacity for p in result.horizons)


@pytest.mark.parametrize(("minutes_before_latest", "age_seconds", "quality"), [
    (0, 0, "unknown"),
    (12, 0, "unknown"),  # The first two targets fit, but the complete set does not.
    (12, 91, "stale"),
])
def test_unrepresentable_forecast_targets_are_unavailable(minutes_before_latest, age_seconds, quality):
    at = datetime.max.replace(tzinfo=timezone.utc) - timedelta(minutes=minutes_before_latest)
    reading = Observation("s", "z", at, 20, None, 100, "synthetic")
    result = forecast_zone([reading], at + timedelta(seconds=age_seconds))
    assert (result.quality, result.method, result.horizons) == (quality, None, ())
    assert result.observed_at == at and result.people_count == 20
    assert "UTC range" in result.note


def test_out_of_range_projection_uses_persistence_after_trend():
    result = run([MAX_PEOPLE - 100 + i for i in range(16)], constant_model(1e308))
    assert result.method == "linear_trend"
    assert result.horizons[-1].estimated_count == MAX_PEOPLE - 70
    result = run([MAX_PEOPLE - 15 + i for i in range(16)], constant_model(1e308))
    assert result.method == "persistence"
    assert all(p.estimated_count == MAX_PEOPLE and p.interval_high is None for p in result.horizons)


def test_unrepresentable_empirical_interval_does_not_remove_point_forecast():
    model = Forecaster("persistence", "test", None, (1e308, 0.1, 0.2))
    result = run([20], model, capacity=100)
    assert [(p.estimated_count, p.interval_low, p.interval_high) for p in result.horizons] == [
        (20, None, None), (20, 10, 30), (20, 0, 40)]


def test_non_finite_model_output_falls_back_to_trend():
    result = run([10] * 16, constant_model(float("nan")))
    assert result.method == "linear_trend"
    assert [h.estimated_count for h in result.horizons] == [10, 10, 10]
    assert all(h.interval_high is None for h in result.horizons)


def test_naive_times_are_rejected():
    with pytest.raises(ValueError):
        forecast_zone(history([1]), datetime(2030, 1, 1))


# --- configuration, selection and reproducibility --------------------------------

def test_an_unusable_configuration_falls_back_to_the_baseline(tmp_path):
    assert load_forecaster(tmp_path / "missing.json") == BASELINE
    path = tmp_path / "forecast.json"
    good = {"method": "linear_regression", "model_version": "v",
            "features": list(forecast.FEATURE_NAMES), "horizons": [5, 10, 15],
            "interval_90_share": [0.1, 0.1, 0.1],
            "coefficients": [[0.0] * 9] * 3, "intercepts": [0.5] * 3}
    path.write_text(json.dumps(good), encoding="utf-8")
    assert load_forecaster(path).method == "linear_regression"
    for bad in ({"method": "magic"}, {"features": []}, {"interval_90_share": [-1, 0, 0]},
                {"method": "random_forest", "artifact_sha256": "0"}):
        path.write_text(json.dumps({**good, **bad}), encoding="utf-8")
        assert load_forecaster(path) == BASELINE
    assert linear_predictor([[1.0] * 9] * 3, [0, 1, 2])([1.0] * 9) == [9, 10, 11]


def test_policy_keeps_the_baseline_unless_ml_is_reliably_better():
    def report(value):
        return {"horizons": {str(h): {"mae_share": value} for h in (5, 10, 15)}}

    methods = {"persistence": report(0.10), "linear_trend": report(0.12),
               "linear_regression": report(0.098), "random_forest": report(0.05)}
    folds = {"persistence": [0.1] * 5, "linear_regression": [0.098] * 5,
             "random_forest": [0.05, 0.05, 0.05, 0.2, 0.2]}
    assert forecast_experiment.select(methods, folds)[0] == "persistence"
    folds["random_forest"] = [0.05] * 5
    assert forecast_experiment.select(methods, folds)[0] == "random_forest"


def test_the_experiment_is_reproducible_bounded_and_runs_once(tmp_path):
    rows = [r for r in synthetic.load()
            if r["zone_id"] == "syn-merch" and r["observed_at"][11:] < "15:30:00Z"]
    first, second = (forecast_experiment.run(
        rows, tmp_path / name, tmp_path / name, tmp_path / name / "forecast.json")
        for name in ("a", "b"))
    assert first["development"] == second["development"]
    assert first["held_out"] == second["held_out"]
    assert first["model_version"] == second["model_version"]
    assert first["budget"]["estimator_fits"] <= 13
    with pytest.raises(RuntimeError, match="runs once"):
        forecast_experiment.run(rows, tmp_path / "a")
    with pytest.raises(RuntimeError):
        forecast_experiment.Budget(limit=0).fit("linear_regression", [[0]], [0])


def test_the_saved_configuration_loads_and_the_rules_service_never_imports_forecasting():
    saved = load_forecaster()
    results = json.loads((forecast_experiment.REPORT_DIR / "results.json").read_text())
    assert (saved.method, saved.model_version) == (results["selected"], results["model_version"])
    code = ("import sys; import sentra_ai.api.app; "
            "print([m for m in sys.modules if m.startswith('sentra_ai.crowd')])")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=synthetic.DATA_DIR.parents[1], check=True)
    assert done.stdout.strip() == "[]"
