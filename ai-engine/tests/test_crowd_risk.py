import json
from datetime import datetime, timedelta, timezone

import pytest

from sentra_ai.crowd.density import Observation
from sentra_ai.crowd.forecast import BASELINE, CONFIG_PATH, Forecaster, forecast_zone, load_forecaster
from sentra_ai.crowd.risk import DEFAULT_POLICY, assess_risk
from sentra_ai.crowd.risk_evaluation import (FINAL, DEVELOPMENT, POLICIES, build_groups,
                                           score_issues, select, summarize, verify_split)

START = datetime(2031, 1, 1, tzinfo=timezone.utc)


def history(counts, capacity=200):
    return [Observation("s", "z", START + timedelta(minutes=t), count, 100, capacity, "synthetic")
            for t, count in enumerate(counts)]


def regression(change=0.0, interval=None):
    return Forecaster("linear_regression", "test", lambda _: [change] * 3, interval)


def assess(rows, model, policy="combined"):
    return assess_risk(rows, rows[-1].observed_at, model, policy=policy)


@pytest.mark.parametrize(("count", "expected"), [(20, "UNKNOWN"), (120, "OBSERVED_OVER_CAPACITY")])
def test_missing_boundary_targets_do_not_override_observed_exceedance(count, expected):
    at = datetime.max.replace(tzinfo=timezone.utc)
    rows = [Observation("s", "z", at, count, 10, 100, "synthetic")]
    result = assess_risk(rows, at, BASELINE)
    assert result.evidence.current.quality == "known"
    assert result.state == expected and result.horizon_states == ()
    if expected == "UNKNOWN":
        assert any("UTC range" in reason for reason in result.reasons)


def test_observed_exceedance_takes_precedence_without_model():
    def fail(_):
        pytest.fail("an observed exceedance should bypass forecasts")

    result = assess(history([201] * 16), Forecaster("linear_regression", "test", fail))
    assert result.state == "OBSERVED_OVER_CAPACITY"
    assert result.evidence.current.people_count == 201


def test_trend_can_warn_when_regression_does_not_and_explains_disagreement():
    rows = history([100] * 10 + [125, 135, 145, 155, 165, 175])
    model = regression()
    result = assess(rows, model, "either")
    assert result == assess(rows, model, "either")
    assert assess(rows, model, "regression").state == "NO_SIGNAL"
    assert result.state == "PREDICTED_EXCEEDANCE"
    point = result.evidence.horizons[0]
    assert point.regression_exceeds is False and point.trend_exceeds is True
    assert point.disagreement and "Methods disagree" in " ".join(result.reasons)


def test_valid_empirical_interval_adds_attention_and_absent_interval_is_unknown():
    rows = history([190] * 16)
    forecast = regression(interval=(0.10, 0.05, 0.0))
    result = assess(rows, forecast)
    assert result.horizon_states == ((5, "ELEVATED_ATTENTION"), (10, "NO_SIGNAL"), (15, "NO_SIGNAL"))
    assert "+5 min" in " ".join(result.reasons) and "upper bound exceeds" in " ".join(result.reasons)
    assert assess(rows, regression(), "upper_bound").state == "UNKNOWN"


def test_missing_forecast_is_not_counted_as_a_second_method():
    rows = history([180, 190])
    result = assess(rows, regression(), "either")
    assert result.state == "PREDICTED_EXCEEDANCE"
    assert result.evidence.horizons[0].regression_exceeds is None
    assert result.evidence.horizons[0].trend_exceeds is True
    assert not result.evidence.horizons[0].disagreement
    assert assess(rows[:1], regression()).state == "UNKNOWN"
    assert assess(history([130], capacity=None), regression()).state == "UNKNOWN"
    assert assess(rows, BASELINE, "regression").state == "UNKNOWN"


def test_explicit_clock_marks_archived_observations_stale_and_allows_replay():
    rows = history([10])
    stale = assess_risk(rows, START + timedelta(seconds=91), regression(), policy="either")
    assert stale.state == "UNKNOWN" and stale.evidence.current.quality == "stale"
    assert stale.evidence.current.level == "unknown"
    future = assess_risk(rows, START - timedelta(seconds=1), regression(), policy="either")
    assert future.state == "UNKNOWN" and future.evidence.current is None
    assert assess(rows, regression()).evidence.current.quality == "known"
    with pytest.raises(ValueError, match="explicit"):
        assess_risk(rows, None, regression(), policy="either")


def test_default_trend_explanation_separates_disagreeing_regression_and_interval():
    rows = history([190] * 16)
    at = rows[-1].observed_at
    model = regression(change=0.1, interval=(0.1,) * 3)
    result = assess_risk(rows, at, model)
    assert result.policy == DEFAULT_POLICY == "trend"
    assert result.state == "NO_SIGNAL" and result.evidence.current.level == "high"
    assert result.evidence.horizons[0].disagreement
    assert "Active policy: trend." in result.reasons
    assert "Policy evidence: Linear Trend does not exceed capacity." in result.reasons
    assert "Additional evidence (not used by policy): Linear Regression exceeds capacity." in result.reasons
    assert "Additional evidence (not used by policy): The empirical upper bound exceeds capacity." in result.reasons
    assert "Methods disagree on point exceedance." in result.reasons
    alternative = assess_risk(rows, at, model, policy="regression")
    assert alternative.state == "PREDICTED_EXCEEDANCE"
    assert "Active policy: regression." in alternative.reasons
    assert "Policy evidence: Linear Regression exceeds capacity." in alternative.reasons


def test_delayed_observation_target_and_remaining_time():
    rows = history([190] * 16)
    observed_at = rows[-1].observed_at
    issued_at = observed_at + timedelta(seconds=75)
    result = forecast_zone(rows, issued_at, regression())
    target = observed_at + timedelta(minutes=5)
    assert result.issued_at == issued_at and result.observed_at == observed_at
    assert result.horizons[0].target_at == target
    assert result.horizons[0].target_at - result.issued_at == timedelta(seconds=225)
    risk = assess_risk(rows, issued_at, regression())
    assert risk.evidence.horizons[0].target_at == target
    assert any("225 s remaining" in reason for reason in risk.reasons)


def test_stale_over_capacity_count_remains_visible_as_historical():
    result = assess_risk(history([220]), START + timedelta(seconds=91), regression())
    assert result.state == "UNKNOWN" and result.evidence.current.people_count == 220
    assert "Active policy: trend." in result.reasons
    assert "The last observed count was 20 over capacity." in result.reasons
    assert any("91 s old" in reason for reason in result.reasons)


@pytest.mark.parametrize("coefficients,intercepts", [
    ([[1e308] * 9] * 3, [0] * 3),
    ([[0] * 9] * 3, [1e308] * 3),
])
def test_extreme_finite_coefficients_fall_back(tmp_path, coefficients, intercepts):
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    path = tmp_path / "forecast.json"
    path.write_text(json.dumps({**config, "coefficients": coefficients, "intercepts": intercepts}),
                    encoding="utf-8")
    model = load_forecaster(path)
    assert model.method == "linear_regression"
    rows = history([100 + t * 20 for t in range(16)])
    at = rows[-1].observed_at
    result = forecast_zone(rows, at, model)
    baseline = forecast_zone(rows, at)
    assert result.method == baseline.method == "linear_trend"
    assert result.horizons == baseline.horizons
    assert "non-finite" in result.note


def test_saved_model_preserves_normal_estimates_and_intervals():
    rows = history([100 + t * 4 for t in range(16)])
    result = forecast_zone(rows, rows[-1].observed_at, load_forecaster())
    assert result.model_version == "forecast-7bf453bc"
    assert [(p.estimated_count, p.interval_low, p.interval_high) for p in result.horizons] == [
        (172, 164, 180), (182, 169, 195), (188, 171, 205),
    ]


@pytest.mark.parametrize("changes", [
    {"coefficients": [[0] * 8] * 3}, {"coefficients": [[0] * 9] * 2},
    {"coefficients": [[True] * 9] * 3}, {"coefficients": [["0"] * 9] * 3},
    {"coefficients": [[float("inf")] * 9] * 3}, {"coefficients": [[10**400] * 9] * 3},
    {"intercepts": [0, 0]}, {"intercepts": [0, 0, float("nan")]},
    {"interval_90_share": [0, 0, True]},
])
def test_bad_forecast_coefficients_fail_at_load(tmp_path, changes):
    path = tmp_path / "forecast.json"
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**config, **changes}), encoding="utf-8")
    assert load_forecaster(path) == BASELINE


def test_unique_episode_lead_and_false_signal_frequency():
    counts = [2, 2, 11, 12, 4, 4, 4, 11, 12, 5, 5, 5]
    states = [("PREDICTED_EXCEEDANCE" if i in (0, 1, 4, 9, 10) else "NO_SIGNAL", "known")
              for i in range(len(counts))]
    result = summarize([("test", score_issues(counts, 10, states, 1))])
    assert (result["tp"], result["fp"], result["fn"]) == (1, 4, 1)
    assert result["episodes_detected"] == result["episodes_missed"] == 1
    assert result["warning_lead_minutes"] == {"min": 1, "median": 1, "max": 1}
    assert result["false_signal_episodes"] == 3
    assert result["false_signal_episodes_per_zone_hour"] == pytest.approx(180 / 11)


def test_groups_are_reproducible_disjoint_and_strictly_forward():
    dev = build_groups("dev", DEVELOPMENT, START)
    assert dev == build_groups("dev", DEVELOPMENT, START)
    final = build_groups("final", FINAL, START + timedelta(days=30))
    verify_split(dev, final)
    with pytest.raises(ValueError, match="distinct"):
        verify_split(dev, dev)
    with pytest.raises(ValueError, match="follow"):
        verify_split(final, dev)


def test_noise_constraints_exclude_permanently_active_policy():
    def metrics(precision, f2, false_runs):
        return {str(h): {"precision": precision, "f2": f2,
                         "false_signal_episodes_per_zone_hour": false_runs}
                for h in (5, 10, 15)}

    overall = dict.fromkeys(POLICIES, metrics(0.10, 0.99, 1.0))
    overall["trend"] = metrics(0.6, 0.7, 1.0)
    overall["combined"] = metrics(0.9, 0.9, 3.0)
    assert select({"overall": overall})[0] == "trend"
