"""Experimental advisory signals, separate from numerical crowd forecasting."""
from dataclasses import dataclass, replace
from datetime import datetime
from collections.abc import Iterable

from sentra_ai.crowd.density import DEFAULT_SETTINGS, Observation, ZoneAnalysis, _utc, analyze_zone
from sentra_ai.crowd.forecast import (
    BASELINE, HORIZONS, MAX_AGE_S, Forecaster, HorizonForecast, forecast_zone,
)

POLICIES = ("regression", "trend", "either", "upper_bound", "combined")
DEFAULT_POLICY = "trend"
PREDICTIVE_STATES = frozenset({"PREDICTED_EXCEEDANCE", "ELEVATED_ATTENTION"})
_CURRENT_SETTINGS = replace(DEFAULT_SETTINGS, max_age_s=MAX_AGE_S)


@dataclass(frozen=True)
class HorizonEvidence:
    horizon_minutes: int
    target_at: datetime
    regression_exceeds: bool | None
    trend_exceeds: bool | None
    upper_bound_exceeds: bool | None

    @property
    def disagreement(self) -> bool:
        return (self.regression_exceeds is not None and self.trend_exceeds is not None
                and self.regression_exceeds != self.trend_exceeds)


@dataclass(frozen=True)
class RiskEvidence:
    as_of: datetime
    current: ZoneAnalysis | None
    horizons: tuple[HorizonEvidence, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class RiskAssessment:
    evidence: RiskEvidence
    policy: str
    state: str
    horizon_states: tuple[tuple[int, str], ...]
    reasons: tuple[str, ...]


def _upper_bound(point: HorizonForecast | None, capacity: int) -> bool | None:
    if point is None or point.estimated_count is None:
        return None
    low, high = point.interval_low, point.interval_high
    if (type(low) is not int or type(high) is not int
            or not 0 <= low <= point.estimated_count <= high):
        return None
    return high > capacity


def collect_evidence(
    history: Iterable[Observation], as_of: datetime, forecaster: Forecaster,
) -> RiskEvidence:
    """Require an explicit clock. Replays can supply their historical clock."""
    if as_of is None:
        raise ValueError("as_of must be an explicit timezone-aware timestamp")
    as_of = _utc(as_of, "as_of")
    history = list(history)
    current = analyze_zone(history, as_of=as_of, settings=_CURRENT_SETTINGS)
    if current is None:
        return RiskEvidence(as_of, None, (), ("No observation at or before evaluation time.",))
    age = (as_of - current.observed_at).total_seconds()
    notes = [f"Latest count {current.people_count}, source {current.source}, "
             f"observed at {current.observed_at.isoformat()} ({age:g} s old)."]
    if current.quality == "stale":
        notes.append(f"Stale observation older than {MAX_AGE_S} seconds; historical count only.")
        if current.over_capacity_by:
            notes.append(f"The last observed count was {current.over_capacity_by} over capacity.")
    if current.capacity is None:
        notes.append("Capacity unavailable.")
    if current.quality != "known" or current.capacity is None:
        return RiskEvidence(as_of, current, (), tuple(notes))
    if current.people_count > current.capacity:
        return RiskEvidence(as_of, current, (), tuple(notes))

    regression = forecast_zone(history, as_of, forecaster)
    trend = forecast_zone(history, as_of, BASELINE)
    reg_points = regression.horizons if regression.method == "linear_regression" else ()
    trend_points = trend.horizons if trend.method == "linear_trend" else ()
    if not reg_points:
        notes.append(f"Linear Regression unavailable for this history. {regression.note}")
    if not trend_points:
        notes.append("Linear Trend unavailable for this history.")
    reg_by_h = {p.horizon_minutes: p for p in reg_points}
    trend_by_h = {p.horizon_minutes: p for p in trend_points}
    horizons = []
    for horizon in HORIZONS:
        reg, line = reg_by_h.get(horizon), trend_by_h.get(horizon)
        point = reg or line
        if point is not None:
            horizons.append(HorizonEvidence(
                horizon, point.target_at, reg.over_capacity if reg else None,
                line.over_capacity if line else None, _upper_bound(reg, current.capacity),
            ))
    return RiskEvidence(as_of, current, tuple(horizons), tuple(notes))


def apply_policy(evidence: RiskEvidence, policy: str) -> RiskAssessment:
    if policy not in POLICIES:
        raise ValueError(f"unknown risk policy: {policy}")
    current = evidence.current
    reasons = [f"Active policy: {policy}.", *evidence.notes,
               "Experimental advisory signal. Local hazards can occur below declared capacity."]
    if current is None or current.quality != "known" or current.capacity is None:
        return RiskAssessment(evidence, policy, "UNKNOWN", (), tuple(reasons))
    if current.people_count > current.capacity:
        reasons.append(f"Latest count exceeds declared capacity {current.capacity}.")
        return RiskAssessment(evidence, policy, "OBSERVED_OVER_CAPACITY", (), tuple(reasons))

    states = []
    for point in evidence.horizons:
        regression, trend, upper = (
            point.regression_exceeds, point.trend_exceeds, point.upper_bound_exceeds)
        point_methods = {
            "regression": ("Linear Regression",), "trend": ("Linear Trend",),
            "either": ("Linear Regression", "Linear Trend"), "upper_bound": (),
            "combined": ("Linear Regression", "Linear Trend"),
        }[policy]
        signals = {"Linear Regression": regression, "Linear Trend": trend,
                   "The empirical upper bound": upper}
        selected = tuple(signals[name] for name in point_methods)
        consider_upper = policy in ("upper_bound", "combined")
        values = (*selected, upper) if consider_upper else selected
        if any(value is True for value in selected):
            state = "PREDICTED_EXCEEDANCE"
        elif consider_upper and upper is True:
            state = "ELEVATED_ATTENTION"
        else:
            state = "UNKNOWN" if None in values else "NO_SIGNAL"
        states.append((point.horizon_minutes, state))
        policy_inputs = (*point_methods, "The empirical upper bound") if consider_upper else point_methods
        lead = (point.target_at - evidence.as_of).total_seconds()
        reasons.append(f"+{point.horizon_minutes} min from observation, target "
                       f"{point.target_at.isoformat()} ({lead:g} s remaining at evaluation): {state}.")
        for name, value in signals.items():
            role = "Policy evidence" if name in policy_inputs else "Additional evidence (not used by policy)"
            detail = {True: "exceeds capacity", False: "does not exceed capacity",
                      None: "unavailable"}[value]
            reasons.append(f"{role}: {name} {detail}.")
        if point.disagreement:
            reasons.append("Methods disagree on point exceedance.")
    present = {state for _, state in states}
    state = next((name for name in ("PREDICTED_EXCEEDANCE", "ELEVATED_ATTENTION", "UNKNOWN")
                  if name in present), "NO_SIGNAL" if present else "UNKNOWN")
    return RiskAssessment(evidence, policy, state, tuple(states), tuple(reasons))


def assess_risk(
    history: Iterable[Observation], as_of: datetime, forecaster: Forecaster, *,
    policy: str = DEFAULT_POLICY,
) -> RiskAssessment:
    return apply_policy(collect_evidence(history, as_of, forecaster), policy)
