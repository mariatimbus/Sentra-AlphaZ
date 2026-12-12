"""The AI OpenAPI file against the running application, with negative controls.

Contract cases A-01 to A-06, A-10, A-14 and A-22 to A-25 of docs/contracts/ai-contract-acceptance.md.
"""
import json

import pytest

from tests.conftest import load_shared
from tests.contract_harness import (
    BEARER, CASES, JSON_TYPE, SECRET_MARKER, actual_results, analyze_request, broken_references,
    call, conformance_problems, coverage_problems, documented_statuses, example_problems,
    limit_problems, load_spec, make_app, mutated, operations, response_problems, served_operations,
    structural_problems,
)

SPEC = load_spec()


# ------------------------------------------------------------------ A-01 .. A-06
def test_specification_is_structurally_valid(record_property):
    validator, problems = structural_problems(SPEC)
    record_property("structural_validator", validator)
    assert problems == [], f"{validator}: {problems}"


def test_every_local_reference_resolves():
    assert broken_references(SPEC) == []


def test_embedded_examples_validate_against_their_schemas():
    assert example_problems(SPEC) == []


def test_served_routes_equal_documented_operations():
    assert served_operations() == operations(SPEC)
    assert operations(SPEC) == {("/health", "GET"), ("/analyze", "POST"), ("/dispatch", "POST"),
                                ("/summary", "POST"), ("/simulate", "POST"), ("/crowd", "POST")}


def test_documented_operation_identifiers_and_components_are_preserved():
    ids = {(path, method.upper()): op["operationId"] for path, item in SPEC["paths"].items()
           for method, op in item.items() if method in ("get", "post")}
    assert ids[("/analyze", "POST")] == "analyzeMessage"
    assert ids[("/dispatch", "POST")] == "suggestDispatch"
    assert ids[("/summary", "POST")] == "summarizeSituation"
    assert ids[("/simulate", "POST")] == "simulateScenario"
    assert ids[("/crowd", "POST")] == "assessCrowd"
    assert len(set(ids.values())) == len(ids)
    assert {"AnalyzeRequest", "DispatchRequest", "Dispatch", "ai-analysis", "Error", "Health"} <= set(
        SPEC["components"]["schemas"])


def test_server_is_the_loopback_boundary():
    assert [server["url"] for server in SPEC["servers"]] == ["http://127.0.0.1:8010"]
    assert "localhost:8000" not in json.dumps(SPEC)


NORMALISED_KEYS = {"$schema", "$id", "title", "description", "examples", "$defs"}


def _normal(node):
    if isinstance(node, dict):
        return {key: _normal(value) for key, value in node.items() if key not in NORMALISED_KEYS}
    if isinstance(node, list):
        return [_normal(value) for value in node]
    return node


def _local_refs(node):
    if isinstance(node, dict):
        return {key: (value.replace(".schema.json", "") if key == "$ref" and isinstance(value, str)
                      else _local_refs(value)) for key, value in node.items()}
    if isinstance(node, list):
        return [_local_refs(value) for value in node]
    return node


@pytest.mark.parametrize("name", ["location", "staff", "incident", "message", "ai-analysis", "crowd"])
def test_component_schemas_equal_the_shared_json_schemas(name):
    shared = load_shared(f"contracts/{name}.schema.json")

    def canonical(node):
        node = _local_refs(_normal(node))
        return json.dumps(node, sort_keys=True).replace('"#/components/schemas/', '"')

    assert canonical(SPEC["components"]["schemas"][name]) == canonical(shared)


def test_no_conflict_status_is_documented_or_produced():
    assert not [item for item in documented_statuses(SPEC) if item[2] == 409]
    assert all(result.status != 409 for result in actual_results().values())


# ------------------------------------------------------------ status conformance
def test_every_documented_status_is_exercised_and_every_exercised_status_documented():
    assert coverage_problems(SPEC) == []


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_actual_response_matches_the_specification(case):
    result = actual_results()[case.id]
    assert result.status == case.status
    if case.code:
        assert result.json()["code"] == case.code
        assert set(result.json()) == {"code", "message"}
    assert response_problems(SPEC, case, result) == []


def test_the_whole_conformance_run_is_clean():
    assert conformance_problems(SPEC) == []


def test_authentication_challenge_header_is_documented_and_present():
    result = actual_results()["analyze no token"]
    assert result.headers["www-authenticate"] == "Bearer"
    declared = SPEC["components"]["responses"]["Unauthorized"]["headers"]
    assert "WWW-Authenticate" in declared


def test_no_error_body_echoes_submitted_values():
    app = make_app()
    for body in (analyze_request(id=SECRET_MARKER), analyze_request(priority=SECRET_MARKER),
                 {**analyze_request(), SECRET_MARKER: 1}, analyze_request(body=[SECRET_MARKER]),
                 analyze_request(event_id=SECRET_MARKER)):
        result = call(app, "POST", "/analyze", body=body)
        assert result.status == 400 and SECRET_MARKER.encode() not in result.body
    malformed = call(app, "POST", "/analyze", headers={**BEARER, **JSON_TYPE},
                     raw=f'{{"message": "{SECRET_MARKER}"'.encode())
    assert malformed.status == 400 and SECRET_MARKER.encode() not in malformed.body


def test_documentation_routes_are_not_served():
    app = make_app()
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert call(app, "GET", path, headers={}).status == 401
        assert call(app, "GET", path).status == 404


def test_declared_limits_equal_the_implementation():
    assert limit_problems(SPEC) == []


# ------------------------------------------------------------- negative controls
def _drop(*keys):
    def change(spec):
        node = spec
        for key in keys[:-1]:
            node = node[key]
        del node[keys[-1]]

    return change


CONTROLS = {
    "undocumented 408": _drop("paths", "/analyze", "post", "responses", "408"),
    "undocumented 503 on dispatch": _drop("paths", "/dispatch", "post", "responses", "503"),
    "removed challenge header": _drop("components", "responses", "Unauthorized", "headers"),
    "wrong challenge header value": lambda spec: spec["components"]["responses"]["Unauthorized"][
        "headers"]["WWW-Authenticate"]["schema"].update(const="Basic"),
    "error code enumeration excludes real code": lambda spec: spec["components"]["schemas"]["Error"][
        "properties"]["code"].update(enum=["bad_request"]),
    "error envelope forbids message": lambda spec: spec["components"]["schemas"]["Error"].update(
        required=["code"], properties={"code": {"type": "string"}}),
    "wrong success schema": lambda spec: spec["paths"]["/analyze"]["post"]["responses"]["200"][
        "content"]["application/json"]["schema"].update({"$ref": "#/components/schemas/Dispatch"}),
    "success schema loses required property": lambda spec: spec["components"]["schemas"][
        "ai-analysis"]["required"].append("not_a_real_field"),
    "non-json content type": lambda spec: spec["components"]["responses"]["ServiceBusy"].update(
        content={"text/plain": {"schema": {"type": "string"}}}),
    "health removed": _drop("paths", "/health"),
    "extra undocumented operation": lambda spec: spec["paths"].update(
        {"/models": {"post": {"operationId": "x", "responses": {"200": {"description": "x"}}}}}),
    "documented 409": lambda spec: spec["paths"]["/dispatch"]["post"]["responses"].update(
        {"409": {"description": "conflict"}}),
    "broken reference": lambda spec: spec["paths"]["/dispatch"]["post"]["requestBody"][
        "content"]["application/json"]["schema"].update({"$ref": "#/components/schemas/Missing"}),
    "invalid example": lambda spec: spec["components"]["responses"]["ServiceBusy"]["content"][
        "application/json"]["examples"]["example"].update(value={"code": "service_busy"}),
    "wrong default limit": lambda spec: spec["x-sentra-deployment-limits"]["max_responders"].update(default=64),
    "wrong environment variable": lambda spec: spec["x-sentra-deployment-limits"]["max_in_flight"].update(
        env="SENTRA_AI_MAX_INFLIGHT"),
    "wrong documented range": lambda spec: spec["x-sentra-deployment-limits"]["body_timeout_seconds"].update(
        maximum=60),
    "limit undocumented": _drop("x-sentra-deployment-limits", "max_body_bytes"),
    "wrong server": lambda spec: spec.update(servers=[{"url": "http://localhost:8000"}]),
}


def run_all_checks(spec):
    problems = []
    problems += conformance_problems(spec)
    problems += coverage_problems(spec)
    problems += broken_references(spec)
    problems += example_problems(spec)
    problems += limit_problems(spec)
    if operations(spec) != served_operations():
        problems.append("operations differ from served routes")
    if [server["url"] for server in spec.get("servers", [])] != ["http://127.0.0.1:8010"]:
        problems.append("server is not the loopback boundary")
    if any(status == 409 for _, _, status in documented_statuses(spec)):
        problems.append("409 documented")
    return problems


def test_unmodified_specification_passes_every_check():
    assert run_all_checks(SPEC) == []


@pytest.mark.parametrize("name", sorted(CONTROLS))
def test_deliberate_contract_defect_is_detected(name):
    broken = mutated(SPEC, CONTROLS[name])
    try:
        problems = run_all_checks(broken)
    except Exception:  # noqa: BLE001 - a defect so destructive that the checks cannot read the file is detected too
        problems = ["unreadable"]
    assert problems, f"the defect {name!r} went undetected"
