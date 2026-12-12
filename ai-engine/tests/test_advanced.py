"""Contract 0.3.0 operations: POST /summary, POST /simulate and POST /crowd.

Fictional identifiers and synthetic counts only; no network, no service process, no model file.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from tests.advanced_data import (
    AS_OF, ZONE_CAMP, ZONE_MAIN, crowd_request, observations, simulate_request, stamp,
    summary_incident, summary_request,
)
from tests.contract_harness import BEARER, EVENT, FOREIGN_EVENT, call, make_app, uid

ROOT = Path(__file__).resolve().parents[1]
OPERATIONS = ("/summary", "/simulate", "/crowd")
BUILDERS = {"/summary": summary_request, "/simulate": simulate_request, "/crowd": crowd_request}


def post(path, body, app=None, **kwargs):
    return call(app or make_app(), "POST", path, body=body, **kwargs)


def ok(path, body, app=None):
    result = post(path, body, app)
    assert result.status == 200, result.body
    return result.json()


# ---------------------------------------------------------------- shared protections

@pytest.mark.parametrize("path", OPERATIONS)
def test_every_operation_requires_the_bearer(path):
    for headers in ({}, {"Authorization": "Bearer wrong-token"}):
        result = call(make_app(), "POST", path, headers=headers, body=BUILDERS[path]())
        assert result.status == 401 and result.json()["code"] == "unauthorized"
        assert result.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("path", OPERATIONS)
def test_every_operation_enforces_the_event_allowlist(path):
    body = BUILDERS[path](event_id=FOREIGN_EVENT)
    if path == "/summary":  # records of the allowed event would also be refused, but the event is checked first
        body["incidents"] = []
        body["staff"] = body["crowd"] = body["predictions"] = body["suggestions"] = None
    elif path == "/simulate":
        body["zones"], body["incidents"], body["staff"] = [], [], []
        body["scenario"]["actions"] = body["scenario"]["actions"][2:]
    result = post(path, body)
    assert result.status == 403 and result.json()["code"] == "forbidden_event"


@pytest.mark.parametrize("path", OPERATIONS)
def test_unknown_fields_and_wrong_types_are_refused_without_echo(path):
    secret = "FICTIONAL-SECRET-MARKER-7431"
    result = post(path, {**BUILDERS[path](), "unexpected": secret})
    assert result.status == 400 and result.json()["code"] == "invalid_request"
    assert secret.encode() not in result.body
    result = post(path, {**BUILDERS[path](), "event_id": 7})
    assert result.status == 400


@pytest.mark.parametrize("path", OPERATIONS)
def test_malformed_json_and_empty_body_are_refused(path):
    assert call(make_app(), "POST", path, headers={**BEARER, "Content-Type": "application/json"}, raw=b"{").status == 400
    assert post(path, {}).status == 400


@pytest.mark.parametrize("path", OPERATIONS)
def test_body_byte_limit_applies(path):
    result = call(make_app(max_body_bytes=1024), "POST", path,
                  headers={**BEARER, "Content-Type": "application/json"}, raw=b"x" * 2048)
    assert result.status == 413 and result.json()["code"] == "body_too_large"


@pytest.mark.parametrize("path", OPERATIONS)
def test_responses_are_deterministic(path):
    body = BUILDERS[path]()
    first, second = post(path, body), post(path, body)
    assert first.status == second.status == 200
    assert first.body == second.body


def test_the_service_clock_bounds_as_of():
    for path, field in (("/summary", "as_of"), ("/simulate", "at"), ("/crowd", "as_of")):
        result = post(path, BUILDERS[path](**{field: "2026-12-09T12:05:00Z"}))
        assert result.status == 400 and "later than the service clock" in result.json()["message"]


# ---------------------------------------------------------------- /summary

def test_summary_separates_observed_derived_experimental_and_unavailable():
    body = ok("/summary", summary_request())
    assert body["requires_human_review"] is True and body["snapshot_id"] == "snapshot-0001"
    assert body["provenance"]["basis"] == "supplied_snapshot" and body["provenance"]["advisory"] is True
    observed = body["observed"]
    assert observed["incidents"]["total_incidents"] == 3 and observed["incidents"]["active_incidents"] == 2
    assert observed["staff_by_status"] == {"available": 1, "busy": 1, "offline_unknown": 0, "off_duty": 1}
    over, old = observed["crowd"]
    assert (over["quality"], over["over_capacity"], over["count_basis"]) == ("known", True, "observed")
    assert (old["quality"], old["count_basis"]) == ("stale", "synthetic")
    assert body["experimental"]["label"] == "experimental" and len(body["experimental"]["predictions"]) == 1
    kinds = [item["kind"] for item in body["derived"]["review_items"]]
    assert kinds == ["critical_incident", "unassigned_urgent", "observed_over_capacity", "crowd_data_gap",
                     "experimental_prediction", "unconfirmed_suggestion"]
    assert body["unavailable_sections"] == ["reported_messages"]
    assert "unconfirmed" in body["derived"]["briefing"].lower()


def test_summary_briefing_is_english_or_romanian():
    english = ok("/summary", summary_request(language="en"))
    romanian = ok("/summary", summary_request(language="ro"))
    assert english["derived"]["briefing"].startswith("Operational briefing at")
    assert romanian["derived"]["briefing"].startswith("Rezumat opera")
    assert english["observed"] == romanian["observed"]
    assert post("/summary", summary_request(language="fr")).status == 400


def test_empty_snapshot_reports_zeros_for_incidents_and_unavailable_for_the_rest():
    body = ok("/summary", summary_request(incidents=[], staff=None, crowd=None, predictions=None, suggestions=None))
    assert body["observed"]["incidents"]["total_incidents"] == 0
    assert body["observed"]["staff_by_status"] is None and body["observed"]["crowd"] is None
    assert body["experimental"]["predictions"] is None and body["derived"]["unconfirmed_suggestions"] is None
    assert body["derived"]["review_items"] == []
    assert body["unavailable_sections"] == ["crowd", "predictions", "reported_messages", "staff", "suggestions"]


def test_supplied_but_empty_sections_are_not_unavailable():
    body = ok("/summary", summary_request(incidents=[], staff=[], crowd=[], predictions=[], suggestions=[]))
    assert body["observed"]["staff_by_status"]["available"] == 0
    assert body["unavailable_sections"] == ["reported_messages"]


def test_summary_is_independent_of_record_order():
    forward = summary_request()
    backward = summary_request()
    for key in ("incidents", "staff", "crowd"):
        backward[key].reverse()
    assert post("/summary", forward).body == post("/summary", backward).body


def test_summary_carries_no_free_text_from_the_snapshot():
    body = summary_request()
    body["incidents"][0]["id"] = uid(555)
    text = post("/summary", body).body.decode()
    assert "Not supplied" not in text and "00000000-0000-0000-0000-000000000000\"" not in text
    for forbidden in ("description", "display_name", "body", "reporter"):
        assert f'"{forbidden}"' not in text


@pytest.mark.parametrize("field,value", [
    ("description", "free text"), ("messages", []), ("reporter_id", uid(3)), ("display_name", "A Person"),
])
def test_summary_refuses_free_text_and_personal_fields(field, value):
    incident = summary_incident()
    incident[field] = value
    assert post("/summary", summary_request(incidents=[incident])).status == 400
    assert post("/summary", {**summary_request(), field: value}).status == 400


@pytest.mark.parametrize("change", [
    {"incidents": [summary_incident(created_at="2026-12-09 12:00:00")]},
    {"incidents": [summary_incident(status="closed")]},
    {"incidents": [summary_incident(updated_at=stamp(30))]},          # update precedes creation
    {"incidents": [summary_incident(created_at=stamp(-5), updated_at=stamp(-5))]},   # in the future
    {"incidents": [summary_incident(event_id=FOREIGN_EVENT)]},        # record of another event
    {"incidents": [summary_incident(100), summary_incident(100, priority="low")]},   # contradictory duplicate
    {"snapshot_id": "has space"},
    {"snapshot_id": ""},
    {"as_of": "2026-12-09T12:00:00+02:00"},
])
def test_summary_refuses_inconsistent_snapshots(change):
    result = post("/summary", summary_request(**change))
    assert result.status == 400 and result.json()["code"] == "invalid_request"
    assert FOREIGN_EVENT not in result.json()["message"]


def test_summary_reports_contradictory_optional_records_as_diagnostics_not_errors():
    staff = [{"id": uid(11), "event_id": EVENT, "status": "available"},
             {"id": uid(11), "event_id": EVENT, "status": "busy"}]
    body = ok("/summary", summary_request(staff=staff))
    assert body["sections"]["staff"]["state"] == "conflicting"
    assert body["sections"]["staff"]["diagnostics"][0]["code"] == "conflict"


def test_summary_quarantines_a_malformed_prediction_and_keeps_the_rest():
    bad = summary_request()["predictions"][0]
    bad["target_at"] = stamp(-9)  # not observed_at plus the horizon
    body = ok("/summary", summary_request(predictions=[bad]))
    assert body["sections"]["predictions"]["state"] == "partial"
    assert body["observed"]["incidents"]["total_incidents"] == 3
    assert body["experimental"]["predictions"] == []


def test_summary_marks_synthetic_crowd_and_never_calls_it_observed():
    crowd = [{"event_id": EVENT, "zone_id": ZONE_MAIN, "observed_at": stamp(0.5), "people_count": 950,
              "capacity": 900, "source": "synthetic"}]
    body = ok("/summary", summary_request(crowd=crowd, predictions=None))
    assert [item["kind"] for item in body["derived"]["review_items"] if "capacity" in item["kind"]] == ["synthetic_over_capacity"]
    assert body["observed"]["crowd"][0]["count_basis"] == "synthetic"


def test_summary_input_bounds():
    many = [summary_incident(1000 + n) for n in range(1001)]
    large = make_app(max_body_bytes=1024 * 1024)
    assert post("/summary", summary_request(incidents=many), large).status == 400          # count bound
    assert post("/summary", summary_request(incidents=many)).status == 413                 # the default byte bound comes first
    assert post("/summary", summary_request(incidents=many[:1000], staff=None, crowd=None, predictions=None,
                                            suggestions=None), large).status == 200
    assert post("/summary", summary_request(suggestions=[{"event_id": EVENT, "report_id": "r", "candidate_id": "c",
                                                          "outcome": "POSSIBLE_UPDATE"}] * 501), large).status == 400


# ---------------------------------------------------------------- /simulate

def test_simulation_applies_the_three_scenario_types_on_a_copy():
    body = ok("/simulate", simulate_request())
    assert body["status"] == "applied" and body["hypothetical"] is True and body["provenance"] == "simulation"
    assert body["requires_human_review"] is True and body["rejected"] is None
    surge, loss, incident = body["applied"]
    assert (surge["type"], surge["before"], surge["after"]) == ("occupancy_surge", {"occupancy_people": 700}, {"occupancy_people": 910})
    assert (loss["before"], loss["after"]) == ({"status": "available"}, {"status": "offline_unknown"})
    assert incident["type"] == "introduce_incident" and incident["before"] is None and incident["after"]["status"] == "reported"
    baseline, final = body["baseline"], body["final"]
    assert baseline["zones"][0]["occupancy_people"] == 700 and baseline["zones"][0]["origin"] == "baseline"
    assert final["zones"][0]["occupancy_people"] == 910 and final["zones"][0]["origin"] == "scenario"
    assert final["zones"][0]["utilisation"] > 1 > baseline["zones"][0]["utilisation"]
    assert baseline["staff_by_status"]["available"] == 2 and final["staff_by_status"]["available"] == 1
    assert [i["origin"] for i in final["incidents"]] == ["baseline", "scenario"]
    assert baseline["open_incidents"] == 1 and final["open_incidents"] == 2
    assert body["baseline_revision"] != body["final_revision"]


def test_simulation_changes_nothing_that_was_supplied_and_repeats_exactly():
    request = simulate_request()
    before = json.dumps(request, sort_keys=True)
    first, second = post("/simulate", request), post("/simulate", request)
    assert json.dumps(request, sort_keys=True) == before and first.body == second.body
    unchanged = ok("/simulate", simulate_request(scenario={"scenario_id": "none", "actions": [
        {"type": "set_staff_availability", "at": AS_OF, "staff_id": uid(10), "status": "available"}]}))
    assert unchanged["baseline_revision"] == ok("/simulate", request)["baseline_revision"]


def test_surges_compound_and_round_half_up():
    request = simulate_request(zones=[{"zone_id": ZONE_MAIN, "capacity_people": 100, "occupancy_people": 5, "occupancy_at": AS_OF}],
                               scenario={"scenario_id": "s", "actions": [
                                   {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_MAIN, "percent": 10},
                                   {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_MAIN, "percent": 10}]})
    body = ok("/simulate", request)
    assert [a["after"]["occupancy_people"] for a in body["applied"]] == [6, 7]   # 5.5 -> 6, then 6.6 -> 7


def test_a_failing_action_rejects_the_whole_scenario_without_a_partial_result():
    actions = simulate_request()["scenario"]["actions"]
    actions.append({"type": "set_staff_availability", "at": AS_OF, "staff_id": uid(77), "status": "busy"})
    body = ok("/simulate", simulate_request(scenario={"scenario_id": "s", "actions": actions}))
    assert body["status"] == "rejected" and body["final"] is None and body["final_revision"] is None
    assert body["applied"] == [] and body["rejected"]["index"] == 3
    assert body["rejected"]["type"] == "set_staff_availability"
    assert str(uid(77)) not in body["rejected"]["reason"]


@pytest.mark.parametrize("action", [
    {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_CAMP, "percent": 10},     # unknown occupancy
    {"type": "occupancy_surge", "at": AS_OF, "zone_id": uid(500), "percent": 10},      # unknown zone
    {"type": "introduce_incident", "at": AS_OF, "incident_id": "incident-1", "category": "crowd", "priority": "low"},  # duplicate id
    {"type": "introduce_incident", "at": AS_OF, "incident_id": "x", "category": "crowd", "priority": "low", "zone_id": "missing"},
    {"type": "set_staff_availability", "at": stamp(5), "staff_id": uid(10), "status": "busy"},   # clock cannot move back
])
def test_unsupportable_actions_are_rejected_explicitly(action):
    body = ok("/simulate", simulate_request(scenario={"scenario_id": "s", "actions": [action]}))
    assert body["status"] == "rejected" and body["rejected"]["index"] == 0 and body["final"] is None


@pytest.mark.parametrize("action", [
    {"type": "set_staff_availability", "at": AS_OF, "role": "medical_responder", "count": 2, "status": "offline_unknown"},
    {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_MAIN, "percent": 0},
    {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_MAIN, "percent": 501},
    {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_MAIN, "percent": 10.5},
    {"type": "close_edge", "at": AS_OF, "edge_id": "e1"},
    {"type": "introduce_incident", "at": AS_OF, "incident_id": "x", "category": "weather", "priority": "low"},
])
def test_unsupported_scenario_vocabulary_is_a_validation_error(action):
    assert post("/simulate", simulate_request(scenario={"scenario_id": "s", "actions": [action]})).status == 400


def test_scenario_and_snapshot_bounds():
    action = {"type": "set_staff_availability", "at": AS_OF, "staff_id": uid(10), "status": "busy"}
    assert post("/simulate", simulate_request(scenario={"scenario_id": "s", "actions": []})).status == 400
    assert post("/simulate", simulate_request(scenario={"scenario_id": "s", "actions": [action] * 51})).status == 400
    assert post("/simulate", simulate_request(scenario={"scenario_id": "s", "actions": [action] * 50})).status == 200
    zones = [{"zone_id": f"z{n}", "capacity_people": 10, "occupancy_people": 1, "occupancy_at": AS_OF} for n in range(201)]
    assert post("/simulate", simulate_request(zones=zones)).status == 400


@pytest.mark.parametrize("change", [
    {"zones": [{"zone_id": "a", "capacity_people": 10, "occupancy_people": None, "occupancy_at": AS_OF}]},  # time without a count
    {"zones": [{"zone_id": "a", "capacity_people": 10, "occupancy_people": 1, "occupancy_at": "2026-12-09T12:01:00Z"}]},
    {"zones": [{"zone_id": "a", "capacity_people": 10, "occupancy_people": 1, "occupancy_at": AS_OF}] * 2},   # duplicate zone
    {"staff": [{"staff_id": uid(10), "status": "available"}, {"staff_id": uid(10).upper(), "status": "busy"}]},
    {"incidents": [{"incident_id": "a", "introduced_at": AS_OF, "zone_id": "unknown-zone", "category": None, "priority": None, "status": None}]},
    {"baseline_kind": "invented"},
])
def test_inconsistent_baselines_are_refused(change):
    assert post("/simulate", simulate_request(**change)).status == 400


def test_imported_and_fictional_baselines_are_both_labelled_simulation():
    for kind in ("fictional", "imported"):
        body = ok("/simulate", simulate_request(baseline_kind=kind))
        assert body["baseline_kind"] == kind and body["provenance"] == "simulation" and body["hypothetical"] is True


# ---------------------------------------------------------------- /crowd

def test_crowd_separates_observation_derived_forecast_and_risk():
    body = ok("/crowd", crowd_request())
    assert body["real_time"] is False and body["provenance"] == "supplied_observations" and body["requires_human_review"] is True
    main, camp = body["zones"]
    assert main["zone_id"] == ZONE_MAIN and main["simulation"] is True
    assert main["observation"] == {"state": "observed", "observed_at": AS_OF, "people_count": 750, "capacity": 900,
                                   "source": "synthetic", "count_basis": "synthetic", "age_seconds": 0.0}
    assert main["derived"]["level"] == "high" and main["derived"]["trend"] == "increasing"
    assert main["forecast"]["label"] == "experimental" and main["forecast"]["method"] == "linear_trend"
    assert [i["horizon_minutes"] for i in main["forecast"]["items"]] == [5, 10, 15]
    assert [i["estimated_count"] for i in main["forecast"]["items"]] == [800, 850, 900]
    assert main["risk"]["label"] == "experimental" and main["risk"]["policy"] == "trend"
    assert camp["zone_id"] == ZONE_CAMP


def test_missing_observations_are_unknown_not_empty():
    camp = ok("/crowd", crowd_request())["zones"][1]
    assert camp["observation"]["state"] == "none" and camp["observation"]["people_count"] is None
    assert camp["derived"]["level"] == "unknown" and camp["forecast"]["items"] == []
    assert camp["risk"]["state"] == "UNKNOWN" and camp["simulation"] is False


def test_a_stale_count_is_not_current_and_is_not_extrapolated():
    history = observations(16, start=40, step=1.0)  # last count 25 minutes before as_of
    zone = ok("/crowd", crowd_request(zones=[{"zone_id": ZONE_MAIN, "observations": history}]))["zones"][0]
    assert zone["observation"]["state"] == "stale" and zone["observation"]["age_seconds"] > 300
    assert zone["derived"]["level"] == "unknown" and zone["derived"]["trend"] == "unknown"
    assert zone["forecast"]["quality"] == "stale"
    assert all(item["estimated_count"] is None and item["quality"] == "stale" for item in zone["forecast"]["items"])


def test_observed_over_capacity_is_reported_as_observed():
    history = observations(3, start=2, step=1.0, base=950, per_minute=0, source="staff_observation")
    zone = ok("/crowd", crowd_request(zones=[{"zone_id": ZONE_MAIN, "observations": history}]))["zones"][0]
    assert zone["derived"]["level"] == "over_capacity" and zone["derived"]["over_capacity_by"] == 50
    assert zone["risk"]["state"] == "OBSERVED_OVER_CAPACITY" and zone["simulation"] is False
    assert zone["observation"]["count_basis"] == "observed"


def test_a_rising_count_can_raise_an_experimental_exceedance_signal_without_any_action():
    history = observations(16, base=500, per_minute=20)
    zone = ok("/crowd", crowd_request(zones=[{"zone_id": ZONE_MAIN, "observations": history}]))["zones"][0]
    assert zone["risk"]["state"] == "PREDICTED_EXCEEDANCE" and zone["risk"]["label"] == "experimental"
    assert set(zone) == {"zone_id", "simulation", "observation", "derived", "forecast", "risk"}   # no dispatch or incident fields


def test_forecast_items_follow_the_shared_crowd_contract():
    schema = json.loads((ROOT.parent / "shared" / "contracts" / "crowd.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    for zone in ok("/crowd", crowd_request())["zones"]:
        for item in zone["forecast"]["items"]:
            assert not list(validator.iter_errors(item))


def test_unsorted_history_is_ordered_but_duplicates_and_future_rows_are_refused():
    history = observations(16)
    reordered = crowd_request(zones=[{"zone_id": ZONE_MAIN, "observations": list(reversed(history))}])
    assert post("/crowd", reordered).body == post("/crowd", crowd_request(zones=[reordered["zones"][0]])).body
    assert post("/crowd", crowd_request(zones=[{"zone_id": ZONE_MAIN, "observations": history + [history[-1]]}])).status == 400
    future = history + [{**history[-1], "observed_at": "2026-12-09T12:00:30Z"}]
    assert post("/crowd", crowd_request(zones=[{"zone_id": ZONE_MAIN, "observations": future}])).status == 400


@pytest.mark.parametrize("zones", [
    [{"zone_id": ZONE_MAIN, "observations": observations(3) + [{**observations(1)[0], "source": "staff_observation", "observed_at": stamp(1)}]}],
    [{"zone_id": ZONE_MAIN, "observations": [{**o, "capacity": 800 if i else 900} for i, o in enumerate(observations(3))]}],
    [{"zone_id": ZONE_MAIN, "observations": []}, {"zone_id": ZONE_MAIN.upper(), "observations": []}],
    [{"zone_id": "not-a-uuid", "observations": []}],
    [{"zone_id": ZONE_MAIN, "observations": [{**observations(1)[0], "people_count": -1}]}],
    [{"zone_id": ZONE_MAIN, "observations": [{**observations(1)[0], "capacity": 0}]}],
    [{"zone_id": ZONE_MAIN, "observations": observations(65, start=64)}],
    [],
])
def test_inconsistent_or_oversized_observations_are_refused(zones):
    assert post("/crowd", crowd_request(zones=zones)).status == 400


def test_total_observation_and_zone_bounds():
    zones = [{"zone_id": uid(1000 + n), "observations": observations(64, start=63)} for n in range(32)]
    assert post("/crowd", crowd_request(zones=zones), make_app(max_body_bytes=1024 * 1024)).status == 400   # 2048 > 2000
    many = [{"zone_id": uid(2000 + n), "observations": []} for n in range(101)]
    assert post("/crowd", crowd_request(zones=many)).status == 400
    assert post("/crowd", crowd_request(zones=many[:100])).status == 200


# ---------------------------------------------------------------- footprint

def test_advanced_operations_load_no_inference_library_and_only_on_use():
    code = (
        "import json, sys\n"
        "from tests.contract_harness import BEARER, call, make_app\n"
        "from tests.advanced_data import crowd_request, simulate_request, summary_request\n"
        "app = make_app()\n"
        "startup = sorted(m for m in sys.modules if m.startswith('sentra_ai.crowd') or m == 'sentra_ai.simulation')\n"
        "statuses = [call(app, 'POST', p, body=b()).status for p, b in (('/summary', summary_request),"
        " ('/simulate', simulate_request), ('/crowd', crowd_request))]\n"
        "banned = ['sklearn', 'numpy', 'scipy', 'joblib', 'torch', 'transformers', 'onnxruntime', 'cv2', 'ollama']\n"
        "print(json.dumps([startup, statuses, [m for m in banned if m in sys.modules]]))\n"
    )
    done = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, check=True, timeout=60)
    startup, statuses, loaded = json.loads(done.stdout.strip().splitlines()[-1])
    assert startup == [] and statuses == [200, 200, 200] and loaded == []
