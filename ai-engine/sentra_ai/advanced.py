"""Adapters between the 0.3.0 HTTP models and the existing engines.

The engines (summary, simulation, crowd density, forecast and risk) are reused unchanged. This module
only translates a validated request into engine inputs and an engine result into a response. It is
imported by the routes on first use, so a service that never receives these requests does not load
the simulation or crowd engines.

Nothing here reads a file, a model or the network. The crowd forecaster is the model-free linear-trend
baseline; no trained artifact is loaded.
"""
import re
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from sentra_ai.api.errors import ApiError
from sentra_ai.advanced_schemas import (
    AppliedChange, CLOCK_SKEW_SECONDS, CrowdAssessment, CrowdDerived, CrowdFact, CrowdForecastOut,
    CrowdRequest, CrowdRiskOut, CrowdZoneOut, Diagnostic, ForecastItem, HorizonState,
    LatestObservation, PredictionFact, Provenance, Rejection, ReviewItem, Section, SimIncidentOut,
    SimStaffOut, SimState, SimulateRequest, SimulationOutcome, SimZoneOut, SituationSummary,
    SummaryDerived, SummaryExperimental, SummaryObserved, SummaryRequest,
)
from typing import get_args

from sentra_ai.schemas import Incident, StaffStatus

SUMMARY_VERSION = "summary-1"
CLOSED = ("resolved", "cancelled")
_PLACEHOLDER_ID = "00000000-0000-0000-0000-000000000000"
_QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"|\([^)]*\)")


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _stamp(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _engine_error(prefix: str, error: Exception) -> ApiError:
    """A client-correctable engine refusal, with submitted values removed from the message."""
    if isinstance(error, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc']) or 'record'}: {e['msg']}" for e in error.errors(include_input=False)[:3]]
        text = "; ".join(parts)
    else:
        text = _QUOTED.sub("<value>", str(error)).splitlines()[0] if str(error) else "refused"
    return ApiError(400, "invalid_request", f"{prefix}: {text[:300]}")


def _check_clock(prefix: str, as_of: datetime, now: datetime) -> None:
    if as_of > now + timedelta(seconds=CLOCK_SKEW_SECONDS):
        raise ApiError(400, "invalid_request", f"{prefix}: as_of is later than the service clock")


# ---------------------------------------------------------------- situation summary

def situation_summary(request: SummaryRequest, now: datetime) -> SituationSummary:
    from sentra_ai.summary import OperationalSnapshot, render_briefing, summarize

    as_of = _time(request.as_of)
    _check_clock("as_of", as_of, now)
    try:
        incidents = [{
            "id": row.id, "event_id": row.event_id, "category": row.category, "priority": row.priority,
            "description": "Not supplied.",
            "location": {"zone_id": None, "coordinates": None, "observed_at": row.created_at,
                         "accuracy_m": None, "source": "unknown"},
            "status": row.status, "reporter_id": _PLACEHOLDER_ID, "assignee_id": row.assignee_id,
            "source_message_id": None, "created_at": row.created_at, "updated_at": row.updated_at, "version": 1,
        } for row in request.incidents]
        snapshot = OperationalSnapshot(
            event_id=request.event_id,
            incidents=[Incident.model_validate(row) for row in incidents],
            staff=None if request.staff is None else [{
                "id": s.id, "event_id": s.event_id, "display_name": "-", "roles": [], "qualifications": [],
                "status": s.status, "location": None, "version": 1} for s in request.staff],
            crowd=None if request.crowd is None else [{
                "event_id": c.event_id, "zone_id": c.zone_id, "observed_at": _time(c.observed_at),
                "people_count": c.people_count, "capacity": c.capacity, "source": c.source}
                for c in request.crowd],
            predictions=None if request.predictions is None else [{
                "event_id": p.event_id, "zone_id": p.zone_id, "kind": p.kind, "method": p.method,
                "observed_at": _time(p.observed_at), "issued_at": _time(p.issued_at),
                "target_at": _time(p.target_at), "horizon_minutes": p.horizon_minutes, "state": p.state,
                "simulation": p.simulation} for p in request.predictions],
            suggestions=None if request.suggestions is None else [{
                "event_id": s.event_id, "report_id": s.report_id, "candidate_id": s.candidate_id,
                "outcome": s.outcome} for s in request.suggestions],
        )
        result = summarize(snapshot, as_of)
        briefing = render_briefing(result, language=request.language)
    except (ValueError, OverflowError) as error:
        raise _engine_error("snapshot", error) from None

    stats = result.statistics
    incident_keys = ("total_incidents", "active_incidents", "by_status", "by_category", "by_priority",
                     "active_by_priority", "records_with_assignee", "records_without_assignee",
                     "active_assigned", "active_unassigned")
    sections = {
        name: Section(state=status.state, diagnostics=[
            Diagnostic(code=d.code, identifiers=[str(i) for i in d.identifiers], detail=d.detail)
            for d in status.diagnostics])
        for name, status in result.sections.items()
    }
    crowd_stats, prediction_stats = stats["crowd"], stats["predictions"]
    return SituationSummary(
        snapshot_id=request.snapshot_id, event_id=result.event_id, as_of=_stamp(result.as_of),
        language=request.language, summary_version=SUMMARY_VERSION, requires_human_review=True,
        provenance=Provenance(),
        observed=SummaryObserved(
            incidents={key: stats[key] for key in incident_keys},
            staff_by_status=stats["staff_by_status"],
            crowd=None if result.crowd_conditions is None else [CrowdFact(
                zone_id=c.observation.zone_id, observed_at=_stamp(c.observation.observed_at),
                people_count=c.observation.people_count, capacity=c.observation.capacity,
                source=c.observation.source,
                count_basis="synthetic" if c.observation.source == "synthetic" else "observed",
                quality=c.quality, age_seconds=c.age_seconds, over_capacity=c.last_count_over_capacity)
                for c in result.crowd_conditions]),
        experimental=SummaryExperimental(
            predictions=None if result.experimental_predictions is None else [PredictionFact(
                zone_id=p.evidence.zone_id, kind=p.evidence.kind, method=p.evidence.method,
                observed_at=_stamp(p.evidence.observed_at), issued_at=_stamp(p.evidence.issued_at),
                target_at=_stamp(p.evidence.target_at), horizon_minutes=p.evidence.horizon_minutes,
                state=p.evidence.state, quality=p.quality, simulation=p.evidence.simulation)
                for p in result.experimental_predictions],
            counts=prediction_stats),
        derived=SummaryDerived(
            review_items=[ReviewItem(kind=i.kind, evidence_ids=[e.replace("+00:00", "Z") for e in i.evidence_ids], unassigned=i.unassigned)
                          for i in result.attention],
            omitted_review_items=result.omitted_attention,
            crowd_counts=crowd_stats,
            unconfirmed_suggestions=stats["unconfirmed_suggestions"],
            briefing=briefing),
        sections=sections,
        unavailable_sections=sorted(name for name, status in sections.items() if status.state == "unavailable"),
    )


# ---------------------------------------------------------------- digital twin

_KIND = {"AdjustOccupancy": "occupancy_surge", "IntroduceIncident": "introduce_incident",
         "SetStaffAvailability": "set_staff_availability"}


def _half_up(people: int, percent: int) -> int:
    """round(people * percent / 100), halves upward, in exact integer arithmetic."""
    return (people * percent * 2 + 100) // 200


def _state(snapshot, baseline_incidents: set[str], baseline_staff: dict[str, str | None]) -> SimState:
    zones = [SimZoneOut(
        zone_id=z.zone_id, capacity_people=z.capacity_people, occupancy_people=z.occupancy_people,
        occupancy_at=_stamp(z.occupancy_at), occupancy_basis=z.occupancy_basis,
        utilisation=None if not z.capacity_people or z.occupancy_people is None else z.occupancy_people / z.capacity_people,
        origin="scenario" if z.occupancy_basis == "scenario" else "baseline") for z in snapshot.zones]
    incidents = [SimIncidentOut(
        incident_id=i.incident_id, introduced_at=_stamp(i.introduced_at), zone_id=i.zone_id,
        category=i.category, priority=i.priority, status=i.status,
        origin="baseline" if i.incident_id in baseline_incidents else "scenario") for i in snapshot.incidents]
    staff = [SimStaffOut(
        staff_id=s.staff_id, status=s.status,
        origin="scenario" if baseline_staff.get(s.staff_id) != s.status else "baseline") for s in snapshot.staff]
    by_status = dict.fromkeys((*get_args(StaffStatus), "unspecified"), 0)
    for s in snapshot.staff:
        by_status[s.status or "unspecified"] += 1
    return SimState(at=_stamp(snapshot.at), zones=zones, incidents=incidents, staff=staff,
                    staff_by_status=by_status,
                    open_incidents=sum(i.status not in CLOSED for i in snapshot.incidents))


def _describe(kind: str, record) -> dict | None:
    if record is None:
        return None
    if kind == "AdjustOccupancy":
        return {"occupancy_people": record.occupancy_people}
    if kind == "IntroduceIncident":
        return {"category": record.category, "priority": record.priority, "status": record.status, "zone_id": record.zone_id}
    return {"status": record.status}


def simulate(request: SimulateRequest, now: datetime) -> SimulationOutcome:
    from sentra_ai.simulation import (
        AdjustOccupancy, IntroduceIncident, Scenario, SetStaffAvailability, SimIncident, SimStaff,
        SimulationContext, SimulationSnapshot, SimZone, run_scenario,
    )

    at = _time(request.at)
    _check_clock("at", at, now)
    try:
        context = SimulationContext(
            request.simulation_id, request.event_id.lower(), request.baseline_kind,
            request.snapshot_id if request.baseline_kind == "imported" else None)
        zones = tuple(SimZone(context, z.zone_id, None, z.capacity_people, z.occupancy_people,
                              None if z.occupancy_at is None else _time(z.occupancy_at)) for z in request.zones)
        incidents = tuple(SimIncident(context, i.incident_id, _time(i.introduced_at), i.zone_id,
                                      i.category, i.priority, i.status) for i in request.incidents)
        staff = tuple(SimStaff(context, s.staff_id, s.status) for s in request.staff)
        baseline = SimulationSnapshot(context, at, zones=zones, incidents=incidents, staff=staff)
        occupancy = {z.zone_id: z.occupancy_people for z in zones}
        actions = []
        for action in request.scenario.actions:
            when = _time(action.at)
            if action.type == "occupancy_surge":
                current = occupancy.get(action.zone_id)
                delta = 0 if current is None else _half_up(current, action.percent)
                if current is not None:
                    occupancy[action.zone_id] = current + delta
                actions.append(AdjustOccupancy(when, action.zone_id, delta))
            elif action.type == "set_staff_availability":
                actions.append(SetStaffAvailability(when, action.staff_id, action.status))
            else:
                actions.append(IntroduceIncident(when, action.incident_id, action.category, action.priority, action.zone_id))
        result = run_scenario(baseline, Scenario(context, request.scenario.scenario_id, tuple(actions)))
    except (ValueError, OverflowError) as error:
        raise _engine_error("snapshot", error) from None

    known_incidents = {i.incident_id for i in baseline.incidents}
    known_staff = {s.staff_id: s.status for s in baseline.staff}
    rejected = result.rejected
    return SimulationOutcome(
        simulation_id=request.simulation_id, snapshot_id=request.snapshot_id, event_id=context.source_event_id,
        scenario_id=result.scenario_id, baseline_kind=request.baseline_kind,
        status="rejected" if rejected else "applied",
        rejected=None if rejected is None else Rejection(
            index=rejected.index, type=_KIND.get(rejected.kind, rejected.kind),
            reason=_QUOTED.sub("<value>", rejected.reason)[:300]),
        baseline_revision=result.baseline.revision,
        final_revision=None if result.final is None else result.final.revision,
        started_at=_stamp(result.started_at), ended_at=_stamp(result.ended_at),
        applied=[AppliedChange(
            index=a.index, type=_KIND[a.kind], at=_stamp(a.at), subject_id=a.subject_id,
            before=_describe(a.kind, a.before), after=_describe(a.kind, a.after)) for a in result.applied],
        baseline=_state(result.baseline, known_incidents, known_staff),
        final=None if result.final is None else _state(result.final, known_incidents, known_staff),
    )


# ---------------------------------------------------------------- crowd intelligence

def crowd_assessment(request: CrowdRequest, now: datetime) -> CrowdAssessment:
    from sentra_ai.crowd.density import Observation, analyze_zone
    from sentra_ai.crowd.forecast import BASELINE, forecast_zone
    from sentra_ai.crowd.risk import DEFAULT_POLICY, assess_risk

    as_of = _time(request.as_of)
    _check_clock("as_of", as_of, now)
    event = request.event_id.lower()
    seen: set[str] = set()
    zones = []
    try:
        for zone in request.zones:
            zone_id = zone.zone_id.lower()
            if zone_id in seen:
                raise ValueError("duplicate zone in one request")
            seen.add(zone_id)
            history = sorted((Observation(
                event, zone_id, _time(o.observed_at), o.people_count, o.area_m2, o.capacity, o.source)
                for o in zone.observations), key=lambda o: o.observed_at)
            if history and history[-1].observed_at > as_of:
                raise ValueError("an observation is later than as_of")
            analysis = analyze_zone(history, as_of)
            forecast = forecast_zone(history, as_of, BASELINE)
            risk = assess_risk(history, as_of, BASELINE, policy=DEFAULT_POLICY)
            version = forecast.model_version or BASELINE.model_version
            zones.append(CrowdZoneOut(
                zone_id=zone_id, simulation=bool(analysis and analysis.source == "synthetic"),
                observation=LatestObservation(
                    state="none" if analysis is None else ("stale" if analysis.quality == "stale" else "observed"),
                    observed_at=None if analysis is None else _stamp(analysis.observed_at),
                    people_count=None if analysis is None else analysis.people_count,
                    capacity=None if analysis is None else analysis.capacity,
                    source=None if analysis is None else analysis.source,
                    count_basis=None if analysis is None else analysis.count_basis,
                    age_seconds=None if analysis is None else (as_of - analysis.observed_at).total_seconds()),
                derived=CrowdDerived(
                    occupancy_ratio=None if analysis is None else analysis.occupancy_ratio,
                    level="unknown" if analysis is None else analysis.level,
                    trend="unknown" if analysis is None else analysis.trend,
                    trend_people_per_min=None if analysis is None else analysis.trend_people_per_min,
                    over_capacity_by=None if analysis is None else analysis.over_capacity_by),
                forecast=CrowdForecastOut(
                    quality=forecast.quality, method=forecast.method, model_version=forecast.model_version,
                    note=forecast.note,
                    items=[] if analysis is None else [ForecastItem(
                        event_id=event, zone_id=zone_id, observed_at=_stamp(analysis.observed_at),
                        target_at=_stamp(h.target_at), horizon_minutes=h.horizon_minutes,
                        estimated_count=h.estimated_count, capacity=analysis.capacity,
                        source=analysis.source, quality=forecast.quality, model_version=version,
                        simulation=analysis.source == "synthetic") for h in forecast.horizons]),
                risk=CrowdRiskOut(
                    policy=risk.policy, state=risk.state,
                    horizon_states=[HorizonState(horizon_minutes=h, state=s) for h, s in risk.horizon_states],
                    reasons=list(risk.reasons))))
    except (ValueError, OverflowError) as error:
        raise _engine_error("observations", error) from None
    return CrowdAssessment(snapshot_id=request.snapshot_id, event_id=event, as_of=_stamp(as_of),
                           zones=sorted(zones, key=lambda z: z.zone_id))

