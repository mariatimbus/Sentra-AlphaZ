"""Offline baseline-versus-scenario impact analysis on the simulation sandbox.

The analysis runs the sandbox itself, so a failed, edited or unrelated final
snapshot cannot be supplied. It only reads its inputs and returns simulation
records. It creates no incident, assignment, dispatch or summary contract.

Evidence the sandbox does not hold (responder qualifications, positions, zone
areas, observation history) is an explicit simulation input. Without it the
result says unavailable or undetermined. Malformed profiles are rejected. A
history needs declared provenance; a declaration is not proof of authenticity.
"""
from dataclasses import dataclass, replace
from datetime import datetime
from math import isfinite

from pydantic import TypeAdapter

from sentra_ai.config import DEFAULT_POLICY_PATH
from sentra_ai.crowd.density import SOURCES, Observation, analyze_zone
from sentra_ai.crowd.forecast import Forecaster, ZoneForecast, forecast_zone, load_forecaster
from sentra_ai.crowd.risk import RiskAssessment, assess_risk
# The eligibility filter and ranking are reused unchanged on a read-only view;
# suggest_dispatch itself would need a full incident and staff contract.
from sentra_ai.dispatch.eligibility import CLOSED_STATUSES, _exclusion_reasons, _rank_eligible
from sentra_ai.dispatch.policy import Policy, load_policy
from sentra_ai.dispatch.scoring import DEFAULT_SCORING
from sentra_ai.routing import Graph, Route, dijkstra
from sentra_ai.schemas import Location, Role, Text
from sentra_ai.simulation import (
    MAX_PEOPLE, AppliedAction, RejectedAction, Scenario, ScenarioLineage, SimIncident, SimStaff,
    SimZone, SimulationContext, SimulationSnapshot, run_scenario,
)

# The same element types as the shared Staff contract.
_ROLES = TypeAdapter(list[Role])
_QUALIFICATIONS = TypeAdapter(list[Text])


# ---- inputs ---------------------------------------------------------------

@dataclass(frozen=True)
class RouteQuery:
    query_id: str
    origin: str  # graph node ids, exactly as in the snapshot
    destination: str


@dataclass(frozen=True)
class ResponderProfile:
    """Simulation-only evidence about a simulated responder."""
    staff_id: str
    roles: tuple[str, ...]
    qualifications: tuple[str, ...]
    location: Location | None = None


@dataclass(frozen=True)
class IncidentLocation:
    incident_id: str
    location: Location


@dataclass(frozen=True)
class ZoneArea:
    zone_id: str
    area_m2: float


@dataclass(frozen=True)
class HistoryProvenance:
    """What the supplier declares the history to be. Verifying it, and the right
    to use it, is the integrator's job.

    `context` carries the event, the simulation, whether the data is fictional
    or imported, and the source snapshot reference. `source` is the original
    source in the crowd vocabulary; fictional data can only be synthetic."""
    context: SimulationContext
    baseline_revision: str  # SimulationSnapshot.revision the history ends at
    zone_id: str
    source: str


@dataclass(frozen=True)
class ZoneHistory:
    """Counts up to the baseline clock, oldest first. The last one must be the
    baseline count of the zone. Without provenance it is not used."""
    zone_id: str
    points: tuple[tuple[datetime, int], ...]
    provenance: HistoryProvenance | None = None


@dataclass(frozen=True)
class ImpactRequest:
    context: SimulationContext
    routes: tuple[RouteQuery, ...] = ()
    responders: tuple[ResponderProfile, ...] = ()
    incident_locations: tuple[IncidentLocation, ...] = ()
    zone_areas: tuple[ZoneArea, ...] = ()
    histories: tuple[ZoneHistory, ...] = ()


# ---- results --------------------------------------------------------------
# `change` is one of: unchanged, changed, introduced, removed, unavailable,
# not_comparable. A missing value is None, never zero.

@dataclass(frozen=True)
class Provenance:
    context: SimulationContext
    scenario_id: str
    baseline_at: datetime
    final_at: datetime
    baseline_revision: str
    final_revision: str
    lineage: ScenarioLineage  # parent revision, scenario and evidence fingerprints


@dataclass(frozen=True)
class RouteSide:
    status: str  # route, unreachable or unavailable (no graph)
    path: tuple[str, ...] = ()
    edge_ids: tuple[str, ...] = ()
    total_cost: float | None = None


@dataclass(frozen=True)
class RouteImpact:
    context: SimulationContext
    query: RouteQuery
    cost_unit: str | None  # declared unit; not a time or a distance
    before: RouteSide
    after: RouteSide
    change: str
    availability: str  # reachable, unreachable, newly_unreachable, newly_reachable, unavailable
    cost_difference: float | None
    cost_difference_percent: float | None  # None when the baseline cost is zero
    path_changed: bool | None


@dataclass(frozen=True)
class CapacityEvidence:
    occupancy_percent: float | None
    density_per_m2: float | None
    remaining_capacity: int | None
    over_capacity_by: int | None


@dataclass(frozen=True)
class ZoneState:
    people: int | None  # the last known count; see quality
    capacity: int | None
    area_m2: float | None
    current: CapacityEvidence | None  # only while the count is "known"
    last_known: CapacityEvidence | None  # history once stale or undated
    observed_at: datetime | None
    age_seconds: float | None
    quality: str  # known, stale, undated or no_count
    level: str  # demonstration level from the density engine
    basis: str  # baseline or scripted


@dataclass(frozen=True)
class ZoneImpact:
    context: SimulationContext
    zone_id: str
    before: ZoneState
    after: ZoneState
    change: str  # of the count
    people_difference: int | None  # between last known counts
    percent_point_difference: float | None  # current evidence on both sides, else None
    density_difference: float | None
    exceedance: str  # newly_over, no_longer_over, still_over, not_over or unavailable
    last_known_percent_point_difference: float | None
    last_known_density_difference: float | None
    last_known_exceedance: str  # historical; says nothing about current conditions


@dataclass(frozen=True)
class ForecastSide:
    status: str  # forecast or unavailable
    # no_history, unbound_history, provenance_mismatch, unsupported_source,
    # invalid_history, scripted_state, stale or forecast_unavailable
    reason: str | None
    forecast: ZoneForecast | None = None  # its source says synthetic: sandbox adapter rows
    risk: RiskAssessment | None = None
    kind: str | None = None  # linear_regression, linear_trend, persistence_fallback, ...
    history: HistoryProvenance | None = None  # the original source and origin
    history_points: int | None = None


@dataclass(frozen=True)
class ForecastImpact:
    context: SimulationContext
    zone_id: str
    before: ForecastSide
    after: ForecastSide


@dataclass(frozen=True)
class RankedResponder:
    rank: int
    staff_id: str
    reason: str


@dataclass(frozen=True)
class DispatchSide:
    status: str  # evaluated, no_policy or closed
    eligible: tuple[str, ...] = ()
    excluded: tuple[tuple[str, tuple[str, ...]], ...] = ()
    undetermined: tuple[str, ...] = ()  # available, but no role or qualification evidence
    ranking: tuple[RankedResponder, ...] = ()
    ranking_basis: str | None = None  # geometric_distance or identifier_order


@dataclass(frozen=True)
class DispatchImpact:
    """Hypothetical. Never an assignment."""
    context: SimulationContext
    incident_id: str
    category: str | None
    priority: str | None
    incident_change: str
    before: DispatchSide | None  # None: the incident is not in that snapshot
    after: DispatchSide | None
    eligibility_change: str
    ranking_change: str
    became_eligible: tuple[str, ...] = ()
    became_ineligible: tuple[str, ...] = ()


@dataclass(frozen=True)
class StaffImpact:
    context: SimulationContext
    staff_id: str
    before: str | None
    after: str | None
    change: str


@dataclass(frozen=True)
class SharedResponder:
    staff_id: str
    incident_ids: tuple[str, ...]


@dataclass(frozen=True)
class ImpactAnalysis:
    provenance: Provenance
    actions: tuple[AppliedAction, ...]  # scripted changes, not observed events
    cost_unit: str | None  # declared unit of every graph cost and penalty
    routes: tuple[RouteImpact, ...]
    zones: tuple[ZoneImpact, ...]
    forecasts: tuple[ForecastImpact, ...]
    staff: tuple[StaffImpact, ...]
    dispatch: tuple[DispatchImpact, ...]
    shared_responders: tuple[SharedResponder, ...]


class RejectedScenarioError(ValueError):
    def __init__(self, scenario_id: str, rejected: RejectedAction):
        super().__init__(f"scenario {scenario_id!r} was rejected at action {rejected.index} "
                         f"({rejected.kind}): {rejected.reason}")
        self.rejected = rejected


# ---- shared helpers -------------------------------------------------------

def _change(before, after) -> str:
    if before is None and after is None:
        return "unavailable"
    if before is None:
        return "introduced"
    if after is None:
        return "removed"
    return "unchanged" if before == after else "changed"


def _difference(before, after):
    return None if before is None or after is None else after - before


def _indexed(records, name, label, known=None) -> dict:
    result = {}
    for record in records:
        identity = getattr(record, name)
        if not isinstance(identity, str) or not identity.strip():
            raise ValueError(f"{label} needs a non-empty identifier")
        if identity in result:
            raise ValueError(f"duplicate {label} {identity!r}")
        if known is not None and identity not in known:
            raise ValueError(f"{label} refers to unknown identifier {identity!r}")
        result[identity] = record
    return dict(sorted(result.items()))


def _records(values, kind, label) -> tuple:
    """A mapping or other iterable is never silently turned into its keys."""
    if not isinstance(values, (tuple, list)) or any(not isinstance(item, kind) for item in values):
        raise ValueError(f"{label} must be a list or tuple of {kind.__name__} values")
    return tuple(values)


def _entries(values, adapter: TypeAdapter, message: str) -> tuple:
    if not isinstance(values, (tuple, list)):
        raise ValueError(message)
    try:
        return tuple(adapter.validate_python(list(values), strict=True))
    except ValueError:
        raise ValueError(message) from None


def _position(value) -> Location | None:
    """A private, revalidated copy: a contract instance can be altered later."""
    if value is None:
        return None
    if not isinstance(value, Location):
        raise ValueError("positions must be Location values")
    try:
        return Location.model_validate(value.model_dump(warnings=False))
    except ValueError:
        raise ValueError("positions must satisfy the Location contract") from None


# ---- routing --------------------------------------------------------------

def _route_side(graph: Graph | None, query: RouteQuery) -> RouteSide:
    if graph is None:
        return RouteSide("unavailable")
    try:
        route: Route | None = dijkstra(graph, query.origin, query.destination)
    except (KeyError, OverflowError) as error:
        raise ValueError(f"route query {query.query_id!r}: {error.args[0]}") from None
    if route is None:
        return RouteSide("unreachable")
    return RouteSide("route", route.path, route.edge_ids, route.total_cost)


def _route_impact(baseline, final, query) -> RouteImpact:
    before, after = _route_side(baseline.graph, query), _route_side(final.graph, query)
    path_changed = difference = percent = None
    if "unavailable" in (before.status, after.status):
        change = availability = "unavailable"
    elif before.status == after.status == "route":
        availability = "reachable"
        path_changed = (before.path, before.edge_ids) != (after.path, after.edge_ids)
        difference = after.total_cost - before.total_cost
        if before.total_cost > 0:
            percent = 100 * (difference / before.total_cost)
            percent = percent if isfinite(percent) else None
        change = "changed" if path_changed or difference else "unchanged"
    elif before.status == "route":
        change, availability = "removed", "newly_unreachable"
    elif after.status == "route":
        change, availability = "introduced", "newly_reachable"
    else:
        change, availability = "unchanged", "unreachable"
    return RouteImpact(baseline.context, query, baseline.graph_cost_unit, before, after, change,
                       availability, difference, percent, path_changed)


# ---- crowd ----------------------------------------------------------------

def _capacity_evidence(people: int, capacity: int | None, area: float | None) -> CapacityEvidence:
    return CapacityEvidence(
        None if capacity is None else 100 * people / capacity,
        None if area is None else people / area,
        None if capacity is None else max(capacity - people, 0),
        None if capacity is None else max(people - capacity, 0))


def _zone_state(zone: SimZone, at: datetime, area: float | None) -> ZoneState:
    basis = "scripted" if zone.occupancy_basis == "scenario" else "baseline"
    people, capacity = zone.occupancy_people, zone.capacity_people
    if people is None:
        return ZoneState(None, capacity, area, None, None, None, None, "no_count", "unknown", basis)
    evidence = _capacity_evidence(people, capacity, area)
    if zone.occupancy_at is None:  # the density engine requires a time
        return ZoneState(people, capacity, area, None, evidence, None, None,
                         "undated", "unknown", basis)
    # "synthetic": a sandbox value is never presented as an observed one. The
    # context says whether the baseline is fictional or imported.
    found = analyze_zone([Observation(zone.context.simulation_id, zone.zone_id, zone.occupancy_at,
                                      people, area, capacity, "synthetic")], as_of=at)
    return ZoneState(people, capacity, area, evidence if found.quality == "known" else None,
                     evidence, zone.occupancy_at, (at - zone.occupancy_at).total_seconds(),
                     found.quality, found.level, basis)


def _exceedance(before: CapacityEvidence | None, after: CapacityEvidence | None) -> str:
    over = [None if side is None else side.over_capacity_by for side in (before, after)]
    if None in over:
        return "unavailable"
    return {(False, True): "newly_over", (True, False): "no_longer_over",
            (True, True): "still_over", (False, False): "not_over"}[(over[0] > 0, over[1] > 0)]


def _zone_impact(context, zone_id, before: ZoneState, after: ZoneState) -> ZoneImpact:
    def delta(side: str, name: str):
        values = [getattr(getattr(state, side), name, None) for state in (before, after)]
        return _difference(*values)

    return ZoneImpact(
        context, zone_id, before, after, _change(before.people, after.people),
        _difference(before.people, after.people),
        delta("current", "occupancy_percent"), delta("current", "density_per_m2"),
        _exceedance(before.current, after.current),
        delta("last_known", "occupancy_percent"), delta("last_known", "density_per_m2"),
        _exceedance(before.last_known, after.last_known))


# ---- forecasting ----------------------------------------------------------

def _history_rows(history: ZoneHistory, zone: SimZone, baseline: SimulationSnapshot,
                  revision: str, area) -> tuple[list[Observation] | None, str | None]:
    """Adapter rows, or the reason this history cannot be used."""
    declared = history.provenance
    if declared is None:
        return None, "unbound_history"
    if (not isinstance(declared, HistoryProvenance) or declared.context != baseline.context
            or declared.baseline_revision != revision or declared.zone_id != history.zone_id):
        return None, "provenance_mismatch"
    if declared.source not in SOURCES or (
            baseline.context.baseline_kind == "fictional" and declared.source != "synthetic"):
        return None, "unsupported_source"
    points = history.points
    if (not isinstance(points, (tuple, list)) or not points
            or any(not isinstance(point, (tuple, list)) or len(point) != 2
                   or not isinstance(point[0], datetime)
                   or type(point[1]) is not int or not 0 <= point[1] <= MAX_PEOPLE
                   for point in points)):
        return None, "invalid_history"
    try:
        # The sandbox rows stay "synthetic" so that every forecast is marked as
        # simulation; the original source is kept in the provenance.
        rows = [Observation(zone.context.simulation_id, zone.zone_id, at, people, area,
                            zone.capacity_people, "synthetic") for at, people in points]
        # Strictly increasing: duplicated or contradictory instants are rejected.
        if any(later.observed_at <= earlier.observed_at for earlier, later in zip(rows, rows[1:])):
            return None, "invalid_history"
        last = rows[-1]
        if (last.observed_at > baseline.at or (last.observed_at, last.people_count)
                != (zone.occupancy_at, zone.occupancy_people)):
            return None, "invalid_history"
    except (ValueError, OverflowError):
        return None, "invalid_history"
    return rows, None


def _forecast_side(history, rows, rejected: str | None, scripted: bool, at,
                   forecaster: Forecaster | None) -> ForecastSide:
    if rows is None:
        return ForecastSide("unavailable", rejected or "no_history")
    if scripted:  # a scripted count is not an observation to extrapolate from
        return ForecastSide("unavailable", "scripted_state")
    forecast = forecast_zone(rows, at, forecaster)
    risk = assess_risk(rows, at, forecaster)  # the selected trend policy
    if forecast.quality != "known":
        reason = "stale" if forecast.quality == "stale" else "forecast_unavailable"
        return ForecastSide("unavailable", reason, forecast, risk,
                            history=history.provenance, history_points=len(rows))
    kind = "persistence_fallback" if forecast.method == "persistence" else forecast.method
    return ForecastSide("forecast", None, forecast, risk, kind, history.provenance, len(rows))


# ---- dispatch -------------------------------------------------------------

@dataclass(frozen=True)
class _IncidentView:
    """Only the fields the eligibility filter and ranking read."""
    event_id: str
    category: str | None
    status: str | None
    location: Location | None


@dataclass(frozen=True)
class _StaffView:
    id: str
    event_id: str
    status: str
    roles: tuple[str, ...]
    qualifications: tuple[str, ...]
    location: Location | None


def _dispatch_side(
    incident: SimIncident, staff: tuple[SimStaff, ...], profiles: dict, location,
    policy: Policy, at: datetime,
) -> DispatchSide:
    if incident.status in CLOSED_STATUSES:
        return DispatchSide("closed")
    requirement = policy.categories.get(incident.category)
    if requirement is None:
        return DispatchSide("no_policy")
    event = incident.context.source_event_id
    view = _IncidentView(event, incident.category, incident.status, location)
    eligible, excluded, undetermined = [], [], []
    for record in sorted(staff, key=lambda member: member.staff_id.lower()):
        profile = profiles.get(record.staff_id)
        member = _StaffView(
            record.staff_id, event, record.status or "unknown",
            profile.roles if profile else (), profile.qualifications if profile else (),
            profile.location if profile else None)
        if profile is None and record.status == "available":
            undetermined.append(record.staff_id)
            continue
        reasons = _exclusion_reasons(view, member, requirement)
        if profile is None:  # missing evidence is not a missing qualification
            reasons = [reason for reason in reasons
                       if not reason.startswith(("ROLE_MISSING", "QUALIFICATION_MISSING"))]
        if reasons:
            excluded.append((record.staff_id, tuple(reasons)))
        else:
            eligible.append(member)
    ranked = _rank_eligible(view, eligible, at, DEFAULT_SCORING) if eligible else []
    basis = None
    if ranked:
        basis = ("geometric_distance" if ranked[0][1].startswith("GEOMETRIC_DISTANCE_ORDER")
                 else "identifier_order")
    return DispatchSide(
        "evaluated", tuple(member.id for member in eligible), tuple(excluded), tuple(undetermined),
        tuple(RankedResponder(rank, member.id, reason)
              for rank, (member, reason) in enumerate(ranked, start=1)), basis)


def _dispatch_impact(context, incident_id, record, before, after) -> DispatchImpact:
    def ids(side):
        return tuple(item.staff_id for item in side.ranking)

    gained = lost = ()
    if before is None or after is None:
        incident_change = eligibility = ranking = "introduced" if before is None else "removed"
    else:
        incident_change = "unchanged"
        if before.status != "evaluated" or after.status != "evaluated":
            eligibility = ranking = (
                "unavailable" if before.status == after.status else "not_comparable")
        else:
            gained = tuple(sorted(set(after.eligible) - set(before.eligible)))
            lost = tuple(sorted(set(before.eligible) - set(after.eligible)))
            same = (before.eligible, before.undetermined) == (after.eligible, after.undetermined)
            eligibility = "unchanged" if same else "changed"
            bases = {before.ranking_basis, after.ranking_basis} - {None}
            if len(bases) > 1:
                ranking = "not_comparable"
            else:
                ranking = "unchanged" if ids(before) == ids(after) else "changed"
    return DispatchImpact(context, incident_id, record.category, record.priority, incident_change,
                          before, after, eligibility, ranking, gained, lost)


# ---- analysis -------------------------------------------------------------

def analyze_impact(
    baseline: SimulationSnapshot, scenario: Scenario, request: ImpactRequest, *,
    policy: Policy | None = None, forecaster: Forecaster | None = None,
) -> ImpactAnalysis:
    """Run the scenario and compare its final snapshot with the baseline.

    Raises ValueError for mismatched contexts or invalid inputs, and
    RejectedScenarioError when the sandbox rejects the scenario.
    """
    result = run_scenario(baseline, scenario)  # rejects a foreign scenario
    if result.rejected is not None:
        raise RejectedScenarioError(scenario.scenario_id, result.rejected)
    final, context = result.final, baseline.context
    if not isinstance(request, ImpactRequest) or request.context != context:
        raise ValueError("impact request belongs to a different simulation context or source event")
    policy = load_policy(DEFAULT_POLICY_PATH) if policy is None else policy

    zone_ids = {zone.zone_id for zone in baseline.zones}
    staff_ids = {member.staff_id for member in baseline.staff}
    incidents_before = {row.incident_id: row for row in baseline.incidents}
    incidents_after = {row.incident_id: row for row in final.incidents}
    incident_ids = sorted({*incidents_before, *incidents_after})

    queries = _indexed(_records(request.routes, RouteQuery, "routes"), "query_id", "route query")
    profiles = _indexed(_records(request.responders, ResponderProfile, "responders"),
                        "staff_id", "responder profile", staff_ids)
    profiles = {key: replace(
        profile,
        roles=_entries(profile.roles, _ROLES,
                       "responder roles must be a list or tuple from the role vocabulary"),
        qualifications=_entries(profile.qualifications, _QUALIFICATIONS,
                                "responder qualifications must be a list or tuple of text"),
        location=_position(profile.location)) for key, profile in profiles.items()}
    locations = _indexed(_records(request.incident_locations, IncidentLocation, "incident_locations"),
                         "incident_id", "incident location", set(incident_ids))
    locations = {key: _position(item.location) for key, item in locations.items()}
    if None in locations.values():
        raise ValueError("an incident location needs a position")
    areas = _indexed(_records(request.zone_areas, ZoneArea, "zone_areas"),
                     "zone_id", "zone area", zone_ids)
    histories = _indexed(_records(request.histories, ZoneHistory, "histories"),
                         "zone_id", "zone history", zone_ids)
    try:
        usable = all(type(item.area_m2) in (int, float) and isfinite(item.area_m2)
                     and item.area_m2 > 0 and isfinite(MAX_PEOPLE / item.area_m2)
                     for item in areas.values())
    except OverflowError:
        usable = False
    if not usable:
        raise ValueError("zone areas must be positive finite numbers")

    routes = tuple(_route_impact(baseline, final, query) for query in queries.values())

    zones, forecasts = [], []
    revision = baseline.revision
    if histories and forecaster is None:
        forecaster = load_forecaster()
    final_zones = {zone.zone_id: zone for zone in final.zones}
    for zone in sorted(baseline.zones, key=lambda item: item.zone_id):
        current = final_zones[zone.zone_id]
        area = areas[zone.zone_id].area_m2 if zone.zone_id in areas else None
        before = _zone_state(zone, baseline.at, area)
        after = _zone_state(current, final.at, area)
        zones.append(_zone_impact(context, zone.zone_id, before, after))
        history, rows, rejected = histories.get(zone.zone_id), None, None
        if history is not None:
            rows, rejected = _history_rows(history, zone, baseline, revision, area)
        forecasts.append(ForecastImpact(
            context, zone.zone_id,
            _forecast_side(history, rows, rejected, before.basis == "scripted", baseline.at,
                           forecaster),
            _forecast_side(history, rows, rejected, after.basis == "scripted", final.at,
                           forecaster)))

    statuses_before = {member.staff_id: member.status for member in baseline.staff}
    statuses_after = {member.staff_id: member.status for member in final.staff}
    staff = tuple(
        StaffImpact(context, key, statuses_before[key], statuses_after[key],
                    _change(statuses_before[key], statuses_after[key]))
        for key in sorted(statuses_before))

    dispatch = []
    for incident_id in incident_ids:
        location = locations.get(incident_id)
        sides = []
        for records, snapshot in ((incidents_before, baseline), (incidents_after, final)):
            record = records.get(incident_id)
            sides.append(None if record is None else _dispatch_side(
                record, snapshot.staff, profiles, location, policy, snapshot.at))
        record = incidents_after.get(incident_id) or incidents_before[incident_id]
        dispatch.append(_dispatch_impact(context, incident_id, record, *sides))

    suggested = {}
    for item in dispatch:
        for member in item.after.eligible if item.after else ():
            suggested.setdefault(member, []).append(item.incident_id)
    shared = tuple(SharedResponder(key, tuple(value))
                   for key, value in sorted(suggested.items()) if len(value) > 1)

    return ImpactAnalysis(
        Provenance(context, scenario.scenario_id, baseline.at, final.at, revision, final.revision,
                   final.lineage),
        result.applied, baseline.graph_cost_unit, routes, tuple(zones), tuple(forecasts), staff,
        tuple(dispatch), shared)
