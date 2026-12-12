import re
import subprocess
import sys
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sentra_ai.crowd.forecast import forecast_zone, load_forecaster
from sentra_ai.impact import (
    HistoryProvenance, ImpactRequest, IncidentLocation, RejectedScenarioError, ResponderProfile,
    RouteQuery, ZoneArea, ZoneHistory, analyze_impact,
)
from sentra_ai.impact_briefing import render_impact
from sentra_ai.impact_demo import extra_scenarios, fictional_request
from sentra_ai.routing import Edge, Graph, Node
from sentra_ai.schemas import Contract, Location
from sentra_ai.simulation import (
    AdvanceClock, IntroduceIncident, Scenario, SetCongestion, SetEdgeClosed, SetOccupancy,
    SetStaffAvailability, SimStaff, SimulationContext, run_scenario,
)
from sentra_ai.simulation_demo import fictional_festival

DEMO = ("baseline", "access-closure", "increased-occupancy", "medical-incident",
        "reduced-availability", "combined")


@pytest.fixture
def world():
    baseline, scenarios = fictional_festival()
    return baseline, {**scenarios, **extra_scenarios(baseline)}, fictional_request(baseline.context)


def script(baseline, *actions, baseline_revision=None):
    return Scenario(baseline.context, "test-what-if", actions, baseline_revision)


def analyze(world, name, **changes):
    baseline, scenarios, request = world
    return analyze_impact(baseline, scenarios[name], replace(request, **changes))


def by(items, name, value):
    return next(item for item in items if getattr(item, name) == value)


def location(baseline, longitude, *, age_s=0, accuracy=5.0):
    at = (baseline.at - timedelta(seconds=age_s)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return Location(zone_id=None, coordinates={"latitude": 45.0, "longitude": longitude},
                    observed_at=at, accuracy_m=accuracy, source="manual")


def history(baseline, zone_id, last, *, step=2, points=16, source="synthetic"):
    declared = HistoryProvenance(baseline.context, baseline.revision, zone_id, source)
    return ZoneHistory(zone_id, tuple(
        (baseline.at - timedelta(minutes=points - 1 - i), last - step * (points - 1 - i))
        for i in range(points)), declared)


def as_imported(baseline):
    context = replace(baseline.context, baseline_kind="imported", source_snapshot_ref="rev-7")
    return replace(baseline, context=context, **{
        name: tuple(replace(row, context=context) for row in getattr(baseline, name))
        for name in ("zones", "incidents", "staff")})


def walk(value):
    yield value
    if is_dataclass(value):
        for field in fields(value):
            yield from walk(getattr(value, field.name))
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from walk(item)


# ---- isolation and rejection ----------------------------------------------

@pytest.mark.parametrize("name", DEMO)
def test_demo_analysis_is_deterministic_isolated_and_marked(world, name):
    baseline, scenarios, request = world
    untouched, _ = fictional_festival()
    final = run_scenario(baseline, scenarios[name]).final
    first = analyze(world, name)
    assert first == analyze(world, name)
    assert baseline == untouched and run_scenario(baseline, scenarios[name]).final == final
    source = first.provenance
    assert source.context == baseline.context and source.context.provenance == "simulation"
    assert (source.scenario_id, source.baseline_at, source.final_at) == (name, baseline.at, final.at)
    for section in (first.routes, first.zones, first.forecasts, first.staff, first.dispatch):
        assert section and all(item.context == baseline.context for item in section)
    assert not any(isinstance(item, Contract) for item in walk(first))
    with pytest.raises(FrozenInstanceError):
        first.zones[0].change = "changed"
    for language, banner in (("en", "SIMULATION"), ("ro", "SIMULARE")):
        text = render_impact(first, language=language)
        assert text.startswith(banner) and text == render_impact(first, language=language)
        assert not re.search(r"\bETA\b", text)


def test_input_order_does_not_change_the_result(world):
    baseline, scenarios, request = world
    reordered = replace(baseline, zones=baseline.zones[::-1], staff=baseline.staff[::-1])
    shuffled = replace(request, routes=request.routes[::-1], responders=request.responders[::-1])
    first = analyze(world, "combined")
    second = analyze_impact(reordered, scenarios["combined"], shuffled)
    assert (first.routes, first.zones, first.staff, first.dispatch) == (
        second.routes, second.zones, second.staff, second.dispatch)
    assert [z.zone_id for z in first.zones] == ["entrance", "first-aid", "stage-yard"]


@pytest.mark.parametrize("changes", [
    {"simulation_id": "another"}, {"source_event_id": "00000000-0000-0000-0000-000000000381"}])
def test_mismatched_contexts_are_rejected(world, changes):
    baseline, scenarios, request = world
    foreign = replace(baseline.context, **changes)
    with pytest.raises(ValueError, match="source event"):
        analyze_impact(baseline, replace(scenarios["combined"], context=foreign), request)
    with pytest.raises(ValueError, match="source event"):
        analyze_impact(baseline, scenarios["combined"], fictional_request(foreign))


def test_failed_scenario_gives_no_analysis(world):
    with pytest.raises(RejectedScenarioError, match="unknown edge_id") as error:
        analyze(world, "invalid-action")
    assert error.value.rejected.index == 0


@pytest.mark.parametrize("changes,reason", [
    ({"routes": (RouteQuery("q", "gate", "nowhere"),)}, "unknown routing node"),
    ({"routes": (RouteQuery("q", "gate", "stage"),) * 2}, "duplicate"),
    ({"responders": (ResponderProfile("ghost", (), ()),)}, "unknown identifier"),
    ({"responders": (ResponderProfile("demo-responder", ("wizard",), ()),)}, "role"),
    ({"responders": (ResponderProfile("demo-responder", "staff", ()),)}, "role"),
    ({"zone_areas": (ZoneArea("entrance", 0),)}, "area"),
    ({"zone_areas": (ZoneArea("ghost", 1),)}, "unknown identifier"),
])
def test_invalid_requests_are_rejected(world, changes, reason):
    with pytest.raises(ValueError, match=reason):
        analyze(world, "baseline", **changes)


# ---- comparison and routing -----------------------------------------------

def test_no_op_comparison_reports_nothing_changed(world):
    found = analyze(world, "baseline")
    assert found.actions == ()
    assert {r.change for r in found.routes} == {"unchanged"}
    assert {(z.change, z.people_difference, z.exceedance) for z in found.zones} == {
        ("unchanged", 0, "not_over")}
    assert {s.change for s in found.staff} == {"unchanged"}
    assert [d.incident_change for d in found.dispatch] == ["unchanged"]


def test_closure_uses_the_alternative_route_and_declared_unit(world):
    route = by(analyze(world, "access-closure").routes, "change", "changed")
    assert route.before.path == ("gate", "stage") and route.after.path == ("gate", "aid", "stage")
    assert route.after.edge_ids == ("gate-aid", "aid-stage")
    assert (route.cost_difference, route.cost_difference_percent) == (3.0, 150.0)
    assert route.cost_unit == "fictional-cost-unit" and route.path_changed
    text = render_impact(analyze(world, "access-closure"))
    assert "gate > aid > stage, cost 5 fictional-cost-unit" in text
    assert "minutes" not in text and " m " not in text


def test_unreachable_and_reopened_destinations(world):
    isolated = analyze(world, "stage-isolated")
    assert {(r.availability, r.change, r.cost_difference, r.cost_difference_percent)
            for r in isolated.routes} == {("newly_unreachable", "removed", None, None)}
    baseline, _, request = world
    closed = run_scenario(baseline, extra_scenarios(baseline)["stage-isolated"]).final
    reopen = script(closed, SetEdgeClosed(closed.at, "gate-stage", False),
                    baseline_revision=closed.revision)
    reopened = analyze_impact(closed, reopen, request)
    route = by(reopened.routes, "availability", "newly_reachable")
    assert route.change == "introduced" and route.cost_difference is None
    still = analyze_impact(closed, script(closed, baseline_revision=closed.revision), request)
    assert {r.availability for r in still.routes} == {"unreachable"}


def test_zero_cost_baseline_has_no_percentage_and_no_graph_is_unavailable(world):
    baseline, _, request = world
    graph = Graph((Node("a"), Node("b")), (Edge("a-b", "a", "b", 0),))
    flat = replace(baseline, graph=graph, zones=(), incidents=(), staff=())
    asked = replace(request, routes=(RouteQuery("q", "a", "b"),), responders=())
    slower = script(flat, SetCongestion(flat.at, "a-b", 2, flat.graph_cost_unit))
    route = analyze_impact(flat, slower, asked).routes[0]
    assert route.cost_difference == 2 and route.cost_difference_percent is None
    assert "percentage not defined" in render_impact(analyze_impact(flat, slower, asked))
    bare = replace(flat, graph=None, graph_cost_unit=None)
    route = analyze_impact(bare, script(bare), asked).routes[0]
    assert (route.availability, route.before.total_cost) == ("unavailable", None)


# ---- crowd ----------------------------------------------------------------

def test_occupancy_above_capacity_is_compared_and_does_not_close_routes(world):
    found = analyze(world, "increased-occupancy")
    zone = by(found.zones, "zone_id", "stage-yard")
    assert (zone.before.people, zone.after.people, zone.people_difference) == (240, 330, 90)
    assert zone.after.current == zone.after.last_known
    assert zone.after.current.occupancy_percent == pytest.approx(110)
    assert zone.percent_point_difference == pytest.approx(30)
    assert (zone.before.current.remaining_capacity, zone.after.current.over_capacity_by) == (60, 30)
    assert zone.exceedance == "newly_over" and zone.after.basis == "scripted"
    assert {r.change for r in found.routes} == {"unchanged"}


def test_area_gives_density_and_missing_values_stay_missing(world):
    found = analyze(world, "increased-occupancy", zone_areas=(ZoneArea("stage-yard", 200),))
    zone = by(found.zones, "zone_id", "stage-yard")
    assert (zone.before.current.density_per_m2, zone.after.current.density_per_m2) == (1.2, 1.65)
    assert by(found.zones, "zone_id", "entrance").density_difference is None
    assert "density per m2 1.2 -> 1.65" in render_impact(found)

    baseline, _, request = world
    entrance, stage, aid = baseline.zones
    sparse = replace(baseline, zones=(
        replace(entrance, capacity_people=None), replace(stage, occupancy_at=None),
        replace(aid, occupancy_people=None, occupancy_at=None)))
    found = analyze_impact(sparse, script(sparse, SetOccupancy(sparse.at, "first-aid", 7)), request)
    entrance, aid, stage = found.zones
    assert entrance.after.current.occupancy_percent is None and entrance.exceedance == "unavailable"
    assert stage.after.quality == "undated" and stage.after.age_seconds is None
    assert stage.after.current is None and stage.exceedance == "unavailable"
    assert stage.last_known_exceedance == "not_over"
    assert aid.change == "introduced" and aid.before.people is None
    assert aid.people_difference is None and aid.before.quality == "no_count"


def test_advancing_the_clock_makes_counts_stale_without_refreshing(world):
    found = analyze(world, "stale-after-clock")
    for zone in found.zones:
        assert (zone.before.quality, zone.after.quality) == ("known", "stale")
        assert zone.after.observed_at == zone.before.observed_at and zone.after.age_seconds == 600
        assert zone.after.level == "unknown" and zone.change == "unchanged"
    text = render_impact(found)
    assert "stale (age 600 s" in text and "by last known counts, not current" in text
    assert "by last known" not in render_impact(analyze(world, "baseline"))


# ---- forecasting ----------------------------------------------------------

def test_missing_history_means_no_forecast(world):
    found = analyze(world, "combined")
    assert {(f.before.status, f.before.reason, f.after.reason) for f in found.forecasts} == {
        ("unavailable", "no_history", "no_history")}
    assert all(f.before.forecast is None and f.before.risk is None for f in found.forecasts)


def test_supplied_history_keeps_forecast_target_semantics(world):
    baseline, _, request = world
    rows = (history(baseline, "stage-yard", 240),)
    short = script(baseline, AdvanceClock(baseline.at + timedelta(seconds=60)))
    found = analyze_impact(baseline, short, replace(request, histories=rows))
    item = by(found.forecasts, "zone_id", "stage-yard")
    assert item.before.status == item.after.status == "forecast"
    assert item.before.forecast.method == "linear_regression"
    assert item.before.forecast.simulation is True
    for side in (item.before, item.after):
        assert [p.target_at for p in side.forecast.horizons] == [
            baseline.at + timedelta(minutes=h) for h in (5, 10, 15)]
        assert side.risk.policy == "trend"
    assert item.after.forecast.issued_at == baseline.at + timedelta(seconds=60)
    # the same call the forecaster would make directly
    from sentra_ai.crowd.density import Observation
    direct = forecast_zone(
        [Observation(baseline.context.simulation_id, "stage-yard", at, count, None, 300, "synthetic")
         for at, count in rows[0].points], baseline.at, load_forecaster())
    assert item.before.forecast == direct
    assert "+5 min from the count" in render_impact(found)


def test_unrepresentable_forecast_targets_are_not_labelled_stale(world):
    baseline, _, request = world
    at = datetime.max.replace(tzinfo=timezone.utc)
    zone = replace(by(baseline.zones, "zone_id", "stage-yard"), occupancy_at=at)
    baseline = replace(baseline, at=at, zones=(zone,), incidents=())
    rows = history(baseline, zone.zone_id, zone.occupancy_people)
    result = analyze_impact(baseline, script(baseline), replace(request, histories=(rows,)))
    forecast = by(result.forecasts, "zone_id", zone.zone_id)
    for side in (forecast.before, forecast.after):
        assert (side.status, side.reason) == ("unavailable", "forecast_unavailable")
        assert side.forecast.quality == "unknown" and not side.forecast.horizons
        assert side.risk.state == "UNKNOWN"
    assert "forecast targets unavailable" in render_impact(result)
    assert "ținte de prognoză indisponibile" in render_impact(result, language="ro")


def test_scripted_and_stale_states_are_not_forecast(world):
    baseline, scenarios, request = world
    asked = replace(request, histories=(history(baseline, "stage-yard", 240),))
    scripted = by(analyze_impact(baseline, scenarios["increased-occupancy"], asked).forecasts,
                  "zone_id", "stage-yard")
    assert scripted.before.status == "forecast"
    assert (scripted.after.status, scripted.after.reason, scripted.after.forecast) == (
        "unavailable", "scripted_state", None)
    stale = by(analyze_impact(baseline, scenarios["stale-after-clock"], asked).forecasts,
               "zone_id", "stage-yard")
    assert (stale.after.status, stale.after.reason) == ("unavailable", "stale")
    assert stale.after.risk.state == "UNKNOWN"
    assert all(p.estimated_count is None for p in stale.after.forecast.horizons)


@pytest.mark.parametrize("change", [
    lambda points, at: points[:-1],  # does not end with the baseline count
    lambda points, at: (*points[:-1], (at, 239)),
    lambda points, at: (*points, (at + timedelta(minutes=1), 241)),
    lambda points, at: points[::-1],
    lambda points, at: (),
])
def test_incompatible_history_is_rejected(world, change):
    baseline = world[0]
    rows = history(baseline, "stage-yard", 240)
    found = analyze(world, "baseline",
                    histories=(replace(rows, points=change(rows.points, baseline.at)),))
    item = by(found.forecasts, "zone_id", "stage-yard")
    for side in (item.before, item.after):
        assert (side.status, side.reason, side.forecast, side.risk) == (
            "unavailable", "invalid_history", None, None)


# ---- dispatch -------------------------------------------------------------

def test_new_medical_incident_has_candidates_and_no_baseline_result(world):
    item = by(analyze(world, "medical-incident").dispatch, "incident_id", "demo-medical")
    assert item.before is None and item.incident_change == "introduced"
    assert item.eligibility_change == item.ranking_change == "introduced"
    assert item.became_eligible == ()
    assert item.after.eligible == ("demo-responder",)
    assert item.after.ranking_basis == "identifier_order"
    assert "coordinates missing" in item.after.ranking[0].reason
    reasons = dict(item.after.excluded)["demo-steward"]
    assert [r.split(":")[0] for r in reasons] == ["ROLE_MISSING", "QUALIFICATION_MISSING"]


def test_unsupported_category_gets_no_policy_and_no_candidates(world):
    item = analyze(world, "combined").dispatch[0]
    assert item.incident_id == "demo-logistics"
    assert item.before.status == item.after.status == "no_policy"
    assert item.after.eligible == () and item.eligibility_change == "unavailable"


def test_reduced_availability_leaves_no_candidate(world):
    found = analyze(world, "no-responder")
    medical = by(found.dispatch, "incident_id", "demo-medical")
    assert medical.after.eligible == () and medical.after.undetermined == ()
    assert "no eligible responder" in render_impact(found)

    baseline, _, request = world
    medical_only = run_scenario(baseline, script(
        baseline, IntroduceIncident(baseline.at, "m1", "medical", "urgent"))).final
    busy = script(medical_only, SetStaffAvailability(medical_only.at, "demo-responder", "busy"),
                  baseline_revision=medical_only.revision)
    item = by(analyze_impact(medical_only, busy, request).dispatch, "incident_id", "m1")
    assert item.became_ineligible == ("demo-responder",) and item.became_eligible == ()
    assert item.eligibility_change == item.ranking_change == "changed"
    back = run_scenario(medical_only, busy).final
    free = script(back, SetStaffAvailability(back.at, "demo-responder", "available"),
                  baseline_revision=back.revision)
    item = by(analyze_impact(back, free, request).dispatch, "incident_id", "m1")
    assert item.became_eligible == ("demo-responder",)


def test_without_profiles_eligibility_is_undetermined_not_invented(world):
    found = analyze(world, "medical-incident", responders=())
    side = by(found.dispatch, "incident_id", "demo-medical").after
    assert side.eligible == () and side.undetermined == ("demo-responder", "demo-steward")
    assert "undetermined" in render_impact(found) and "no eligible" not in render_impact(found)
    busy = by(analyze(world, "combined", responders=()).dispatch, "incident_id", "demo-medical").after
    assert busy.excluded == (("demo-responder", ("NOT_AVAILABLE: status is busy.",)),)
    assert busy.undetermined == ("demo-steward",)


def test_usable_positions_give_the_existing_distance_order(world):
    baseline, scenarios, request = world
    two = replace(baseline, staff=(*baseline.staff, SimStaff(baseline.context, "a-far", "available")))
    medic = ("medical_responder",), ("first_aid",)
    asked = replace(
        request,
        responders=(ResponderProfile("demo-responder", *medic, location(baseline, 25.001)),
                    ResponderProfile("a-far", *medic, location(baseline, 25.003))),
        incident_locations=(IncidentLocation("demo-medical", location(baseline, 25.0)),))
    side = by(analyze_impact(two, scenarios["medical-incident"], asked).dispatch,
              "incident_id", "demo-medical").after
    assert side.ranking_basis == "geometric_distance"
    assert [c.staff_id for c in side.ranking] == ["demo-responder", "a-far"]
    assert all("Travel time and workload are unavailable" in c.reason for c in side.ranking)

    # Positions that age out during the scenario fall back and are not comparable.
    start = run_scenario(two, scenarios["medical-incident"]).final
    later = script(start, AdvanceClock(start.at + timedelta(minutes=20)),
                   baseline_revision=start.revision)
    item = by(analyze_impact(start, later, asked).dispatch, "incident_id", "demo-medical")
    assert item.after.ranking_basis == "identifier_order"
    assert item.eligibility_change == "unchanged" and item.ranking_change == "not_comparable"


def test_one_responder_for_two_incidents_is_reported(world):
    baseline, _, request = world
    both = script(baseline, IntroduceIncident(baseline.at, "m1", "medical", "urgent"),
                  IntroduceIncident(baseline.at, "m2", "medical", "critical"))
    found = analyze_impact(baseline, both, request)
    assert [(s.staff_id, s.incident_ids) for s in found.shared_responders] == [
        ("demo-responder", ("m1", "m2"))]
    assert "served at once" in render_impact(found)


def test_risk_state_for_an_over_capacity_history_is_translated(world):
    baseline, _, request = world
    crowded = replace(baseline, zones=(
        baseline.zones[0], replace(baseline.zones[1], occupancy_people=320), baseline.zones[2]))
    found = analyze_impact(crowded, script(crowded), replace(
        request, histories=(history(crowded, "stage-yard", 320),)))
    assert by(found.forecasts, "zone_id", "stage-yard").after.risk.state == "OBSERVED_OVER_CAPACITY"
    assert "OBSERVED" not in render_impact(found) + render_impact(found, language="ro")
    assert "latest count over capacity" in render_impact(found)


# ---- briefing and compatibility -------------------------------------------

@pytest.mark.parametrize("name", [*DEMO, "stage-isolated", "no-responder", "stale-after-clock"])
def test_english_and_romanian_carry_the_same_values(world, name):
    found = analyze(world, name, zone_areas=(ZoneArea("entrance", 50),))
    english, romanian = (render_impact(found, language=x) for x in ("en", "ro"))
    assert re.findall(r"\d+(?:\.\d+)?", english) == re.findall(r"\d+(?:\.\d+)?", romanian)
    assert len(english.splitlines()) == len(romanian.splitlines())
    for zone in found.zones:
        assert f"{zone.zone_id}: people {zone.before.people} -> {zone.after.people}" in english
    with pytest.raises(ValueError, match="language"):
        render_impact(found, language="de")


def test_cost_unit_and_import_provenance_survive_without_routes(world):
    baseline, _, request = world
    context = replace(baseline.context, baseline_kind="imported", source_snapshot_ref="rev-7")
    imported = replace(baseline, context=context, **{
        name: tuple(replace(row, context=context) for row in getattr(baseline, name))
        for name in ("zones", "incidents", "staff")})
    found = analyze_impact(
        imported, script(imported, SetCongestion(imported.at, "gate-stage", 1, imported.graph_cost_unit)),
        replace(request, context=context, routes=()))
    text = render_impact(found)
    assert "0 -> 1 fictional-cost-unit" in text and "No route queries" in text
    assert "imported baseline" in text and "source snapshot rev-7" in text


def test_identifiers_cannot_add_briefing_lines(world):
    plain = render_impact(analyze(world, "baseline"))
    hostile = analyze(world, "baseline", routes=(
        RouteQuery("aid-to-stage", "aid", "stage"),
        RouteQuery("x\nREAL ALERT: evacuate", "gate", "stage")))
    text = render_impact(hostile)
    assert len(text.splitlines()) == len(plain.splitlines())
    assert not any(line.startswith("REAL ALERT") for line in text.splitlines())


def test_rules_service_does_not_load_the_impact_layer():
    code = ("import sys; import sentra_ai.api.app; "
            "assert not [m for m in sys.modules if m.startswith('sentra_ai.impact') "
            "or m.startswith('sentra_ai.simulation')]")
    subprocess.run([sys.executable, "-B", "-c", code], check=True,
                   cwd=Path(__file__).resolve().parents[1])


# ---- adapter hardening ----------------------------------------------------

def medic_request(request, **changes):
    values = {"staff_id": "demo-responder", "roles": ("medical_responder",),
              "qualifications": ("first_aid",), "location": None, **changes}
    return replace(request, responders=(ResponderProfile(**values),))


@pytest.mark.parametrize("changes", [
    {"qualifications": {"first_aid": False}}, {"qualifications": {"first_aid"}},
    {"qualifications": "first_aid"}, {"qualifications": None}, {"qualifications": ("",)},
    {"qualifications": (False,)}, {"qualifications": iter(("first_aid",))},
    {"roles": {"medical_responder": False}}, {"roles": ("wizard",)}, {"roles": (1,)},
    {"location": {"zone_id": None}}, {"location": "gate"},
])
def test_malformed_profiles_never_become_eligible(world, changes):
    baseline, scenarios, request = world
    with pytest.raises(ValueError, match="responder|position"):
        analyze_impact(baseline, scenarios["medical-incident"], medic_request(request, **changes))


@pytest.mark.parametrize("field,value", [
    ("observed_at", "yesterday"), ("accuracy_m", -1.0), ("source", "guess"), ("coordinates", "x")])
def test_altered_positions_are_revalidated(world, field, value):
    baseline, scenarios, request = world
    position = location(baseline, 25.0)
    setattr(position, field, value)
    for asked in (medic_request(request, location=position),
                  replace(request, incident_locations=(IncidentLocation("demo-medical", position),))):
        with pytest.raises(ValueError, match="Location contract"):
            analyze_impact(baseline, scenarios["medical-incident"], asked)


def test_request_collections_are_not_reduced_to_mapping_keys(world):
    with pytest.raises(ValueError, match="list or tuple"):
        analyze(world, "baseline", responders={"demo-responder": False})


@pytest.mark.parametrize("positions", ["none", "fresh", "one-stale"])
def test_valid_inputs_match_the_live_dispatch(world, positions):
    from sentra_ai.config import DEFAULT_POLICY_PATH
    from sentra_ai.dispatch.eligibility import suggest_dispatch
    from sentra_ai.dispatch.policy import load_policy
    from sentra_ai.schemas import Incident, Staff

    baseline, _, request = world
    uid = "00000000-0000-0000-0000-{:012d}".format
    ids = (uid(1), uid(2), uid(3))
    scene = replace(baseline, incidents=(), staff=tuple(
        SimStaff(baseline.context, key, status)
        for key, status in zip(ids, ("available", "available", "busy"))))

    def place(longitude, age=0):
        return None if positions == "none" else location(baseline, longitude, age_s=age)

    where = [place(25.003), place(25.001, 3600 if positions == "one-stale" else 0), place(25.002)]
    target = place(25.0)
    asked = replace(
        request,
        responders=tuple(ResponderProfile(key, ["medical_responder"], ["first_aid"], spot)
                         for key, spot in zip(ids, where)),
        incident_locations=() if target is None else (IncidentLocation(uid(9), target),))
    action = IntroduceIncident(scene.at, uid(9), "medical", "urgent")
    side = analyze_impact(scene, script(scene, action), asked).dispatch[0].after

    stamp = scene.at.strftime("%Y-%m-%dT%H:%M:%SZ")
    unknown = Location(zone_id=None, coordinates=None, observed_at=stamp, accuracy_m=None,
                       source="unknown")
    event = scene.context.source_event_id
    incident = Incident(id=uid(9), event_id=event, category="medical", priority="urgent",
                        description="x", location=target or unknown, status="reported",
                        reporter_id=uid(8), assignee_id=None, source_message_id=None,
                        created_at=stamp, updated_at=stamp, version=1)
    staff = [Staff(id=key, event_id=event, display_name="x", roles=["medical_responder"],
                   qualifications=["first_aid"], status=record.status, location=spot, version=1)
             for key, record, spot in zip(ids, scene.staff, where)]
    live = suggest_dispatch(incident, staff, load_policy(DEFAULT_POLICY_PATH), scene.at)
    assert [c.staff_id for c in side.ranking] == [c.staff_id for c in live.candidates]
    assert [c.reason for c in side.ranking] == [c.reasons[1] for c in live.candidates]
    assert dict(side.excluded) == {e.staff_id: tuple(e.reasons) for e in live.excluded}


def stage_side(baseline, scenario, request, rows):
    found = analyze_impact(baseline, scenario, replace(request, histories=(rows,)))
    return by(found.forecasts, "zone_id", "stage-yard").before, found


@pytest.mark.parametrize("change,reason", [
    (lambda p: None, "unbound_history"),
    (lambda p: "trusted", "provenance_mismatch"),
    (lambda p: replace(p, context=replace(
        p.context, source_event_id="00000000-0000-0000-0000-000000000381")), "provenance_mismatch"),
    (lambda p: replace(p, context=replace(p.context, simulation_id="other")), "provenance_mismatch"),
    (lambda p: replace(p, baseline_revision="0" * 64), "provenance_mismatch"),
    (lambda p: replace(p, zone_id="entrance"), "provenance_mismatch"),
    (lambda p: replace(p, source="rumour"), "unsupported_source"),
    (lambda p: replace(p, source="staff_observation"), "unsupported_source"),  # fictional data
])
def test_unbound_or_mismatched_history_gives_no_forecast(world, change, reason):
    baseline, scenarios, request = world
    rows = history(baseline, "stage-yard", 240)
    side, found = stage_side(baseline, scenarios["baseline"], request,
                             replace(rows, provenance=change(rows.provenance)))
    assert (side.status, side.reason, side.forecast, side.risk, side.history) == (
        "unavailable", reason, None, None, None)
    assert "+5 min" not in render_impact(found)


@pytest.mark.parametrize("change", [
    lambda p: (*p, p[-1]), lambda p: (*p[:-1], (p[-1][0], 1), p[-1]),
    lambda p: ((p[0][0].replace(tzinfo=None), 1), *p[1:]), lambda p: ((p[0][0], -1), *p[1:]),
    lambda p: ((p[0][0], 10**400), *p[1:]), lambda p: dict(p),
])
def test_duplicated_contradictory_or_malformed_points_are_invalid(world, change):
    baseline, scenarios, request = world
    rows = history(baseline, "stage-yard", 240)
    side, _ = stage_side(baseline, scenarios["baseline"], request,
                         replace(rows, points=change(rows.points)))
    assert (side.status, side.reason) == ("unavailable", "invalid_history")


def test_bound_imported_history_keeps_its_source_and_targets(world):
    baseline, _, request = world
    imported = as_imported(baseline)
    rows = history(imported, "stage-yard", 240, source="access_counter")
    side, found = stage_side(imported, script(imported), replace(request, context=imported.context),
                             rows)
    assert side.status == "forecast" and side.kind == "linear_regression"
    assert side.history == rows.provenance and side.history.context.baseline_kind == "imported"
    assert side.forecast.simulation is True and side.forecast.source == "synthetic"
    assert [p.target_at for p in side.forecast.horizons] == [
        imported.at + timedelta(minutes=h) for h in (5, 10, 15)]
    english, romanian = (render_impact(found, language=x) for x in ("en", "ro"))
    assert "declared source access counter, imported data" in english
    assert "from imported baseline" in english
    assert "contor de acces" in romanian and "din baza importată" in romanian
    assert re.findall(r"\d+(?:\.\d+)?", english) == re.findall(r"\d+(?:\.\d+)?", romanian)


def test_single_point_is_labelled_a_persistence_fallback(world):
    baseline, scenarios, request = world
    side, found = stage_side(baseline, scenarios["baseline"], request,
                             history(baseline, "stage-yard", 240, points=1))
    assert (side.status, side.kind, side.history_points) == ("forecast", "persistence_fallback", 1)
    assert [p.estimated_count for p in side.forecast.horizons] == [240] * 3
    assert side.risk.state == "UNKNOWN"
    text = render_impact(found)
    assert "persistence fallback" in text and "insufficient evidence" in text


def test_stale_counts_have_no_current_capacity_state(world):
    baseline, _, request = world
    crowded = replace(baseline, zones=(
        baseline.zones[0], replace(baseline.zones[1], occupancy_people=330), baseline.zones[2]))
    found = analyze_impact(
        crowded, script(crowded, AdvanceClock(crowded.at + timedelta(minutes=10))), request)
    for zone in found.zones:
        assert zone.after.current is None and zone.exceedance == "unavailable"
        assert zone.percent_point_difference is None
        assert zone.last_known_percent_point_difference == 0
    stage = by(found.zones, "zone_id", "stage-yard")
    assert stage.before.current.over_capacity_by == 30
    assert stage.after.last_known.over_capacity_by == 30
    assert stage.last_known_exceedance == "still_over"
    line = next(x for x in render_impact(found).splitlines() if x.startswith("- stage-yard"))
    assert "current capacity state unavailable; by last known counts, not current" in line


def test_lineage_travels_with_the_analysis_and_zero_adjustment_refreshes_nothing(world):
    from sentra_ai.simulation import AdjustOccupancy

    baseline, _, request = world
    scenario = script(baseline, AdjustOccupancy(
        baseline.at + timedelta(minutes=10), "stage-yard", 0))
    found = analyze_impact(baseline, scenario, request)
    final = run_scenario(baseline, scenario).final
    source = found.provenance
    assert (source.baseline_revision, source.final_revision) == (baseline.revision, final.revision)
    assert source.lineage == final.lineage and source.lineage.parent_revision == baseline.revision
    zone = by(found.zones, "zone_id", "stage-yard")
    assert (zone.after.basis, zone.after.quality, zone.after.observed_at) == (
        "baseline", "stale", baseline.at)
    with pytest.raises(ValueError, match="revision"):
        analyze_impact(final, script(final), request)


def test_extreme_numbers_do_not_overflow(world):
    baseline, _, request = world
    for area in (10**400, 1e-320, float("inf")):
        with pytest.raises(ValueError, match="area"):
            analyze(world, "baseline", zone_areas=(ZoneArea("entrance", area),))
    graph = Graph((Node("a"), Node("b")), (Edge("a-b", "a", "b", 5e-324),))
    flat = replace(baseline, graph=graph, zones=(), incidents=(), staff=())
    asked = replace(request, routes=(RouteQuery("q", "a", "b"),), responders=())
    slower = script(flat, SetCongestion(flat.at, "a-b", 1e308, flat.graph_cost_unit))
    assert analyze_impact(flat, slower, asked).routes[0].cost_difference_percent is None
