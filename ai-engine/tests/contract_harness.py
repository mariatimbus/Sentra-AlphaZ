"""Support for the AI contract acceptance tests.

Compares the real application, driven in process with fictional data, against
shared/api/ai.openapi.yaml: documented operations, status codes, content types,
headers, schemas, examples, references and deployment limits.
"""
import asyncio
import copy
import json
import threading
from functools import lru_cache
from typing import Callable, NamedTuple
from uuid import UUID

from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from sentra_ai import advanced as advanced_module
from sentra_ai import config as config_module
from sentra_ai.api import routes
from sentra_ai.api.app import create_app
from sentra_ai.config import ConfigError, Settings
from tests.advanced_data import crowd_request, simulate_request, summary_request
from tests.conftest import NOW, load_shared

TOKEN = "acceptance-token"
BEARER = {"Authorization": f"Bearer {TOKEN}"}
JSON_TYPE = {"Content-Type": "application/json"}
STAMP = "2026-12-09T12:00:00Z"  # 30 s before the fixed test clock
SECRET_MARKER = "FICTIONAL-SECRET-MARKER-7431"
METHODS = ("get", "post", "put", "patch", "delete")
TRANSPORT_HEADERS = {"content-type", "content-length", "date", "server", "connection"}


def uid(n: int) -> str:
    return str(UUID(int=n))


EVENT = uid(1)
FOREIGN_EVENT = uid(99)
ZONE = uid(20)
SPEC_PATH = "api/ai.openapi.yaml"


class Result(NamedTuple):
    status: int | None
    headers: dict
    body: bytes

    def json(self):
        return json.loads(self.body)


# ---------------------------------------------------------------- fictional data
def location(lat=45.0, lon=25.0, *, observed_at=STAMP, accuracy=10.0, source="gps", zone=ZONE):
    return {"zone_id": zone,
            "coordinates": None if lat is None else {"latitude": lat, "longitude": lon},
            "observed_at": observed_at, "accuracy_m": accuracy, "source": source}


def message(**changes):
    base = dict(id=uid(2), event_id=EVENT, sender_id=uid(3), channel_id=uid(4), recipient_id=None,
                body="Fictional report: a visitor collapsed near the main stage.",
                priority="normal", created_at=STAMP, expires_at="2026-12-09T14:00:00Z",
                delivery_state="queued")
    return {**base, **changes}


def incident(**changes):
    base = dict(id=uid(5), event_id=EVENT, category="medical", priority="urgent",
                description="Fictional medical report", location=location(),
                status="reviewed", reporter_id=uid(3), assignee_id=None, source_message_id=None,
                created_at=STAMP, updated_at=STAMP, version=1)
    return {**base, **changes}


def staff(n=10, **changes):
    base = dict(id=uid(n), event_id=EVENT, display_name=f"Fictional responder {n}",
                roles=["medical_responder"], qualifications=["first_aid"], status="available",
                location=location(45.001, 25.001), version=1)
    return {**base, **changes}


def analyze_request(**changes):
    return {"message": message(**changes)}


def dispatch_request(roster=None, **changes):
    return {"incident": incident(**changes), "staff": [staff()] if roster is None else roster}


# ---------------------------------------------------------------------- drivers
def make_app(**changes):
    changes.setdefault("event_ids", frozenset({EVENT}))
    return create_app(Settings(token=TOKEN, **changes), clock=lambda: NOW)


def call(app, method, path, *, headers=None, body=None, raw=None) -> Result:
    """Plain request through the full middleware stack."""
    client = TestClient(app, raise_server_exceptions=False)
    kwargs = {"headers": headers if headers is not None else BEARER}
    if raw is not None:
        kwargs["content"] = raw
    elif body is not None:
        kwargs["json"] = body
    response = client.request(method, path, **kwargs)
    return Result(response.status_code, {k.lower(): v for k, v in response.headers.items()},
                  response.content)


def encoded(payload) -> bytes:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def padded(payload, size: int) -> bytes:
    body = encoded(payload)
    assert len(body) <= size, "payload larger than the requested size"
    return body + b" " * (size - len(body))


def chunk(content=b"", more=False):
    return {"type": "http.request", "body": content, "more_body": more}


async def asgi(app, method, path, *, headers, chunks=(), receive=None) -> Result:
    """Raw ASGI call: body chunks, absent Content-Length, stalled or abandoned bodies."""
    scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1", method=method,
                 scheme="http", path=path, raw_path=path.encode(), root_path="",
                 query_string=b"", headers=[(k.lower().encode(), v.encode()) for k, v in headers],
                 client=("127.0.0.1", 1), server=("127.0.0.1", 8010))
    incoming = iter(chunks)
    frames = []

    async def read():
        return next(incoming)

    async def send(frame):
        frames.append(frame)

    await app(scope, receive or read, send)
    if not frames:
        return Result(None, {}, b"")
    head = {k.decode().lower(): v.decode() for k, v in frames[0].get("headers", [])}
    return Result(frames[0]["status"], head, b"".join(f.get("body", b"") for f in frames[1:]))


class HeldAnalysis:
    """Occupies concurrency slots by blocking the analysis worker until released."""

    def __init__(self):
        self.release = threading.Event()
        self.entered = threading.Event()

    def __enter__(self):
        self._saved = routes.analyze_message

        def held(*args, **kwargs):
            self.entered.set()
            self.release.wait(15)
            return self._saved(*args, **kwargs)

        routes.analyze_message = held
        return self

    def __exit__(self, *exc):
        self.release.set()
        routes.analyze_message = self._saved


async def occupy_and_probe(probe: Callable, *, settings=None) -> tuple[Result, Result]:
    """Hold the only slot with a valid analysis, run `probe(app)`, release, return both results."""
    app = make_app(max_in_flight=1, **(settings or {}))
    body = encoded(analyze_request())
    headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", str(len(body)))]
    with HeldAnalysis() as held:
        first = asyncio.create_task(asgi(app, "POST", "/analyze", headers=headers,
                                         chunks=(chunk(body),)))
        for _ in range(100):
            if held.entered.is_set():
                break
            await asyncio.sleep(0.05)
        assert held.entered.is_set(), "the first request never reached the analysis worker"
        probed = await probe(app)
        held.release.set()
        return probed, await asyncio.wait_for(first, 10)


# ----------------------------------------------------------- the status-case table
class Case(NamedTuple):
    id: str
    path: str
    method: str
    status: int
    code: str | None      # expected error code, None for success
    run: Callable[[], Result]


def _stalled() -> Result:
    async def run():
        async def receive():
            await asyncio.Event().wait()

        headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", "100")]
        return await asyncio.wait_for(
            asgi(make_app(body_timeout_s=1), "POST", "/analyze", headers=headers, receive=receive), 6)

    return asyncio.run(run())


def _stalled_dispatch() -> Result:
    async def run():
        async def receive():
            await asyncio.Event().wait()

        headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", "100")]
        return await asyncio.wait_for(
            asgi(make_app(body_timeout_s=1), "POST", "/dispatch", headers=headers, receive=receive), 6)

    return asyncio.run(run())


def _busy(path, payload) -> Result:
    async def probe(app):
        headers = [*BEARER.items(), *JSON_TYPE.items()]
        return await asgi(app, "POST", path, headers=headers, chunks=(chunk(encoded(payload)),))

    return asyncio.run(occupy_and_probe(probe))[0]


def _failing(path, name, payload) -> Result:
    saved = getattr(routes, name)

    def boom(*args, **kwargs):
        raise RuntimeError("fictional failure")

    setattr(routes, name, boom)
    try:
        return call(make_app(), "POST", path, body=payload)
    finally:
        setattr(routes, name, saved)


def _roster(count):
    return [staff(1000 + n) for n in range(count)]


CASES = [
    Case("health", "/health", "GET", 200, None, lambda: call(make_app(), "GET", "/health", headers={})),
    Case("analyze ok", "/analyze", "POST", 200, None,
         lambda: call(make_app(), "POST", "/analyze", body=analyze_request())),
    Case("analyze malformed json", "/analyze", "POST", 400, "invalid_request",
         lambda: call(make_app(), "POST", "/analyze", headers={**BEARER, **JSON_TYPE}, raw=b"{")),
    Case("analyze missing field", "/analyze", "POST", 400, "invalid_request",
         lambda: call(make_app(), "POST", "/analyze", body={})),
    Case("analyze no json content type", "/analyze", "POST", 400, "invalid_request",
         lambda: call(make_app(), "POST", "/analyze", headers=BEARER, raw=encoded(analyze_request()))),
    Case("analyze bad content length", "/analyze", "POST", 400, "invalid_request",
         lambda: call(make_app(), "POST", "/analyze",
                      headers={**BEARER, **JSON_TYPE, "Content-Length": "abc"}, raw=b"{}")),
    Case("analyze no token", "/analyze", "POST", 401, "unauthorized",
         lambda: call(make_app(), "POST", "/analyze", headers={}, body=analyze_request())),
    Case("analyze foreign event", "/analyze", "POST", 403, "forbidden_event",
         lambda: call(make_app(), "POST", "/analyze", body=analyze_request(event_id=FOREIGN_EVENT))),
    Case("analyze stalled body", "/analyze", "POST", 408, "body_timeout", _stalled),
    Case("analyze body too large", "/analyze", "POST", 413, "body_too_large",
         lambda: call(make_app(max_body_bytes=1024), "POST", "/analyze",
                      headers={**BEARER, **JSON_TYPE}, raw=padded(analyze_request(), 1025))),
    Case("analyze internal failure", "/analyze", "POST", 500, "internal_error",
         lambda: _failing("/analyze", "analyze_message", analyze_request())),
    Case("analyze busy", "/analyze", "POST", 503, "service_busy",
         lambda: _busy("/analyze", analyze_request())),
    Case("dispatch ok", "/dispatch", "POST", 200, None,
         lambda: call(make_app(), "POST", "/dispatch", body=dispatch_request())),
    Case("dispatch duplicate staff", "/dispatch", "POST", 400, "invalid_request",
         lambda: call(make_app(), "POST", "/dispatch", body=dispatch_request([staff(), staff()]))),
    Case("dispatch no token", "/dispatch", "POST", 401, "unauthorized",
         lambda: call(make_app(), "POST", "/dispatch", headers={}, body=dispatch_request())),
    Case("dispatch foreign event", "/dispatch", "POST", 403, "forbidden_event",
         lambda: call(make_app(), "POST", "/dispatch", body=dispatch_request(event_id=FOREIGN_EVENT))),
    Case("dispatch stalled body", "/dispatch", "POST", 408, "body_timeout", _stalled_dispatch),
    Case("dispatch body too large", "/dispatch", "POST", 413, "body_too_large",
         lambda: call(make_app(max_body_bytes=1024), "POST", "/dispatch",
                      headers={**BEARER, **JSON_TYPE}, raw=padded(dispatch_request([]), 1025))),
    Case("dispatch too many responders", "/dispatch", "POST", 413, "too_many_responders",
         lambda: call(make_app(), "POST", "/dispatch", body=dispatch_request(_roster(129)))),
    Case("dispatch internal failure", "/dispatch", "POST", 500, "internal_error",
         lambda: _failing("/dispatch", "suggest_dispatch", dispatch_request())),
    Case("dispatch busy", "/dispatch", "POST", 503, "service_busy",
         lambda: _busy("/dispatch", dispatch_request())),
]


# The advanced operations (contract 0.3.0): one case per documented status each.
ADVANCED = {"/summary": ("situation_summary", summary_request), "/simulate": ("simulate", simulate_request),
            "/crowd": ("crowd_assessment", crowd_request)}


def _oversized(payload) -> bytes:
    body = encoded(payload)
    return body + b" " * max(0, 1025 - len(body))


def _stalled_at(path) -> Result:
    async def run():
        async def receive():
            await asyncio.Event().wait()

        headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", "100")]
        return await asyncio.wait_for(
            asgi(make_app(body_timeout_s=1), "POST", path, headers=headers, receive=receive), 6)

    return asyncio.run(run())


def _failing_advanced(path, function, payload) -> Result:
    saved = getattr(advanced_module, function)

    def boom(*args, **kwargs):
        raise RuntimeError("fictional failure")

    setattr(advanced_module, function, boom)
    try:
        return call(make_app(), "POST", path, body=payload)
    finally:
        setattr(advanced_module, function, saved)


def _foreign(path):
    body = ADVANCED[path][1](event_id=FOREIGN_EVENT)
    if path == "/summary":
        body.update(incidents=[], staff=None, crowd=None, predictions=None, suggestions=None)
    elif path == "/simulate":
        body.update(zones=[], incidents=[], staff=[])
        body["scenario"]["actions"] = body["scenario"]["actions"][2:]
    return call(make_app(), "POST", path, body=body)


def _advanced_cases(path, function, builder):
    name = path.strip("/")
    return [
        Case(f"{name} ok", path, "POST", 200, None, lambda: call(make_app(), "POST", path, body=builder())),
        Case(f"{name} missing field", path, "POST", 400, "invalid_request",
             lambda: call(make_app(), "POST", path, body={})),
        Case(f"{name} no token", path, "POST", 401, "unauthorized",
             lambda: call(make_app(), "POST", path, headers={}, body=builder())),
        Case(f"{name} foreign event", path, "POST", 403, "forbidden_event", lambda: _foreign(path)),
        Case(f"{name} stalled body", path, "POST", 408, "body_timeout", lambda: _stalled_at(path)),
        Case(f"{name} body too large", path, "POST", 413, "body_too_large",
             lambda: call(make_app(max_body_bytes=1024), "POST", path, headers={**BEARER, **JSON_TYPE},
                          raw=_oversized(builder()))),
        Case(f"{name} internal failure", path, "POST", 500, "internal_error",
             lambda: _failing_advanced(path, function, builder())),
        Case(f"{name} busy", path, "POST", 503, "service_busy", lambda: _busy(path, builder())),
    ]


for _path, (_function, _builder) in ADVANCED.items():
    CASES.extend(_advanced_cases(_path, _function, _builder))


@lru_cache(maxsize=1)
def actual_results() -> dict:
    """Run every case once against the real application."""
    return {case.id: case.run() for case in CASES}


# ------------------------------------------------------------- spec-side checks
def load_spec() -> dict:
    return load_shared(SPEC_PATH)


def operations(spec) -> set:
    return {(path, method.upper()) for path, item in spec["paths"].items()
            for method in item if method in METHODS}


def documented_statuses(spec) -> set:
    return {(path, method.upper(), int(status)) for path, item in spec["paths"].items()
            for method, op in item.items() if method in METHODS for status in op["responses"]}


def served_operations() -> set:
    return {(route.path, method) for route in routes.router.routes for method in route.methods}


def resolve_pointer(spec, ref):
    node = spec
    for part in ref[2:].split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def walk(node, path=""):
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from walk(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk(value, f"{path}/{index}")


def broken_references(spec) -> list:
    broken = []
    for path, node in walk(spec):
        if path.endswith("/$ref"):
            try:
                if not node.startswith("#/"):
                    raise KeyError(node)
                resolve_pointer(spec, node)
            except (KeyError, TypeError, IndexError):
                broken.append((path, node))
    return broken


def _registry(spec):
    return Registry().with_resources(
        [("urn:sentra-spec", Resource.from_contents(spec, default_specification=DRAFT202012))])


def _validator(spec, schema):
    if "$ref" in schema:
        schema = {"$ref": schema["$ref"].replace("#/", "urn:sentra-spec#/")}
    return Draft202012Validator(schema, registry=_registry(spec), format_checker=FormatChecker())


def example_problems(spec) -> list:
    problems = []
    for path, node in walk(spec):
        if isinstance(node, dict) and "schema" in node and ("examples" in node or "example" in node):
            values = [item["value"] for item in node.get("examples", {}).values()]
            values += [node["example"]] if "example" in node else []
            validator = _validator(spec, node["schema"])
            for value in values:
                errors = list(validator.iter_errors(value))
                if errors:
                    problems.append(f"{path}: {errors[0].message[:100]}")
    return problems


def _declared(spec, path, method, status):
    try:
        response = spec["paths"][path][method.lower()]["responses"][str(status)]
    except KeyError:
        return None
    return resolve_pointer(spec, response["$ref"]) if "$ref" in response else response


def response_problems(spec, case: Case, result: Result) -> list:
    """Everything the specification says about this response that the application contradicts."""
    declared = _declared(spec, case.path, case.method, result.status)
    if declared is None:
        return [f"{case.id}: status {result.status} is not documented for {case.method} {case.path}"]
    problems = []
    media = declared.get("content", {}).get("application/json")
    if declared.get("content") and not media:
        problems.append(f"{case.id}: documented content types {list(declared['content'])} exclude JSON")
    if media:
        content_type = result.headers.get("content-type", "")
        if not content_type.startswith("application/json"):
            problems.append(f"{case.id}: content type {content_type!r}")
        try:
            body = result.json()
        except ValueError:
            problems.append(f"{case.id}: body is not JSON")
        else:
            errors = list(_validator(spec, media["schema"]).iter_errors(body))
            if errors:
                problems.append(f"{case.id}: body does not match its schema: {errors[0].message[:100]}")
    elif result.body:
        problems.append(f"{case.id}: undocumented body")
    documented = {name.lower() for name in declared.get("headers", {})}
    for name in sorted(set(result.headers) - documented - TRANSPORT_HEADERS):
        problems.append(f"{case.id}: header {name} is sent but not documented")
    for name, header in declared.get("headers", {}).items():
        value = result.headers.get(name.lower())
        if value is None:
            problems.append(f"{case.id}: documented header {name} missing")
        else:
            schema = header.get("schema", {})
            if "const" in schema and value != schema["const"]:
                problems.append(f"{case.id}: header {name} is {value!r}")
            if "enum" in schema and value not in schema["enum"]:
                problems.append(f"{case.id}: header {name} is {value!r}")
    return problems


def conformance_problems(spec, results=None) -> list:
    results = results or actual_results()
    problems = []
    for case in CASES:
        result = results[case.id]
        if result.status != case.status:
            problems.append(f"{case.id}: expected {case.status}, got {result.status}")
            continue
        problems += response_problems(spec, case, result)
        if case.code is not None and result.json().get("code") != case.code:
            problems.append(f"{case.id}: code {result.json().get('code')!r}")
    return problems


def coverage_problems(spec) -> list:
    """Every documented operation and status must be exercised by a case, and no more."""
    documented = documented_statuses(spec)
    exercised = {(case.path, case.method, case.status) for case in CASES}
    problems = [f"documented but untested: {item}" for item in sorted(documented - exercised)]
    problems += [f"tested but undocumented: {item}" for item in sorted(exercised - documented)]
    return problems


LIMITS = {  # documented key -> (config default, environment variable, Settings field)
    "max_body_bytes": (config_module.DEFAULT_MAX_BODY_BYTES, "SENTRA_AI_MAX_BODY_BYTES"),
    "max_responders": (config_module.DEFAULT_MAX_RESPONDERS, "SENTRA_AI_MAX_RESPONDERS"),
    "max_in_flight": (config_module.DEFAULT_MAX_IN_FLIGHT, "SENTRA_AI_MAX_IN_FLIGHT"),
    "body_timeout_seconds": (config_module.DEFAULT_BODY_TIMEOUT_S, "SENTRA_AI_BODY_TIMEOUT_S"),
}
FIELD = {"max_body_bytes": "max_body_bytes", "max_responders": "max_responders",
         "max_in_flight": "max_in_flight", "body_timeout_seconds": "body_timeout_s"}


def limit_problems(spec) -> list:
    documented = spec.get("x-sentra-deployment-limits", {})
    problems = []
    for key, (default, env) in LIMITS.items():
        entry = documented.get(key)
        if not entry:
            problems.append(f"{key}: not documented")
            continue
        if entry.get("env") != env:
            problems.append(f"{key}: variable {entry.get('env')!r}, implementation uses {env!r}")
        if entry.get("default") != default:
            problems.append(f"{key}: default {entry.get('default')!r}, implementation uses {default!r}")
        field = FIELD[key]
        low, high = entry.get("minimum"), entry.get("maximum")
        for value, accepted in ((low, True), (high, True), (low - 1 if low is not None else None, False),
                                (high + 1 if high is not None else None, False)):
            if value is None:
                problems.append(f"{key}: range is incomplete")
                continue
            try:
                Settings(token=TOKEN, **{field: value})
                outcome = True
            except ConfigError:
                outcome = False
            if outcome != accepted:
                problems.append(f"{key}: documented range disagrees with the implementation at {value}")
    return problems


def structural_problems(spec) -> tuple[str, list]:
    """Prefer the repository CI validator; fall back to FastAPI's OpenAPI models."""
    try:
        from openapi_spec_validator import validate
        name = "openapi-spec-validator"
    except ImportError:
        from fastapi.openapi.models import OpenAPI as validate_model

        def validate(document):
            validate_model.model_validate(document)

        name = "fastapi.openapi.models (fallback; the CI validator is not installed)"
    try:
        validate(spec)
    except Exception as error:  # noqa: BLE001 - report whichever validator error occurs
        return name, [str(error)[:300]]
    return name, []


def mutated(spec, change: Callable[[dict], None]) -> dict:
    copy_ = copy.deepcopy(spec)
    change(copy_)
    return copy_
