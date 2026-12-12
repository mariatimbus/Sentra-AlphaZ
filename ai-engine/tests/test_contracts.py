"""Parity with the shared contracts, which are the source of truth."""
import copy

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

from sentra_ai.api.routes import router
from tests.conftest import SHARED, load_shared

SPEC = load_shared("api/ai.openapi.yaml")  # JSON is valid YAML
CONTRACTS = {
    path.name: load_shared(f"contracts/{path.name}")
    for path in (SHARED / "contracts").glob("*.schema.json")
}
REGISTRY = Registry().with_resources(
    (schema["$id"], Resource.from_contents(schema)) for schema in CONTRACTS.values()
)


def component(name: str) -> Draft202012Validator:
    schema = {"$ref": f"#/components/schemas/{name}", "components": SPEC["components"]}
    return Draft202012Validator(schema, format_checker=FormatChecker())


def test_routes_match_shared_openapi():
    served = {(route.path, method) for route in router.routes for method in route.methods}
    shared = {
        (path, method.upper())
        for path, operations in SPEC["paths"].items()
        for method in operations
    }
    # /health is the only addition to the shared contract.
    assert served == shared | {("/health", "GET")}


def test_mock_message_produces_contract_valid_analysis(client, message):
    component("AnalyzeRequest").validate({"message": message})
    response = client.post("/analyze", json={"message": message})

    assert response.status_code == 200
    Draft202012Validator(
        CONTRACTS["ai-analysis.schema.json"], registry=REGISTRY, format_checker=FormatChecker()
    ).validate(response.json())
    component("ai-analysis").validate(response.json())


def test_mock_incident_and_staff_produce_contract_valid_dispatch(client, incident, responder):
    request = {"incident": incident, "staff": [responder]}
    component("DispatchRequest").validate(request)
    response = client.post("/dispatch", json=request)

    assert response.status_code == 200
    body = response.json()
    component("Dispatch").validate(body)
    assert [(c["staff_id"], c["rank"]) for c in body["candidates"]] == [(responder["id"], 1)]
    assert body["excluded"] == []


WRONG_VALUES = [None, 0, 1.5, True, "", "x", [], {}, ["x"], "2026-12-09T12:00:00+00:00"]


def mutations(value):
    """Yield variants of a JSON document with one field removed, replaced or added."""
    if isinstance(value, dict):
        yield {**value, "unexpected": 1}
        for key, child in value.items():
            yield {k: v for k, v in value.items() if k != key}
            for wrong in WRONG_VALUES:
                yield {**value, key: wrong}
            for changed in mutations(child):
                yield {**value, key: changed}
    elif isinstance(value, list):
        for index, child in enumerate(value):
            for changed in mutations(child):
                copied = copy.deepcopy(value)
                copied[index] = changed
                yield copied


def assert_rejections_match(client, path, schema_name, request):
    validator = component(schema_name)
    rejected = 0
    for variant in mutations(request):
        if validator.is_valid(variant):
            continue
        rejected += 1
        response = client.post(path, json=variant)
        assert response.status_code == 400, (variant, response.text)
        component("Error").validate(response.json())
    assert rejected > 50


def test_service_rejects_every_invalid_analyze_variant(client, message):
    assert_rejections_match(client, "/analyze", "AnalyzeRequest", {"message": message})


def test_service_rejects_every_invalid_dispatch_variant(client, incident, responder):
    responder["location"]["coordinates"] = {"latitude": 45.0, "longitude": 25.0}
    assert_rejections_match(
        client, "/dispatch", "DispatchRequest", {"incident": incident, "staff": [responder]}
    )
