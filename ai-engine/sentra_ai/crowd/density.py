"""Deterministic density, occupancy and trend for one zone at a time.

Every threshold here is a demonstration setting, not a crowd-safety standard.
A metric whose inputs are missing is None; area alone never gives a level.
Nothing observed after `as_of` is used, so results can feed forecasting.
"""
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import isfinite
from sys import float_info

# The values of `source` in shared/contracts/crowd.schema.json.
SOURCES = ("synthetic", "staff_observation", "access_counter", "authorized_sensor")
# Match the Digital Twin's binary64 safe integer range for counts and capacities.
MAX_PEOPLE = 2**53 - 1


def _utc(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError(f"{label} must be a timezone-aware datetime")
    try:
        if value.utcoffset() is None:
            raise ValueError(f"{label} must be a timezone-aware datetime")
        return value.astimezone(timezone.utc)
    except OverflowError as error:
        raise ValueError(f"{label} is outside the representable UTC range") from error


@dataclass(frozen=True)
class Observation:
    scenario_id: str  # the event or simulated scenario
    zone_id: str
    observed_at: datetime  # timezone-aware
    people_count: int
    area_m2: float | None
    capacity: int | None
    source: str

    def __post_init__(self):
        for value in (self.scenario_id, self.zone_id):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("identifiers must be non-empty strings")
        object.__setattr__(self, "observed_at", _utc(self.observed_at, "observed_at"))
        if type(self.people_count) is not int or self.people_count < 0:
            raise ValueError("people_count must be a non-negative integer")
        if self.people_count > MAX_PEOPLE:
            raise ValueError(f"people_count exceeds the supported exact integer range (max {MAX_PEOPLE})")
        if self.area_m2 is not None and (
                type(self.area_m2) not in (int, float) or not 0 < self.area_m2 <= float_info.max
                or not isfinite(MAX_PEOPLE / self.area_m2)):
            raise ValueError("area_m2 must be a positive number that supports finite density, or None")
        if self.capacity is not None and (type(self.capacity) is not int or self.capacity <= 0):
            raise ValueError("capacity must be a positive integer or None")
        if self.capacity is not None and self.capacity > MAX_PEOPLE:
            raise ValueError(f"capacity exceeds the supported exact integer range (max {MAX_PEOPLE})")
        if self.source not in SOURCES:
            raise ValueError("unknown source")


@dataclass(frozen=True)
class DensitySettings:
    """Demonstration levels on count / declared capacity."""
    moderate_from: float = 0.5  # below: low
    high_from: float = 0.8
    over_above: float = 1.0  # strictly above: over_capacity
    max_age_s: int = 300  # older than this at `as_of`: stale
    trend_window_s: int = 300
    stable_share_per_min: float = 0.005  # of capacity (or of the mean count)
    stable_floor_per_min: float = 1.0  # people per minute

    def __post_init__(self):
        values = (self.moderate_from, self.high_from, self.over_above)
        if (not all(type(v) in (int, float) and 0 < v <= float_info.max for v in values)
                or not values[0] < values[1] <= values[2]):
            raise ValueError("level thresholds must be finite and increasing")
        limits = (self.max_age_s, self.trend_window_s, self.stable_share_per_min,
                  self.stable_floor_per_min)
        if not all(type(v) in (int, float) and 0 <= v <= float_info.max for v in limits):
            raise ValueError("limits must be finite and non-negative")
        try:
            timedelta(seconds=self.max_age_s)
            timedelta(seconds=self.trend_window_s)
        except OverflowError as error:
            raise ValueError("freshness and trend windows must be representable durations") from error
        if not isfinite(float(self.stable_share_per_min) * MAX_PEOPLE):
            raise ValueError("stable trend band must be finite for supported counts")


DEFAULT_SETTINGS = DensitySettings()


@dataclass(frozen=True)
class ZoneAnalysis:
    scenario_id: str
    zone_id: str
    observed_at: datetime
    people_count: int
    source: str
    count_basis: str  # "synthetic" or "observed"; never an estimate
    quality: str  # "known" or "stale", as in the crowd contract
    uncertainty: None  # not estimated; the unit is open (G7)
    area_m2: float | None
    capacity: int | None
    density_per_m2: float | None
    occupancy_ratio: float | None
    occupancy_percent: float | None
    remaining_capacity: int | None
    over_capacity_by: int | None
    level: str  # low, moderate, high, over_capacity or unknown
    trend: str  # increasing, stable, decreasing or unknown
    trend_people_per_min: float | None


def congestion_level(count: int, capacity: int | None,
                     settings: DensitySettings = DEFAULT_SETTINGS) -> str:
    if capacity is None:
        return "unknown"
    ratio = count / capacity
    if ratio > settings.over_above:
        return "over_capacity"
    if ratio >= settings.high_from:
        return "high"
    return "moderate" if ratio >= settings.moderate_from else "low"


def _check_history(history: list[Observation]) -> None:
    first = history[0]
    for previous, current in zip(history, history[1:]):
        if (current.scenario_id, current.zone_id) != (first.scenario_id, first.zone_id):
            raise ValueError("a history covers one scenario and one zone")
        if current.observed_at <= previous.observed_at:
            raise ValueError("observations must be chronological without duplicate times")
        if (current.area_m2, current.capacity) != (first.area_m2, first.capacity):
            raise ValueError("area and capacity changed within one history")
        if (current.source == "synthetic") != (first.source == "synthetic"):
            raise ValueError("synthetic and real observations cannot be mixed")


def _trend(window: list[Observation], capacity: int | None,
           settings: DensitySettings) -> tuple[str, float | None]:
    """Least-squares slope of the counts inside the window. Needs counts at
    least a minute apart, so near-simultaneous reports cannot imply a rush."""
    if (window[-1].observed_at - window[0].observed_at).total_seconds() < 60:
        return "unknown", None
    minutes = [(o.observed_at - window[0].observed_at).total_seconds() / 60 for o in window]
    counts = [o.people_count for o in window]
    mean_t, mean_c = sum(minutes) / len(minutes), sum(counts) / len(counts)
    slope = (sum((t - mean_t) * (c - mean_c) for t, c in zip(minutes, counts))
             / sum((t - mean_t) ** 2 for t in minutes))
    reference = capacity if capacity is not None else mean_c
    band = max(settings.stable_floor_per_min, settings.stable_share_per_min * reference)
    if abs(slope) <= band:
        return "stable", slope
    return ("increasing" if slope > 0 else "decreasing"), slope


def analyze_zone(
    history: Iterable[Observation], as_of: datetime | None = None,
    settings: DensitySettings = DEFAULT_SETTINGS,
) -> ZoneAnalysis | None:
    """Analyse one zone at `as_of` (default: its latest observation). Returns
    None when nothing had been observed by then: unknown, not empty."""
    history = list(history)
    if history:
        _check_history(history)
    if as_of is not None:
        as_of = _utc(as_of, "as_of")
        history = [o for o in history if o.observed_at <= as_of]
    if not history:
        return None
    latest = history[-1]
    at = as_of or latest.observed_at
    stale = at - latest.observed_at > timedelta(seconds=settings.max_age_s)
    duration = timedelta(seconds=settings.trend_window_s)
    window = [o for o in history if latest.observed_at - o.observed_at <= duration]
    trend, slope = ("unknown", None) if stale else _trend(window, latest.capacity, settings)
    count, area, capacity = latest.people_count, latest.area_m2, latest.capacity
    ratio = None if capacity is None else count / capacity
    return ZoneAnalysis(
        scenario_id=latest.scenario_id, zone_id=latest.zone_id,
        observed_at=latest.observed_at, people_count=count, source=latest.source,
        count_basis="synthetic" if latest.source == "synthetic" else "observed",
        quality="stale" if stale else "known", uncertainty=None,
        area_m2=area, capacity=capacity,
        density_per_m2=None if area is None else count / area,
        occupancy_ratio=ratio,
        occupancy_percent=None if ratio is None else 100 * ratio,
        remaining_capacity=None if capacity is None else max(capacity - count, 0),
        over_capacity_by=None if capacity is None else max(count - capacity, 0),
        # An old count must not read as a current "low".
        level="unknown" if stale else congestion_level(count, capacity, settings),
        trend=trend, trend_people_per_min=slope,
    )


def analyze_zones(
    observations: Iterable[Observation], as_of: datetime | None = None,
    settings: DensitySettings = DEFAULT_SETTINGS,
) -> list[ZoneAnalysis]:
    """Every zone of one scenario at the same instant, ordered by zone id."""
    observations = list(observations)
    if not observations:
        return []
    if len({o.scenario_id for o in observations}) != 1:
        raise ValueError("analyse one scenario at a time")
    at = as_of or max(o.observed_at for o in observations)
    zones: dict[str, list[Observation]] = {}
    for observation in observations:
        zones.setdefault(observation.zone_id, []).append(observation)
    results = (analyze_zone(zones[z], at, settings) for z in sorted(zones))
    return [r for r in results if r is not None]
