"""Request and response models of the advanced operations (contract 0.3.0): /summary, /simulate, /crowd.

Requests are strict, like the 0.2.0 models. Every collection has a fixed upper bound so that the
work of one request is bounded by its input as well as by the body byte limit. Responses separate
what was supplied (observed), what was computed from it (derived), what is experimental, and what
is unavailable. Nothing here is a free-text channel for staff message content.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sentra_ai.schemas import (
    Category, Contract, IncidentStatus, Priority, StaffStatus, UtcTimestamp, Uuid,
)

MAX_INCIDENTS = 1000
MAX_STAFF = 1000
MAX_CROWD_ROWS = 1000
MAX_PREDICTIONS = 1000
MAX_SUGGESTIONS = 500
MAX_SIM_ZONES = 200
MAX_SIM_ACTIONS = 50
MAX_CROWD_ZONES = 100
MAX_OBSERVATIONS_PER_ZONE = 64
MAX_OBSERVATIONS_TOTAL = 2000
MAX_PEOPLE = 2**53 - 1
CLOCK_SKEW_SECONDS = 60

_UUID_FORMAT = Field(json_schema_extra={"format": "uuid"})
_TIME_FORMAT = Field(json_schema_extra={"format": "date-time", "pattern": "Z$"})
UuidT = Annotated[Uuid, _UUID_FORMAT]
TimeT = Annotated[UtcTimestamp, _TIME_FORMAT]
OUuid = Annotated[str, _UUID_FORMAT]
OTime = Annotated[str, _TIME_FORMAT]
SnapshotId = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]
OpaqueId = Annotated[str, Field(min_length=1, max_length=128)]
People = Annotated[int, Field(ge=0, le=MAX_PEOPLE)]
Capacity = Annotated[int, Field(ge=1, le=MAX_PEOPLE)]
CrowdSource = Literal["synthetic", "staff_observation", "access_counter", "authorized_sensor"]
Language = Literal["en", "ro"]


class Out(BaseModel):
    """Responses are produced by the service; unknown fields are still refused."""
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)


# ---------------------------------------------------------------- /summary (request)

class SummaryIncident(Contract):
    """The structured facts of one incident record. No description, no message text."""
    id: UuidT
    event_id: UuidT
    category: Category
    priority: Priority
    status: IncidentStatus
    assignee_id: UuidT | None
    created_at: TimeT
    updated_at: TimeT


class SummaryStaff(Contract):
    """Availability only: no name, no role, no position."""
    id: UuidT
    event_id: UuidT
    status: StaffStatus


class SummaryCrowd(Contract):
    event_id: UuidT
    zone_id: OpaqueId
    observed_at: TimeT
    people_count: People | None
    capacity: Capacity | None
    source: CrowdSource


class SummaryPrediction(Contract):
    event_id: UuidT
    zone_id: OpaqueId
    kind: Literal["forecast", "risk"]
    method: OpaqueId
    observed_at: TimeT
    issued_at: TimeT
    target_at: TimeT
    horizon_minutes: Literal[5, 10, 15]
    state: Literal["PREDICTED_EXCEEDANCE", "ELEVATED_ATTENTION", "NO_SIGNAL", "UNKNOWN"]
    simulation: bool


class SummarySuggestion(Contract):
    event_id: UuidT
    report_id: OpaqueId
    candidate_id: OpaqueId
    outcome: Literal["POSSIBLE_DUPLICATE", "POSSIBLE_UPDATE"]


class SummaryRequest(Contract):
    snapshot_id: SnapshotId
    event_id: UuidT
    as_of: TimeT
    language: Language = "en"
    incidents: Annotated[list[SummaryIncident], Field(max_length=MAX_INCIDENTS)]
    staff: Annotated[list[SummaryStaff], Field(max_length=MAX_STAFF)] | None = None
    crowd: Annotated[list[SummaryCrowd], Field(max_length=MAX_CROWD_ROWS)] | None = None
    predictions: Annotated[list[SummaryPrediction], Field(max_length=MAX_PREDICTIONS)] | None = None
    suggestions: Annotated[list[SummarySuggestion], Field(max_length=MAX_SUGGESTIONS)] | None = None


# ---------------------------------------------------------------- /summary (response)

class Diagnostic(Out):
    code: str
    identifiers: list[str]
    detail: str


class Section(Out):
    state: Literal["complete", "partial", "conflicting", "unavailable"]
    diagnostics: list[Diagnostic]


class CrowdFact(Out):
    zone_id: str
    observed_at: OTime
    people_count: int | None
    capacity: int | None
    source: CrowdSource
    count_basis: Literal["synthetic", "observed"]
    quality: Literal["known", "stale", "unknown"]
    age_seconds: float
    over_capacity: bool | None


class PredictionFact(Out):
    zone_id: str
    kind: Literal["forecast", "risk"]
    method: str
    observed_at: OTime
    issued_at: OTime
    target_at: OTime
    horizon_minutes: int
    state: str
    quality: Literal["known", "stale", "unknown", "superseded"]
    simulation: bool


class ReviewItem(Out):
    kind: str
    evidence_ids: list[str]
    unassigned: bool | None


class SummaryObserved(Out):
    """Counted from the supplied records. Unavailable sections are None, never zero."""
    incidents: dict[str, int | dict[str, int]]
    staff_by_status: dict[str, int] | None
    crowd: list[CrowdFact] | None


class SummaryExperimental(Out):
    label: Literal["experimental"] = "experimental"
    predictions: list[PredictionFact] | None
    counts: dict[str, int] | None


class SummaryDerived(Out):
    """Computed from the observed facts. Review prompts are not instructions."""
    review_items: list[ReviewItem]
    omitted_review_items: int
    crowd_counts: dict[str, int] | None
    unconfirmed_suggestions: dict[str, int] | None
    briefing: str


class Provenance(Out):
    basis: Literal["supplied_snapshot"] = "supplied_snapshot"
    derivation: Literal["deterministic"] = "deterministic"
    advisory: Literal[True] = True
    note: str = ("Computed only from the records supplied in this request. Nothing was fetched or inferred. "
                 "An absent signal is not a safety assurance.")


class SituationSummary(Out):
    snapshot_id: str
    event_id: OUuid
    as_of: OTime
    language: Language
    summary_version: str
    requires_human_review: Literal[True]
    provenance: Provenance
    observed: SummaryObserved
    experimental: SummaryExperimental
    derived: SummaryDerived
    sections: dict[str, Section]
    unavailable_sections: list[str]


# ---------------------------------------------------------------- /simulate (request)

class SimZoneIn(Contract):
    zone_id: OpaqueId
    capacity_people: Capacity | None
    occupancy_people: People | None
    occupancy_at: TimeT | None


class SimIncidentIn(Contract):
    incident_id: OpaqueId
    introduced_at: TimeT
    zone_id: OpaqueId | None
    category: Category | None
    priority: Priority | None
    status: IncidentStatus | None


class SimStaffIn(Contract):
    staff_id: OpaqueId
    status: StaffStatus | None


class OccupancySurge(Contract):
    type: Literal["occupancy_surge"]
    at: TimeT
    zone_id: OpaqueId
    percent: Annotated[int, Field(ge=1, le=500)]


class SetStaffAvailability(Contract):
    type: Literal["set_staff_availability"]
    at: TimeT
    staff_id: OpaqueId
    status: StaffStatus


class IntroduceIncident(Contract):
    type: Literal["introduce_incident"]
    at: TimeT
    incident_id: OpaqueId
    category: Category
    priority: Priority
    zone_id: OpaqueId | None = None


SimAction = Annotated[OccupancySurge | SetStaffAvailability | IntroduceIncident, Field(discriminator="type")]


class SimScenario(Contract):
    scenario_id: OpaqueId
    actions: Annotated[list[SimAction], Field(min_length=1, max_length=MAX_SIM_ACTIONS)]


class SimulateRequest(Contract):
    simulation_id: SnapshotId
    snapshot_id: SnapshotId
    event_id: UuidT
    baseline_kind: Literal["fictional", "imported"]
    at: TimeT
    zones: Annotated[list[SimZoneIn], Field(max_length=MAX_SIM_ZONES)]
    incidents: Annotated[list[SimIncidentIn], Field(max_length=MAX_INCIDENTS)]
    staff: Annotated[list[SimStaffIn], Field(max_length=MAX_STAFF)]
    scenario: SimScenario


# ---------------------------------------------------------------- /simulate (response)

class SimZoneOut(Out):
    zone_id: str
    capacity_people: int | None
    occupancy_people: int | None
    occupancy_at: OTime | None
    occupancy_basis: Literal["baseline", "scenario"]
    utilisation: float | None
    origin: Literal["baseline", "scenario"]


class SimIncidentOut(Out):
    incident_id: str
    introduced_at: OTime
    zone_id: str | None
    category: str | None
    priority: str | None
    status: str | None
    origin: Literal["baseline", "scenario"]


class SimStaffOut(Out):
    staff_id: str
    status: str | None
    origin: Literal["baseline", "scenario"]


class SimState(Out):
    at: OTime
    zones: list[SimZoneOut]
    incidents: list[SimIncidentOut]
    staff: list[SimStaffOut]
    staff_by_status: dict[str, int]
    open_incidents: int


class AppliedChange(Out):
    index: int
    type: str
    at: OTime
    subject_id: str | None
    before: dict[str, int | str | None] | None
    after: dict[str, int | str | None] | None


class Rejection(Out):
    index: int
    type: str
    reason: str


class SimulationOutcome(Out):
    simulation_id: str
    snapshot_id: str
    event_id: OUuid
    scenario_id: str
    provenance: Literal["simulation"] = "simulation"
    hypothetical: Literal[True] = True
    requires_human_review: Literal[True] = True
    baseline_kind: Literal["fictional", "imported"]
    status: Literal["applied", "rejected"]
    rejected: Rejection | None
    baseline_revision: str
    final_revision: str | None
    started_at: OTime
    ended_at: OTime
    applied: list[AppliedChange]
    baseline: SimState
    final: SimState | None
    note: str = ("A hypothetical result computed on a copy of the supplied snapshot. It changes no incident, "
                 "assignment, availability or occupancy record and is not a forecast or a safety statement.")


# ---------------------------------------------------------------- /crowd (request)

class CrowdObservationIn(Contract):
    observed_at: TimeT
    people_count: People
    capacity: Capacity
    area_m2: Annotated[float, Field(gt=0, le=1e9)] | None = None
    source: CrowdSource


class CrowdZoneIn(Contract):
    zone_id: UuidT
    observations: Annotated[list[CrowdObservationIn], Field(max_length=MAX_OBSERVATIONS_PER_ZONE)]


class CrowdRequest(Contract):
    snapshot_id: SnapshotId
    event_id: UuidT
    as_of: TimeT
    zones: Annotated[list[CrowdZoneIn], Field(min_length=1, max_length=MAX_CROWD_ZONES)]

    @model_validator(mode="after")
    def bounded_total(self):
        if sum(len(zone.observations) for zone in self.zones) > MAX_OBSERVATIONS_TOTAL:
            raise ValueError("too many observations in total")
        return self


# ---------------------------------------------------------------- /crowd (response)

class LatestObservation(Out):
    state: Literal["observed", "stale", "none"]
    observed_at: OTime | None
    people_count: int | None
    capacity: int | None
    source: CrowdSource | None
    count_basis: Literal["synthetic", "observed"] | None
    age_seconds: float | None


class CrowdDerived(Out):
    """Arithmetic on the latest supplied count. The levels are demonstration settings, not a crowd-safety standard."""
    occupancy_ratio: float | None
    level: Literal["low", "moderate", "high", "over_capacity", "unknown"]
    trend: Literal["increasing", "stable", "decreasing", "unknown"]
    trend_people_per_min: float | None
    over_capacity_by: int | None


class ForecastItem(Out):
    """Shaped like shared/contracts/crowd.schema.json."""
    event_id: OUuid
    zone_id: OUuid
    observed_at: OTime
    target_at: OTime
    horizon_minutes: Literal[5, 10, 15]
    estimated_count: int | None
    capacity: int
    uncertainty: None = None
    source: CrowdSource
    quality: Literal["known", "stale", "unknown"]
    model_version: str
    simulation: bool


class CrowdForecastOut(Out):
    label: Literal["experimental"] = "experimental"
    quality: Literal["known", "stale", "unknown"]
    method: str | None
    model_version: str | None
    note: str
    items: list[ForecastItem]


class HorizonState(Out):
    horizon_minutes: int
    state: str


class CrowdRiskOut(Out):
    label: Literal["experimental"] = "experimental"
    policy: str
    state: Literal["PREDICTED_EXCEEDANCE", "ELEVATED_ATTENTION", "NO_SIGNAL", "UNKNOWN", "OBSERVED_OVER_CAPACITY"]
    horizon_states: list[HorizonState]
    reasons: list[str]


class CrowdZoneOut(Out):
    zone_id: OUuid
    simulation: bool
    observation: LatestObservation
    derived: CrowdDerived
    forecast: CrowdForecastOut
    risk: CrowdRiskOut


class CrowdAssessment(Out):
    snapshot_id: str
    event_id: OUuid
    as_of: OTime
    requires_human_review: Literal[True] = True
    provenance: Literal["supplied_observations"] = "supplied_observations"
    real_time: Literal[False] = False
    zones: list[CrowdZoneOut]
    note: str = ("Computed only from the observations supplied in this request. A forecast or risk state is "
                 "an experimental advisory signal, not a measurement, and an absent signal is not a safety assurance.")

