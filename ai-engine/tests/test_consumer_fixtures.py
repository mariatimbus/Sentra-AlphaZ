"""The edge backend's consumer fixtures stay true to the real service.

Fixtures marked real_m3_output are regenerated here from the running application; every real error
response is classified by the reference checker; deliberate corruptions must be caught.
"""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from tests.contract_harness import CASES, actual_results, call, load_spec, make_app

PACKAGE = Path(__file__).resolve().parents[2] / "docs" / "contracts" / "m2-consumer"
if not (PACKAGE / "check_fixtures.py").is_file():
    raise RuntimeError("Required integration fixtures are missing; use the integration publication manifest.")

_spec = importlib.util.spec_from_file_location("m2_consumer_check", PACKAGE / "check_fixtures.py")
checker = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(checker)

VALIDATOR = checker.Validator(load_spec())
CASES_FILE = checker.load_cases()
REQUIRED_KEYS = {"classification", "reason", "use_ai_result", "fallback", "retry", "visible", "source_label"}


def test_fixture_identifiers_are_unique_and_outcomes_complete():
    ids = [case["id"] for case in CASES_FILE]
    assert len(ids) == len(set(ids)) >= 70
    assert all(REQUIRED_KEYS <= set(case["expected"]) for case in CASES_FILE)


def test_reference_checker_agrees_with_every_fixture():
    assert checker.check(CASES_FILE, VALIDATOR) == []


def test_real_service_answers_equal_the_recorded_ones():
    app = make_app()
    real = [case for case in CASES_FILE if case.get("real_m3_output")]
    assert len(real) == 9  # three analyses and six dispatch answers
    for case in real:
        path = "/analyze" if case["operation"] == "analyze" else "/dispatch"
        result = call(app, "POST", path, body=case["m3_request"])
        assert result.status == 200 and result.json() == case["upstream"]["body"], case["id"]


def test_every_required_scenario_family_is_present():
    classes = {case["expected"]["classification"] for case in CASES_FILE}
    assert classes == {"ai_success", "ai_valid_empty", "ai_unavailable", "ai_misconfigured", "ai_invalid_response"}
    statuses = {case["upstream"].get("status") for case in CASES_FILE if case["upstream"]["kind"] == "http"}
    assert {200, 400, 401, 403, 404, 405, 408, 413, 500, 502, 503} <= statuses
    failures = {case["upstream"]["failure"] for case in CASES_FILE if case["upstream"]["kind"] == "network"}
    assert {"client_timeout", "connection_refused", "connection_reset", "late_answer_ignored"} <= failures
    for operation in ("analyze", "dispatch"):
        assert {case["upstream"].get("status") for case in CASES_FILE if case["operation"] == operation} >= {200, 401, 403, 503}
    fallbacks = {case["expected"]["fallback"] for case in CASES_FILE if case["operation"] == "dispatch"}
    assert fallbacks == {"none", "same_policy"}
    assert {case["expected"]["fallback"] for case in CASES_FILE if case["operation"] == "analyze"} == {"none"}


def test_a_valid_empty_answer_never_selects_the_fallback():
    empties = [case for case in CASES_FILE if case["expected"]["classification"] == "ai_valid_empty"]
    assert len(empties) >= 4
    assert all(case["expected"]["fallback"] == "none" and case["expected"]["use_ai_result"] for case in empties)


def test_only_failures_fall_back_and_every_failure_is_visible():
    for case in CASES_FILE:
        expected = case["expected"]
        failing = expected["classification"] in ("ai_unavailable", "ai_misconfigured", "ai_invalid_response")
        assert (expected["visible"] != "none") == failing, case["id"]
        assert (expected["fallback"] == "same_policy") == (failing and case["operation"] == "dispatch"), case["id"]
        assert expected["use_ai_result"] == (not failing), case["id"]


def test_permanent_errors_never_look_like_a_transient_outage():
    permanent = [case for case in CASES_FILE if case["expected"]["classification"] == "ai_misconfigured"]
    assert {case["expected"]["visible"] for case in permanent} == {"misconfigured"}
    assert {case["expected"]["retry"] for case in permanent} == {"none_until_changed"}
    transient = [case for case in CASES_FILE if case["expected"]["classification"] == "ai_unavailable"]
    assert {case["expected"]["visible"] for case in transient} == {"degraded"}


def test_real_error_responses_classify_as_the_fixtures_say():
    expected = {400: "ai_misconfigured", 401: "ai_misconfigured", 403: "ai_misconfigured", 413: "ai_misconfigured",
                408: "ai_unavailable", 500: "ai_unavailable", 503: "ai_unavailable"}
    seen = set()
    for case in CASES:
        result = actual_results()[case.id]
        if result.status == 200 or case.path == "/health":
            continue
        operation = "analyze" if case.path == "/analyze" else "dispatch"
        upstream = {"kind": "http", "status": result.status, "headers": result.headers, "body": result.json()}
        context = {"event_id": "x", "message_id": "x", "incident_id": "x", "submitted_staff_ids": [], "caller_excluded": []}
        outcome = checker.classify(operation, context, upstream, VALIDATOR)
        assert outcome["classification"] == expected[result.status], case.id
        seen.add(result.status)
    assert seen == set(expected)


def test_distance_is_shown_only_when_the_service_computed_one():
    assert checker.display_distance_m({"reasons": ["ELIGIBLE: x", "UNSCORED_ORDER: identifier order because staff position is stale. Distance and workload do not determine rank."]}) is None
    assert checker.display_distance_m({"reasons": ["ELIGIBLE: x", "GEOMETRIC_DISTANCE_ORDER: approximately 136.2 m between usable reported coordinates."]}) == 136.2


# ------------------------------------------------------------- negative controls
def test_corrupted_expectation_is_reported():
    broken = copy.deepcopy(CASES_FILE)
    broken[0]["expected"]["classification"] = "ai_unavailable"
    assert checker.check(broken, VALIDATOR)


@pytest.mark.parametrize("corrupt", [
    lambda body: body.update(requires_human_review=False),
    lambda body: body.update(event_id="00000000-0000-0000-0000-0000000000ff"),
    lambda body: body["candidates"][0].update(rank=7),
    lambda body: body["candidates"][0].update(staff_id="00000000-0000-0000-0000-0000000000fe"),
    lambda body: body.pop("generated_at"),
], ids=["flag", "event", "rank", "roster", "field"])
def test_corrupting_a_valid_answer_flips_it_to_a_contract_failure(corrupt):
    case = copy.deepcopy(next(c for c in CASES_FILE if c["id"] == "D-01"))
    corrupt(case["upstream"]["body"])
    outcome = checker.classify(case["operation"], case["context"], case["upstream"], VALIDATOR)
    assert outcome["classification"] == "ai_invalid_response" and outcome["fallback"] == "same_policy"


# ------------------------------------------------------- same-policy fallback fixtures
POLICY_FILE = PACKAGE / "policy" / "fallback-policy-cases.json"


def test_fallback_policy_fixtures_are_internally_consistent():
    assert checker.check_policy_cases() == []


def test_fallback_policy_fixtures_equal_what_the_service_decides():
    app = make_app()
    cases = json.loads(POLICY_FILE.read_text(encoding="utf-8"))["cases"]
    assert len(cases) == 9
    for case in cases:
        body = call(app, "POST", "/dispatch", body={"incident": case["incident"], "staff": case["roster"]}).json()
        assert sorted(c["staff_id"] for c in body["candidates"]) == case["expected_eligible_ids"], case["id"]
        assert sorted(e["staff_id"] for e in body["excluded"]) == case["expected_excluded_ids"], case["id"]


def test_position_quality_never_removes_anyone_in_the_fallback_fixtures():
    case = next(c for c in json.loads(POLICY_FILE.read_text(encoding="utf-8"))["cases"] if c["id"] == "P-01")
    assert len(case["expected_eligible_ids"]) == len(case["roster"]) == 4 and not case["expected_excluded_ids"]


@pytest.mark.parametrize(
    ("media_type", "classification"),
    [("Application/JSON; charset=utf-8", "ai_success"), ("application/jsonp", "ai_invalid_response")],
)
def test_response_media_type_matches_json_exactly(media_type, classification):
    case = copy.deepcopy(next(c for c in CASES_FILE if c["id"] == "D-01"))
    case["upstream"]["headers"] = {"Content-Type": media_type}
    result = checker.classify(case["operation"], case["context"], case["upstream"], VALIDATOR)
    assert result["classification"] == classification
