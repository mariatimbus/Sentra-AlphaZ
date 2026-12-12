"""Offline geometric distance and provisional scoring for eligible staff."""
from dataclasses import dataclass
from datetime import datetime
from math import asin, cos, isfinite, radians, sin, sqrt

from sentra_ai.schemas import Coordinates, Location

EARTH_RADIUS_M = 6_371_008.8


@dataclass(frozen=True)
class ScoringSettings:
    distance_scale_m: float = 500.0
    workload_scale: float = 2.0
    distance_weight: float = 0.7
    max_staff_age_s: int = 300
    max_incident_age_s: int = 900
    max_accuracy_m: float = 50.0

    def __post_init__(self):
        scales = (self.distance_scale_m, self.workload_scale)
        if any(not isfinite(scale) or scale <= 0 for scale in scales):
            raise ValueError("scoring scales must be finite and positive")
        if not 0 <= self.distance_weight <= 1:
            raise ValueError("distance weight must be between zero and one")
        limits = (self.max_staff_age_s, self.max_incident_age_s, self.max_accuracy_m)
        if any(not isfinite(limit) or limit < 0 for limit in limits):
            raise ValueError("position quality limits must be finite and non-negative")


DEFAULT_SCORING = ScoringSettings()


def location_issue(
    location: Location | None, at: datetime, max_age_s: int, max_accuracy_m: float,
) -> str | None:
    """Explain why a contract-validated location cannot be used for ranking."""
    if location is None or location.coordinates is None:
        return "coordinates missing"
    if location.source == "unknown":
        return "position source unknown"
    age = (at - datetime.fromisoformat(location.observed_at)).total_seconds()
    if age < 0:
        return "position timestamp is in the future"
    if age > max_age_s:
        return "position is stale"
    if location.accuracy_m is None:
        return "position accuracy missing"
    if location.accuracy_m > max_accuracy_m:
        return "position accuracy exceeds the ranking limit"
    return None


def geometric_distance_m(origin: Coordinates, destination: Coordinates) -> float:
    """Great-circle distance between validated latitude/longitude coordinates."""
    lat1, lat2 = radians(origin.latitude), radians(destination.latitude)
    delta_lon = radians(destination.longitude - origin.longitude)
    a = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2
    return 2 * EARTH_RADIUS_M * asin(sqrt(min(1.0, max(0.0, a))))


def distance_score(distance_m: float, settings: ScoringSettings = DEFAULT_SCORING) -> float:
    """Normalize a distance from geometric_distance_m, with higher scores nearer."""
    return 1 / (1 + distance_m / settings.distance_scale_m)


def suitability_score(
    distance_m: float | None,
    active_assignments: int | None,
    settings: ScoringSettings = DEFAULT_SCORING,
) -> float | None:
    """Internal composite for callers with comparable positions and verified workload."""
    if distance_m is None or not isfinite(distance_m) or distance_m < 0:
        return None
    if type(active_assignments) is not int or active_assignments < 0:
        return None
    workload_score = 1 / (1 + active_assignments / settings.workload_scale)
    weight = settings.distance_weight
    return weight * distance_score(distance_m, settings) + (1 - weight) * workload_score
