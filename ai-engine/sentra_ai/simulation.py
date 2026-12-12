"""Isolated, deterministic what-if execution on an immutable scenario snapshot."""
import json
from dataclasses import dataclass, field, fields, replace
from datetime import datetime, timezone
from hashlib import sha256
from typing import Literal, get_args
from uuid import UUID

from sentra_ai.routing import Edge, Graph
from sentra_ai.schemas import Category, IncidentStatus, Priority, StaffStatus


# Binary64 safe integer range for downstream density and impact calculations.
MAX_PEOPLE = 2**53 - 1


def _id(value: str) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("identifier must be a non-empty string without outer whitespace")


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime):
        raise ValueError("simulation timestamps must be timezone-aware datetimes")
    try:
        if value.utcoffset() is None:
            raise ValueError("simulation timestamps must be timezone-aware datetimes")
        return value.astimezone(timezone.utc)
    except OverflowError as error:
        raise ValueError("simulation timestamp is outside the representable UTC range") from error


def _people(value: int, *, minimum: int = 0, label: str = "occupancy") -> None:
    if type(value) is not int or value < minimum:
        requirement = "positive" if minimum else "non-negative"
        raise ValueError(f"{label} must be a {requirement} integer in people")
    if value > MAX_PEOPLE:
        raise ValueError(f"{label} exceeds the supported exact integer range (max {MAX_PEOPLE})")


def _revision_json(value):
    if isinstance(value, datetime):
        return value.isoformat()
    # Include construction fields, leaving out derived caches and fixed markers.
    return {item.name: getattr(value, item.name) for item in fields(value) if item.init}


def _revision(value) -> str:
    payload = json.dumps(value, default=_revision_json, sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode("ascii")).hexdigest()


def _validate_revision(value: str) -> None:
    if (not isinstance(value, str) or len(value) != 64
            or any(character not in "0123456789abcdef" for character in value)):
        raise ValueError("invalid simulation revision reference")


@dataclass(frozen=True)
class SimulationContext:
    simulation_id: str
    source_event_id: str
    baseline_kind: Literal["fictional", "imported"]
    source_snapshot_ref: str | None = None
    provenance: Literal["simulation"] = field(default="simulation", init=False)

    def __post_init__(self):
        _id(self.simulation_id)
        _id(self.source_event_id)
        try:
            event = str(UUID(self.source_event_id))
        except ValueError:
            raise ValueError("source_event_id must be a UUID") from None
        if event != self.source_event_id.lower():
            raise ValueError("source_event_id must be a hyphenated UUID")
        object.__setattr__(self, "source_event_id", event)
        if self.baseline_kind not in ("fictional", "imported"):
            raise ValueError("baseline kind must be fictional or imported")
        if self.baseline_kind == "imported" and self.source_snapshot_ref is None:
            raise ValueError("imported baseline requires a source snapshot reference")
        _source_ref(self, self.source_snapshot_ref)


def _require_context(context: SimulationContext) -> None:
    if not isinstance(context, SimulationContext):
        raise ValueError("simulation provenance requires a SimulationContext")


def _source_ref(context: SimulationContext, reference: str | None) -> None:
    if reference is not None:
        if context.baseline_kind != "imported":
            raise ValueError("fictional data cannot claim a source record or snapshot reference")
        _id(reference)


@dataclass(frozen=True)
class SimZone:
    context: SimulationContext
    zone_id: str
    node_id: str | None = None
    capacity_people: int | None = None
    occupancy_people: int | None = None
    occupancy_at: datetime | None = None
    occupancy_basis: Literal["baseline", "scenario"] = "baseline"

    def __post_init__(self):
        _require_context(self.context)
        _id(self.zone_id)
        if self.node_id is not None:
            _id(self.node_id)
        if self.capacity_people is not None:
            _people(self.capacity_people, minimum=1, label="capacity")
        if self.occupancy_people is not None:
            _people(self.occupancy_people)
        if self.occupancy_at is not None:
            if self.occupancy_people is None:
                raise ValueError("an occupancy timestamp requires a count")
            object.__setattr__(self, "occupancy_at", _utc(self.occupancy_at))
        if self.occupancy_basis not in ("baseline", "scenario"):
            raise ValueError("unknown occupancy basis")
        if self.occupancy_basis == "scenario" and self.occupancy_at is None:
            raise ValueError("scenario occupancy requires an action timestamp")


@dataclass(frozen=True)
class SimIncident:
    context: SimulationContext
    incident_id: str
    introduced_at: datetime
    zone_id: str | None = None
    category: Category | None = None
    priority: Priority | None = None
    status: IncidentStatus | None = None
    source_incident_ref: str | None = None

    def __post_init__(self):
        _require_context(self.context)
        _id(self.incident_id)
        if self.zone_id is not None:
            _id(self.zone_id)
        _source_ref(self.context, self.source_incident_ref)
        object.__setattr__(self, "introduced_at", _utc(self.introduced_at))
        for value, vocab in ((self.category, Category), (self.priority, Priority),
                             (self.status, IncidentStatus)):
            if value is not None and value not in get_args(vocab):
                raise ValueError(f"unknown simulated incident value {value!r}")


@dataclass(frozen=True)
class SimStaff:
    context: SimulationContext
    staff_id: str
    status: StaffStatus | None = None
    source_staff_ref: str | None = None

    def __post_init__(self):
        _require_context(self.context)
        _id(self.staff_id)
        _source_ref(self.context, self.source_staff_ref)
        if self.status is not None and self.status not in get_args(StaffStatus):
            raise ValueError("unknown simulated staff status")


@dataclass(frozen=True)
class ScenarioLineage:
    parent_revision: str
    scenario_id: str
    evidence_revision: str
    state_revision: str

    def __post_init__(self):
        _validate_revision(self.parent_revision)
        _id(self.scenario_id)
        _validate_revision(self.evidence_revision)
        _validate_revision(self.state_revision)


@dataclass(frozen=True)
class SimulationSnapshot:
    context: SimulationContext
    at: datetime
    graph: Graph | None = None
    graph_cost_unit: str | None = None
    zones: tuple[SimZone, ...] = ()
    incidents: tuple[SimIncident, ...] = ()
    staff: tuple[SimStaff, ...] = ()
    lineage: ScenarioLineage | None = None

    @property
    def revision(self) -> str:
        return _revision(self)

    def __post_init__(self):
        _require_context(self.context)
        object.__setattr__(self, "at", _utc(self.at))
        if self.lineage is not None and not isinstance(self.lineage, ScenarioLineage):
            raise ValueError("snapshot lineage must be a ScenarioLineage")
        if self.graph is not None:
            if not isinstance(self.graph, Graph):
                raise ValueError("snapshot graph must be a routing Graph")
            _id(self.graph_cost_unit)
        elif self.graph_cost_unit is not None:
            raise ValueError("graph cost unit requires a graph")
        for name, kind, id_field in (("zones", SimZone, "zone_id"),
                                     ("incidents", SimIncident, "incident_id"),
                                     ("staff", SimStaff, "staff_id")):
            records = tuple(getattr(self, name))
            seen = set()
            for record in records:
                if not isinstance(record, kind) or record.context != self.context:
                    raise ValueError(f"{name} must belong to this simulation context and source event")
                identity = getattr(record, id_field)
                key = identity.lower() if name == "staff" else identity
                if key in seen:
                    raise ValueError(f"duplicate {name} identifier {identity!r}")
                seen.add(key)
            object.__setattr__(self, name, records)

        node_ids = {n.id for n in self.graph.nodes} if self.graph else set()
        zone_ids = {z.zone_id for z in self.zones}
        for zone in self.zones:
            if zone.node_id is not None and zone.node_id not in node_ids:
                raise ValueError(f"zone {zone.zone_id!r} maps to an unknown graph node")
            if zone.occupancy_at is not None and zone.occupancy_at > self.at:
                raise ValueError("occupancy timestamp is after the snapshot clock")
        for incident in self.incidents:
            if incident.zone_id is not None and incident.zone_id not in zone_ids:
                raise ValueError(f"incident {incident.incident_id!r} references an unknown zone")
            if incident.introduced_at > self.at:
                raise ValueError("incident timestamp is after the snapshot clock")


@dataclass(frozen=True)
class _TimedAction:
    at: datetime


@dataclass(frozen=True)
class AdvanceClock(_TimedAction):
    """Advance the virtual clock without updating observations."""


@dataclass(frozen=True)
class SetEdgeClosed(_TimedAction):
    edge_id: str
    closed: bool


@dataclass(frozen=True)
class SetCongestion(_TimedAction):
    edge_id: str
    penalty: float
    cost_unit: str


@dataclass(frozen=True)
class AdjustOccupancy(_TimedAction):
    zone_id: str
    delta_people: int


@dataclass(frozen=True)
class SetOccupancy(_TimedAction):
    zone_id: str
    people: int


@dataclass(frozen=True)
class IntroduceIncident(_TimedAction):
    incident_id: str
    category: Category
    priority: Priority
    zone_id: str | None = None


@dataclass(frozen=True)
class SetStaffAvailability(_TimedAction):
    staff_id: str
    status: StaffStatus


Action = (AdvanceClock | SetEdgeClosed | SetCongestion | AdjustOccupancy | SetOccupancy
          | IntroduceIncident | SetStaffAvailability)
ChangeValue = Edge | SimZone | SimIncident | SimStaff | datetime | None


@dataclass(frozen=True)
class Scenario:
    context: SimulationContext
    scenario_id: str
    actions: tuple[Action, ...] = ()
    baseline_revision: str | None = None

    def __post_init__(self):
        _require_context(self.context)
        _id(self.scenario_id)
        object.__setattr__(self, "actions", tuple(self.actions))
        if self.baseline_revision is not None:
            _validate_revision(self.baseline_revision)


@dataclass(frozen=True)
class AppliedAction:
    index: int
    kind: str
    at: datetime
    subject_id: str | None
    before: ChangeValue
    after: ChangeValue


@dataclass(frozen=True)
class RejectedAction:
    index: int
    kind: str
    reason: str


@dataclass(frozen=True)
class SimulationResult:
    context: SimulationContext
    scenario_id: str
    baseline: SimulationSnapshot
    final: SimulationSnapshot | None
    started_at: datetime
    ended_at: datetime
    applied: tuple[AppliedAction, ...] = ()
    rejected: RejectedAction | None = None

    def __post_init__(self):
        _require_context(self.context)
        _id(self.scenario_id)
        started, ended = _utc(self.started_at), _utc(self.ended_at)
        if (not isinstance(self.baseline, SimulationSnapshot)
                or self.baseline.context != self.context or self.baseline.at != started):
            raise ValueError("result baseline context or start timestamp does not match")
        object.__setattr__(self, "started_at", started)
        object.__setattr__(self, "ended_at", ended)
        object.__setattr__(self, "applied", tuple(self.applied))
        if self.rejected is not None:
            if (not isinstance(self.rejected, RejectedAction) or self.final is not None
                    or self.applied or ended != started):
                raise ValueError("rejected result must have no final snapshot or applied actions")
            return
        if (not isinstance(self.final, SimulationSnapshot)
                or self.final.context != self.context or self.final.at != ended):
            raise ValueError("result final context or end timestamp does not match")
        previous = started
        for index, item in enumerate(self.applied):
            if not isinstance(item, AppliedAction) or item.index != index:
                raise ValueError("result action evidence must be in execution order")
            at = _utc(item.at)
            if at < previous:
                raise ValueError("result action evidence must be in execution order")
            previous = at
        if ended != previous:
            raise ValueError("result end timestamp does not match action evidence")
        final_state = replace(self.final, lineage=None)
        lineage = ScenarioLineage(self.baseline.revision, self.scenario_id,
                                  _revision(self.applied), final_state.revision)
        if self.final.lineage != lineage:
            raise ValueError("result final lineage does not match baseline, scenario, state or actions")
        if not self.applied and final_state != replace(self.baseline, lineage=None):
            raise ValueError("result without actions must preserve the baseline state")


def _find(records, field_name, identity, *, label=None):
    _id(identity)
    for index, record in enumerate(records):
        if getattr(record, field_name) == identity:
            return index, record
    raise ValueError(f"unknown {label or field_name} {identity!r}")


def _replace_record(records, index, record):
    return (*records[:index], record, *records[index + 1:])


def _apply(snapshot: SimulationSnapshot, action: Action, index: int):
    kind = type(action)
    if kind not in get_args(Action):
        raise ValueError("unsupported simulation action")
    at = _utc(action.at)
    if at < snapshot.at:
        raise ValueError("virtual clock cannot move backwards")

    subject = None
    if kind is AdvanceClock:
        before, after = snapshot.at, at
        updated = replace(snapshot, at=at)
    elif kind in (SetEdgeClosed, SetCongestion):
        if snapshot.graph is None:
            raise ValueError("edge action requires a graph snapshot")
        subject = action.edge_id
        position, before = _find(snapshot.graph.edges, "id", subject, label="edge_id")
        if kind is SetEdgeClosed:
            after = replace(before, closed=action.closed)
        else:
            if action.cost_unit != snapshot.graph_cost_unit:
                raise ValueError("congestion unit must match the graph cost unit")
            after = replace(before, congestion=action.penalty)
        graph = replace(snapshot.graph, edges=_replace_record(snapshot.graph.edges, position, after))
        updated = replace(snapshot, at=at, graph=graph)
    elif kind in (AdjustOccupancy, SetOccupancy):
        subject = action.zone_id
        position, before = _find(snapshot.zones, "zone_id", subject)
        if kind is AdjustOccupancy:
            if type(action.delta_people) is not int or before.occupancy_people is None:
                raise ValueError("occupancy adjustment requires an integer delta and a known count")
            people = before.occupancy_people + action.delta_people
        else:
            people = action.people
        after = before
        if kind is SetOccupancy or action.delta_people != 0:
            after = replace(before, occupancy_people=people, occupancy_at=at,
                            occupancy_basis="scenario")
        updated = replace(snapshot, at=at, zones=_replace_record(snapshot.zones, position, after))
    elif kind is IntroduceIncident:
        subject = action.incident_id
        before = None
        after = SimIncident(snapshot.context, subject, at, action.zone_id,
                             action.category, action.priority, "reported")
        if after.category is None or after.priority is None:
            raise ValueError("an introduced incident needs an explicit category and priority")
        updated = replace(snapshot, at=at, incidents=(*snapshot.incidents, after))
    else:
        subject = action.staff_id
        position, before = _find(snapshot.staff, "staff_id", subject)
        if action.status is None:
            raise ValueError("availability action requires an explicit status")
        after = replace(before, status=action.status)
        updated = replace(snapshot, at=at, staff=_replace_record(snapshot.staff, position, after))
    return updated, AppliedAction(index, kind.__name__, at, subject, before, after)


def run_scenario(baseline: SimulationSnapshot, scenario: Scenario) -> SimulationResult:
    """Apply actions in listed order. On failure expose no partial result."""
    if not isinstance(baseline, SimulationSnapshot) or not isinstance(scenario, Scenario):
        raise ValueError("execution requires a simulation snapshot and scenario")
    if scenario.context != baseline.context:
        raise ValueError("scenario belongs to a different simulation context or source event")
    parent_revision = baseline.revision
    if scenario.baseline_revision is not None and scenario.baseline_revision != parent_revision:
        raise ValueError("scenario baseline revision does not match this snapshot")
    if baseline.lineage is not None and scenario.baseline_revision is None:
        raise ValueError("chaining requires an explicit baseline revision")
    working = baseline
    if baseline.lineage is not None:
        working = replace(baseline, lineage=None)
        if working.revision != baseline.lineage.state_revision:
            raise ValueError("derived baseline state does not match its lineage")
    applied = []
    for index, action in enumerate(scenario.actions):
        try:
            working, evidence = _apply(working, action, index)
        except ValueError as error:
            return SimulationResult(
                baseline.context, scenario.scenario_id, baseline, None, baseline.at, baseline.at,
                rejected=RejectedAction(index, type(action).__name__, str(error)))
        applied.append(evidence)
    evidence = tuple(applied)
    lineage = ScenarioLineage(parent_revision, scenario.scenario_id,
                              _revision(evidence), working.revision)
    final = replace(working, lineage=lineage)
    return SimulationResult(baseline.context, scenario.scenario_id, baseline, final,
                            baseline.at, final.at, evidence)
