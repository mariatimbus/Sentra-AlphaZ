"""Advisory crowd forecasts 5, 10 and 15 minutes ahead for one zone.

Uses only observations at or before the forecast time. Stale or missing data
gives no forecast. Counts are never capped at capacity. The rules service does
not import this module.

Fallback order: the configured model (needs capacity and 16 one-minute counts)
-> recent linear trend (needs counts at least a minute apart) -> persistence.
"""
import hashlib
import json
import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sentra_ai.crowd.density import MAX_PEOPLE, Observation, _utc, analyze_zone

HORIZONS = (5, 10, 15)  # minutes, as in shared/contracts/crowd.schema.json
HISTORY_POINTS = 16  # t-15 .. t, one minute apart
INTERVAL_S, INTERVAL_TOLERANCE_S = 60, 5
MAX_AGE_S = 90  # an older latest count is stale: it is not extrapolated
BASELINES = ("persistence", "linear_trend")
FEATURE_NAMES = (
    "share_now", "change_1", "change_5", "change_10", "change_15", "slope_5",
    "mean_5_minus_now", "mean_15_minus_now", "std_change_15",
)
_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = _ROOT / "config" / "forecast.json"


def slope_per_min(counts) -> float:
    """Least-squares slope of evenly spaced one-minute counts."""
    n = len(counts)
    mean_t, mean_c = (n - 1) / 2, sum(counts) / n
    return (sum((t - mean_t) * (c - mean_c) for t, c in enumerate(counts))
            / sum((t - mean_t) ** 2 for t in range(n)))


def features(counts, capacity: int) -> list[float]:
    """From exactly HISTORY_POINTS counts, oldest first, ending now. Everything
    is a share of capacity, so zones of different sizes are comparable."""
    if len(counts) != HISTORY_POINTS:
        raise ValueError(f"expected {HISTORY_POINTS} counts")
    now = counts[-1]
    changes = [b - a for a, b in zip(counts, counts[1:])]
    mean_change = sum(changes) / len(changes)
    std = math.sqrt(sum((c - mean_change) ** 2 for c in changes) / len(changes))
    values = (
        now, now - counts[-2], now - counts[-6], now - counts[-11], now - counts[0],
        slope_per_min(counts[-6:]), sum(counts[-6:]) / 6 - now,
        sum(counts) / len(counts) - now, std,
    )
    return [v / capacity for v in values]


@dataclass(frozen=True)
class Forecaster:
    method: str  # persistence, linear_trend, linear_regression or random_forest
    model_version: str
    # features -> change in share of capacity for each horizon; None for baselines
    predict_change: Callable[[list[float]], list[float]] | None = None
    # 90th percentile of |error| as a share of capacity, per horizon
    interval_share: tuple[float, ...] | None = None


BASELINE = Forecaster("linear_trend", "forecast-baseline-1")


@dataclass(frozen=True)
class HorizonForecast:
    horizon_minutes: int
    target_at: datetime  # observed_at + horizon
    estimated_count: int | None
    occupancy_ratio: float | None
    over_capacity: bool | None
    over_capacity_by: int | None
    interval_low: int | None  # empirical, from synthetic development data only
    interval_high: int | None


@dataclass(frozen=True)
class ZoneForecast:
    scenario_id: str | None
    zone_id: str | None
    issued_at: datetime
    observed_at: datetime | None  # latest count used
    people_count: int | None  # that observed or synthetic count
    source: str | None
    count_basis: str | None  # of the input: "synthetic" or "observed"
    value_kind: str  # always "forecast"
    quality: str  # known, stale or unknown, as in the crowd contract
    method: str | None  # method actually used
    model_version: str | None
    capacity: int | None
    simulation: bool | None
    uncertainty: None  # the contract's unit is open (G7); see interval_*
    horizons: tuple[HorizonForecast, ...]
    note: str


def _regular_counts(past: list[Observation]) -> list[int] | None:
    recent = past[-HISTORY_POINTS:]
    if len(recent) < HISTORY_POINTS:
        return None
    for previous, current in zip(recent, recent[1:]):
        gap = (current.observed_at - previous.observed_at).total_seconds()
        if abs(gap - INTERVAL_S) > INTERVAL_TOLERANCE_S:
            return None
    return [o.people_count for o in recent]


def _empty(issued_at, quality: str, note: str, analysis=None, targets=()) -> ZoneForecast:
    horizons = tuple(HorizonForecast(h, target, None, None, None, None, None, None)
                     for h, target in zip(HORIZONS, targets))
    get = (lambda name: None) if analysis is None else (lambda name: getattr(analysis, name))
    return ZoneForecast(
        get("scenario_id"), get("zone_id"), issued_at, get("observed_at"), get("people_count"),
        get("source"), get("count_basis"), "forecast", quality, None, None, get("capacity"),
        None if analysis is None else analysis.source == "synthetic", None, horizons, note)


def forecast_zone(
    history: Iterable[Observation], as_of: datetime, forecaster: Forecaster = BASELINE,
) -> ZoneForecast:
    """Forecast one zone as of `as_of`. Each target is observed_at + horizon.

    Effective lead time at issue is target_at - issued_at.
    """
    as_of = _utc(as_of, "as_of")
    history = list(history)
    analysis = analyze_zone(history, as_of)  # validates and ignores later rows
    if analysis is None:
        return _empty(as_of, "unknown", "No observation at or before the forecast time.")
    stale = (as_of - analysis.observed_at).total_seconds() > MAX_AGE_S
    try:
        targets = tuple(analysis.observed_at + timedelta(minutes=h) for h in HORIZONS)
    except OverflowError:
        note = "Forecast targets are outside the representable UTC range."
        if stale:
            note = f"Latest count is too old to extrapolate. {note}"
        return _empty(as_of, "stale" if stale else "unknown", note, analysis)
    if stale:
        return _empty(as_of, "stale", "Latest count is too old to extrapolate.", analysis, targets)

    now, capacity = analysis.people_count, analysis.capacity
    counts = _regular_counts([o for o in history if o.observed_at <= as_of])
    interval = None
    estimates = None
    model_failed = False
    if forecaster.predict_change and capacity is not None and counts is not None:
        try:
            changes = forecaster.predict_change(features(counts, capacity))
            if len(changes) != len(HORIZONS):
                raise ValueError("model returned an invalid forecast")
            projected = [now + c * capacity for c in changes]
            if all(-MAX_PEOPLE <= value <= MAX_PEOPLE for value in projected):
                estimates = projected
        except OverflowError:
            pass
        model_failed = estimates is None
        if not model_failed:
            method, version, interval = (
                forecaster.method, forecaster.model_version, forecaster.interval_share)
            note = "Model forecast trained on synthetic data; advisory only."
    if estimates is None and forecaster.method != "persistence" and analysis.trend_people_per_min is not None:
        projected = [now + analysis.trend_people_per_min * h for h in HORIZONS]
        if all(-MAX_PEOPLE <= value <= MAX_PEOPLE for value in projected):
            estimates = projected
            method, version = "linear_trend", BASELINE.model_version
            note = "Recent linear trend; advisory only."
            if forecaster.method == "linear_trend" and not model_failed:
                interval, version = forecaster.interval_share, forecaster.model_version
    if estimates is None:
        estimates = [now] * len(HORIZONS)
        method, version = "persistence", BASELINE.model_version
        note = "Last count held constant; advisory only."
        if forecaster.method == "persistence":
            interval, version = forecaster.interval_share, forecaster.model_version
    if model_failed:
        note = f"Model forecast unavailable due to non-finite or out-of-range arithmetic. {note}"

    points = []
    for position, (horizon, target, value) in enumerate(zip(HORIZONS, targets, estimates, strict=True)):
        count = max(0, round(value))
        scaled = None if interval is None or capacity is None else interval[position] * capacity
        half = round(scaled) if scaled is not None and 0 <= scaled <= MAX_PEOPLE - count else None
        points.append(HorizonForecast(
            horizon, target, count,
            None if capacity is None else count / capacity,
            None if capacity is None else count > capacity,
            None if capacity is None else max(count - capacity, 0),
            None if half is None else max(count - half, 0),
            None if half is None else count + half))
    return ZoneForecast(
        analysis.scenario_id, analysis.zone_id, as_of, analysis.observed_at, now,
        analysis.source, analysis.count_basis, "forecast", "known", method, version, capacity,
        analysis.source == "synthetic", None, tuple(points), note)


def linear_predictor(coefficients, intercepts) -> Callable[[list[float]], list[float]]:
    return lambda row: [
        sum(w * x for w, x in zip(weights, row, strict=True)) + bias
        for weights, bias in zip(coefficients, intercepts, strict=True)]


def load_forecaster(path: Path = CONFIG_PATH) -> Forecaster:
    """The selected approach, or the linear-trend baseline if it cannot be
    loaded. A random forest is a pickle: only the file our training wrote,
    matching its recorded hash, is loaded."""
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        method, version = config["method"], config["model_version"]
        if tuple(config["features"]) != FEATURE_NAMES or tuple(config["horizons"]) != HORIZONS:
            return BASELINE
        shares = config["interval_90_share"]
        if (not isinstance(shares, list) or len(shares) != len(HORIZONS)
                or not all(type(v) in (int, float) and math.isfinite(v) and v >= 0
                           for v in shares)):
            return BASELINE
        interval = tuple(shares)
        if method in BASELINES:
            return Forecaster(method, version, None, interval)
        if method == "linear_regression":
            coefficients, intercepts = config["coefficients"], config["intercepts"]
            if (not isinstance(coefficients, list) or len(coefficients) != len(HORIZONS)
                    or not isinstance(intercepts, list) or len(intercepts) != len(HORIZONS)
                    or any(not isinstance(row, list) or len(row) != len(FEATURE_NAMES)
                           for row in coefficients)):
                return BASELINE
            if any(type(value) not in (int, float) or not math.isfinite(value)
                   for row in [*coefficients, intercepts] for value in row):
                return BASELINE
            return Forecaster(method, version, linear_predictor(coefficients, intercepts), interval)
        if method == "random_forest":
            data = (_ROOT / "models" / "forecasting" / "random_forest.joblib").read_bytes()
            if hashlib.sha256(data).hexdigest() != config["artifact_sha256"]:
                return BASELINE
            import io

            import joblib

            model = joblib.load(io.BytesIO(data))
            return Forecaster(method, version,
                              lambda row: [float(v) for v in model.predict([row])[0]], interval)
        return BASELINE
    except (OSError, ValueError, KeyError, TypeError, ImportError, OverflowError):
        return BASELINE
