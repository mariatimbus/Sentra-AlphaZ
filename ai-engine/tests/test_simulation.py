from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timedelta, timezone

import pytest

from sentra_ai.schemas import Incident, Staff
from sentra_ai.simulation import (
    MAX_PEOPLE, AdjustOccupancy, AdvanceClock, IntroduceIncident, Scenario, SetCongestion, SetEdgeClosed,
    SetOccupancy, SetStaffAvailability, SimIncident, SimStaff, SimZone, SimulationContext,
    SimulationSnapshot, run_scenario,
)
from sentra_ai.simulation_demo import fictional_festival
from sentra_ai.summary import OperationalSnapshot


@pytest.fixture
def festival():
    return fictional_festival()


def execute(baseline, *actions):
    return run_scenario(baseline, Scenario(baseline.context, "test-what-if", actions))


def test_fictional_demo_is_repeatable_and_isolated_offline(festival):
    baseline, scenarios = festival
    equivalent, equivalent_scenarios = fictional_festival()
    assert baseline.context.provenance == "simulation"
    assert baseline.context.baseline_kind == "fictional"
    assert set(scenarios) == {"baseline", "access-closure", "increased-occupancy",
                              "medical-incident", "reduced-availability", "combined"}
    for name, scenario in scenarios.items():
        result = run_scenario(baseline, scenario)
        assert result == run_scenario(equivalent, equivalent_scenarios[name])
        assert result.final is not None and result.rejected is None
        assert result.baseline is baseline and result.context == result.final.context == scenario.context
        assert result.started_at == baseline.at
    unchanged = run_scenario(baseline, scenarios["baseline"])
    combined = run_scenario(baseline, scenarios["combined"])
    assert replace(unchanged.final, lineage=None) == baseline and unchanged.applied == ()
    assert unchanged.final.lineage.parent_revision == baseline.revision
    assert unchanged.final.revision != baseline.revision
    assert baseline.graph.edges[0].closed is False
    assert baseline.zones[1].occupancy_people == 240
    assert baseline.staff[0].status == "available"
    assert len(baseline.incidents) == 1
    assert combined.final.graph.edges[0].closed is True
    assert combined.final.graph.edges[2].congestion == 1.5
    assert combined.final.zones[1].occupancy_people == 330 > combined.final.zones[1].capacity_people
    assert combined.final.staff[0].status == "busy"
    assert combined.final.incidents[-1].category == "medical"
    assert combined.final.incidents[-1].source_incident_ref is None
    assert combined.final.incidents[-1].context.provenance == "simulation"
    assert combined.ended_at == baseline.at + timedelta(minutes=5)


def test_same_time_actions_apply_in_input_order_with_before_after_evidence(festival):
    baseline, _ = festival
    at = baseline.at + timedelta(seconds=30)
    result = execute(baseline, SetEdgeClosed(at, "gate-stage", True),
                     SetEdgeClosed(at, "gate-stage", False),
                     SetCongestion(at, "gate-stage", 2, baseline.graph_cost_unit))
    assert [item.index for item in result.applied] == [0, 1, 2]
    assert [item.at for item in result.applied] == [at] * 3
    assert [(item.before.closed, item.after.closed) for item in result.applied] == [
        (False, True), (True, False), (False, False)]
    assert result.applied[-1].before.congestion == 0
    assert result.applied[-1].after.congestion == 2
    assert baseline.graph.edges[0].congestion == 0


def test_occupancy_and_virtual_clock_do_not_alter_edges_or_create_observations(festival):
    baseline, _ = festival
    at = baseline.at + timedelta(minutes=1)
    later = at + timedelta(minutes=3)
    result = execute(baseline, SetOccupancy(at, "stage-yard", 350),
                     AdjustOccupancy(at, "stage-yard", -50), AdvanceClock(later))
    before, after = result.applied[1].before, result.applied[1].after
    assert (before.occupancy_people, after.occupancy_people) == (350, 300)
    assert result.applied[2].before == at and result.applied[2].after == later
    assert result.final.graph is baseline.graph
    assert result.final.zones[1].occupancy_at == at
    assert result.final.zones[1].occupancy_basis == "scenario"
    assert result.final.zones[0].occupancy_at == baseline.at
    assert result.final.at == later


def test_unknown_values_are_distinct_from_zero(festival):
    baseline, _ = festival
    bare = SimulationSnapshot(baseline.context, baseline.at,
                              zones=(SimZone(baseline.context, "unmeasured"),))
    assert bare.graph is None and bare.zones[0].capacity_people is None
    assert bare.zones[0].occupancy_people is None
    assert execute(bare, AdjustOccupancy(bare.at, "unmeasured", 1)).rejected
    result = execute(bare, SetOccupancy(bare.at, "unmeasured", 0))
    assert result.final.zones[0].occupancy_people == 0
    assert result.final.zones[0].capacity_people is None
    assert execute(bare, SetEdgeClosed(bare.at, "gate-stage", True)).rejected


def test_snapshot_copies_supplied_sequences_and_rows_are_frozen(festival):
    baseline, _ = festival
    zones = list(baseline.zones)
    actions = [AdvanceClock(baseline.at)]
    snapshot = replace(baseline, zones=zones)
    scenario = Scenario(baseline.context, "immutable", actions)
    zones.clear()
    actions.clear()
    assert snapshot.zones == baseline.zones
    assert len(scenario.actions) == 1
    with pytest.raises(FrozenInstanceError):
        snapshot.zones[0].occupancy_people = 1
    with pytest.raises(FrozenInstanceError):
        snapshot.graph.edges[0].closed = True


@pytest.mark.parametrize("kind", ["event", "simulation"])
def test_cross_event_and_cross_simulation_inputs_are_rejected(festival, kind):
    baseline, _ = festival
    changes = {"source_event_id": "00000000-0000-0000-0000-000000000381"} if kind == "event" else {
        "simulation_id": "another-simulation"}
    foreign = replace(baseline.context, **changes)
    for field in ("zones", "incidents", "staff"):
        with pytest.raises(ValueError, match="source event"):
            replace(baseline, **{field: (replace(getattr(baseline, field)[0], context=foreign),)})
    with pytest.raises(ValueError, match="source event"):
        run_scenario(baseline, Scenario(foreign, "foreign"))
    assert baseline.graph.edges[0].closed is False


def test_invalid_snapshot_references_and_timestamps(festival):
    baseline, _ = festival
    with pytest.raises(ValueError, match="UUID"):
        SimulationContext("sim", "not-an-event", "fictional")
    with pytest.raises(ValueError, match="identifier"):
        Scenario(baseline.context, " ")
    with pytest.raises(ValueError, match="timezone-aware"):
        replace(baseline, at=baseline.at.replace(tzinfo=None))
    with pytest.raises(ValueError, match="unknown graph node"):
        replace(baseline, zones=(replace(baseline.zones[0], node_id="missing"),))
    with pytest.raises(ValueError, match="duplicate zones"):
        replace(baseline, zones=(baseline.zones[0], baseline.zones[0]))
    with pytest.raises(ValueError, match="unknown zone"):
        replace(baseline, incidents=(replace(baseline.incidents[0], zone_id="missing"),))
    with pytest.raises(ValueError, match="after the snapshot clock"):
        replace(baseline, zones=(replace(baseline.zones[0], occupancy_at=baseline.at +
                                         timedelta(seconds=1)),))


@pytest.mark.parametrize("value", [-1, True, 0.5, float("nan"), float("inf")])
def test_invalid_occupancy_and_capacity_are_rejected(festival, value):
    baseline, _ = festival
    for field in ("occupancy_people", "capacity_people"):
        with pytest.raises(ValueError):
            replace(baseline.zones[0], **{field: value})
    assert execute(baseline, SetOccupancy(baseline.at, "entrance", value)).rejected


@pytest.mark.parametrize("value", [-1, False, float("nan"), float("inf"), "2"])
def test_invalid_routing_penalties_are_rejected(festival, value):
    baseline, _ = festival
    result = execute(baseline, SetCongestion(baseline.at, "gate-stage", value, baseline.graph_cost_unit))
    assert result.rejected and result.final is None and result.applied == ()


@pytest.mark.parametrize("action_factory,reason", [
    (lambda t: object(), "unsupported"),
    (lambda t: AdvanceClock(t.replace(tzinfo=None)), "timezone-aware"),
    (lambda t: AdvanceClock("2032-06-01T18:00:00Z"), "timezone-aware"),
    (lambda t: AdvanceClock(t - timedelta(seconds=1)), "backwards"),
    (lambda t: SetEdgeClosed(t, "missing", True), "unknown edge_id"),
    (lambda t: SetEdgeClosed(t, "gate-stage", 1), "flags"),
    (lambda t: SetCongestion(t, "gate-stage", 1, "seconds"), "unit"),
    (lambda t: AdjustOccupancy(t, "missing", 1), "unknown zone_id"),
    (lambda t: AdjustOccupancy(t, "entrance", -36), "non-negative"),
    (lambda t: AdjustOccupancy(t, "entrance", float("inf")), "integer delta"),
    (lambda t: IntroduceIncident(t, "demo-logistics", "medical", "urgent"), "duplicate incidents"),
    (lambda t: IntroduceIncident(t, "new", "medical", "urgent", "missing"), "unknown zone"),
    (lambda t: IntroduceIncident(t, "new", "unknown", "urgent"), "unknown simulated incident"),
    (lambda t: SetStaffAvailability(t, "missing", "busy"), "unknown staff_id"),
    (lambda t: SetStaffAvailability(t, "demo-responder", "unknown"), "unknown simulated staff"),
])
def test_rejected_action_discards_all_prior_changes(festival, action_factory, reason):
    baseline, _ = festival
    result = execute(baseline, SetEdgeClosed(baseline.at, "gate-stage", True),
                     action_factory(baseline.at))
    assert result.final is None and result.applied == ()
    assert result.rejected.index == 1 and reason in result.rejected.reason
    assert result.started_at == result.ended_at == baseline.at
    assert baseline.graph.edges[0].closed is False


def test_naive_or_backwards_clock_is_rejected_relative_to_virtual_snapshot(festival):
    baseline, _ = festival
    east = timezone(timedelta(hours=2))
    same_instant = baseline.at.astimezone(east)
    assert execute(baseline, AdvanceClock(same_instant)).final.at == baseline.at
    later = baseline.at + timedelta(minutes=3)
    assert execute(baseline, AdvanceClock(later), AdvanceClock(same_instant)).rejected


@pytest.mark.parametrize("extreme,offset", [(datetime.min, 1), (datetime.max, -1)])
def test_utc_conversion_overflow_rejects_snapshot_or_action_atomically(festival, extreme, offset):
    baseline, _ = festival
    invalid = extreme.replace(tzinfo=timezone(timedelta(hours=offset)))
    with pytest.raises(ValueError, match="representable UTC range"):
        replace(baseline, at=invalid)
    with pytest.raises(ValueError, match="representable UTC range"):
        replace(baseline.zones[0], occupancy_at=invalid)
    result = execute(baseline, SetEdgeClosed(baseline.at, "gate-stage", True),
                     AdvanceClock(invalid))
    assert result.rejected.index == 1
    assert "representable UTC range" in result.rejected.reason
    assert result.final is None and result.applied == ()
    assert result.started_at == result.ended_at == baseline.at
    assert not baseline.graph.edges[0].closed
    valid = extreme.replace(tzinfo=timezone.utc)
    assert SimulationSnapshot(baseline.context, valid).at == valid


@pytest.mark.parametrize("value", [MAX_PEOPLE + 1, 10**400])
def test_unrepresentable_people_rejected_in_snapshots_and_actions(festival, value):
    baseline, _ = festival
    for field in ("occupancy_people", "capacity_people"):
        with pytest.raises(ValueError, match="supported exact integer range"):
            replace(baseline.zones[0], **{field: value})
    for action in (SetOccupancy(baseline.at, "entrance", value),
                   AdjustOccupancy(baseline.at, "entrance", value - 35)):
        result = execute(baseline, SetEdgeClosed(baseline.at, "gate-stage", True), action)
        assert result.rejected.index == 1
        assert "supported exact integer range" in result.rejected.reason
        assert result.final is None and result.applied == ()
        assert baseline.zones[0].occupancy_people == 35 and not baseline.graph.edges[0].closed


def test_max_supported_occupancy_remains_finite_and_uncapped_in_impact(festival):
    from math import isfinite

    from sentra_ai.impact import ImpactRequest, ZoneArea, analyze_impact

    baseline, _ = festival
    scenario = Scenario(baseline.context, "large-count",
                        (SetOccupancy(baseline.at, "entrance", MAX_PEOPLE),))
    request = ImpactRequest(baseline.context, zone_areas=(ZoneArea("entrance", 2.0),))
    zone = next(zone for zone in analyze_impact(baseline, scenario, request).zones
                if zone.zone_id == "entrance")
    assert zone.after.people == MAX_PEOPLE
    current = zone.after.current
    assert current.over_capacity_by == MAX_PEOPLE - 100
    assert isfinite(current.occupancy_percent) and isfinite(current.density_per_m2)


def test_staff_ids_reject_case_collisions_and_preserve_opaque_spelling(festival):
    baseline, _ = festival
    opaque = SimStaff(baseline.context, "Crew-A/medic")
    with pytest.raises(ValueError, match="duplicate staff"):
        replace(baseline, staff=(opaque, replace(opaque, staff_id="crew-a/Medic")))
    roster = replace(baseline, staff=(opaque, replace(opaque, staff_id="Crew-A/lead")))
    result = execute(roster, SetStaffAvailability(roster.at, opaque.staff_id, "available"))
    assert result.final.staff[0].staff_id == "Crew-A/medic"
    assert result.final.staff[0].status == "available"


def test_bound_scenario_and_explicit_chaining(festival):
    baseline, scenarios = festival
    closure = replace(scenarios["access-closure"], baseline_revision=baseline.revision)
    first = run_scenario(baseline, closure)
    assert first.final.lineage.scenario_id == closure.scenario_id
    assert first.final.lineage.parent_revision == baseline.revision
    with pytest.raises(ValueError, match="baseline revision does not match"):
        run_scenario(replace(baseline, at=baseline.at + timedelta(seconds=1)), closure)
    next_step = Scenario(baseline.context, "reopen",
                         (SetEdgeClosed(first.ended_at, "gate-stage", False),))
    with pytest.raises(ValueError, match="chaining requires"):
        run_scenario(first.final, next_step)
    chained = run_scenario(first.final, replace(next_step, baseline_revision=first.final.revision))
    assert not chained.final.graph.edges[0].closed
    assert chained.final.lineage.parent_revision == first.final.revision
    assert chained.final.lineage.scenario_id == "reopen"
    assert first.final.graph.edges[0].closed
    altered = replace(first.final, graph=baseline.graph)
    with pytest.raises(ValueError, match="state does not match its lineage"):
        run_scenario(altered, replace(next_step, baseline_revision=altered.revision))


def test_manually_inconsistent_simulation_results_are_rejected(festival):
    baseline, scenarios = festival
    result = run_scenario(baseline, scenarios["combined"])
    foreign = replace(baseline.context, simulation_id="another")
    for changes, reason in (
        ({"context": foreign}, "baseline context"),
        ({"started_at": result.ended_at}, "start timestamp"),
        ({"ended_at": result.started_at}, "end timestamp"),
        ({"baseline": replace(baseline, staff=())}, "final lineage"),
        ({"final": replace(result.final, graph=baseline.graph)}, "final lineage"),
        ({"scenario_id": "unrelated"}, "final lineage"),
        ({"applied": tuple(reversed(result.applied))}, "execution order"),
    ):
        with pytest.raises(ValueError, match=reason):
            replace(result, **changes)
    rejected = execute(baseline, SetEdgeClosed(baseline.at, "missing", True))
    with pytest.raises(ValueError, match="no final snapshot"):
        replace(rejected, final=result.final)


def test_imported_references_required_and_fictional_live_claims_rejected(festival):
    baseline, _ = festival
    with pytest.raises(ValueError, match="requires a source snapshot reference"):
        replace(baseline.context, baseline_kind="imported")
    with pytest.raises(ValueError, match="fictional data"):
        replace(baseline.context, source_snapshot_ref="live-snapshot")
    with pytest.raises(ValueError, match="fictional data"):
        replace(baseline.incidents[0], source_incident_ref="live-incident")
    with pytest.raises(ValueError, match="fictional data"):
        replace(baseline.staff[0], source_staff_ref="live-staff")


def test_zero_adjustment_preserves_evidence_but_explicit_set_is_scripted(festival):
    baseline, _ = festival
    later = baseline.at + timedelta(minutes=10)
    observed = baseline.zones[1]
    zero = execute(baseline, AdjustOccupancy(later, observed.zone_id, 0))
    assert zero.final.at == later and zero.final.zones[1] == observed
    assert zero.applied[0].before == zero.applied[0].after == observed
    asserted = execute(baseline, SetOccupancy(later, observed.zone_id, observed.occupancy_people))
    assert asserted.final.zones[1].occupancy_at == later
    assert asserted.final.zones[1].occupancy_basis == "scenario"


def test_explicit_import_projection_leaves_authoritative_records_unchanged(incident, responder):
    live_incident, live_staff = Incident.model_validate(incident), Staff.model_validate(responder)
    before_incident, before_staff = live_incident.model_dump(), live_staff.model_dump()
    demo, _ = fictional_festival()
    context = SimulationContext("import-demo", live_incident.event_id, "imported", "source-revision-1")
    baseline = SimulationSnapshot(
        context, demo.at,
        incidents=(SimIncident(context, "sim-imported", datetime.fromisoformat(live_incident.created_at),
                               category=live_incident.category,
                               priority=live_incident.priority, status=live_incident.status,
                               source_incident_ref=live_incident.id),),
        staff=(SimStaff(context, "sim-staff", live_staff.status, live_staff.id),),
    )
    changed = execute(baseline, SetStaffAvailability(baseline.at, "sim-staff", "off_duty"),
                      IntroduceIncident(baseline.at, "new", "medical", "critical"))
    rejected = execute(baseline, SetStaffAvailability(baseline.at, "sim-staff", "off_duty"),
                       IntroduceIncident(baseline.at, "new", "medical", "critical", "missing"))
    assert changed.final.staff[0].status == "off_duty" and rejected.final is None
    assert changed.baseline.context.source_snapshot_ref == "source-revision-1"
    assert live_incident.model_dump() == before_incident and live_staff.model_dump() == before_staff
    with pytest.raises(ValueError, match="simulation context"):
        replace(baseline, incidents=(live_incident,))
    with pytest.raises(ValueError):
        OperationalSnapshot(event_id=context.source_event_id, incidents=list(changed.final.incidents))
