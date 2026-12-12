"""Pilot request protection exercised with fictional records and ASGI messages."""
import asyncio
import json
from threading import Event
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from sentra_ai.api import routes
from sentra_ai.api.app import create_app
from sentra_ai.config import ConfigError, Settings

TOKEN = "fixture-token"
AUTH = [(b"authorization", b"Bearer fixture-token")]
JSON = [(b"content-type", b"application/json")]
STAMP = "2030-01-01T10:00:00Z"


def uid(n):
    return str(UUID(int=n))


def message(event=None):
    return dict(id=uid(2), event_id=event or uid(1), sender_id=uid(3),
                channel_id=uid(4), recipient_id=None, body="Fictional checkpoint report.",
                priority="normal", created_at=STAMP, expires_at=STAMP, delivery_state="queued")


def dispatch_payload(count):
    incident = dict(id=uid(5), event_id=uid(1), category="medical", priority="urgent",
                    description="Fictional medical report", reporter_id=uid(3), assignee_id=None,
                    status="reviewed", source_message_id=None, created_at=STAMP, updated_at=STAMP,
                    location=dict(zone_id=None, coordinates=None, source="unknown",
                                  observed_at=STAMP, accuracy_m=None), version=1)
    staff = [dict(id=uid(10 + n), event_id=uid(1), display_name="Fictional responder",
                  roles=["medical_responder"], qualifications=["first_aid"], status="available",
                  location=None, version=1) for n in reversed(range(count))]
    return {"incident": incident, "staff": staff}


def encoded(payload):
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def padded(size):
    body = encoded({"message": dict(message(), body="Punct de întâlnire")})
    return body + b" " * (size - len(body))


def application(**changes):
    return create_app(Settings(token=TOKEN, **changes))


async def call(app, body=(), *, headers=(), path="/analyze", method="POST",
               receive=None, sent=None):
    scope = dict(type="http", asgi={"version": "3.0"}, http_version="1.1",
                 method=method, scheme="http", path=path, raw_path=path.encode(),
                 root_path="", query_string=b"", headers=list(headers),
                 client=("127.0.0.1", 1), server=("127.0.0.1", 8010))
    incoming = iter(body)
    outgoing = []

    async def read():
        return next(incoming)

    async def send(frame):
        outgoing.append(frame)
        if sent and frame["type"] == "http.response.body" and not frame.get("more_body"):
            sent.set()

    await app(scope, receive or read, send)
    if not outgoing:
        return None, None
    content = b"".join(frame.get("body", b"") for frame in outgoing[1:])
    return outgoing[0]["status"], json.loads(content)


def chunk(content, more=False):
    return {"type": "http.request", "body": content, "more_body": more}


@pytest.mark.parametrize(("size", "status"), [(1023, 200), (1024, 200), (1025, 413)])
def test_declared_body_byte_boundaries(size, status):
    with TestClient(application(max_body_bytes=1024),
                    headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        response = client.post("/analyze", content=padded(size), headers={"Content-Type": "application/json"})
    assert response.status_code == status
    if status == 413:
        assert response.json()["code"] == "body_too_large"


@pytest.mark.parametrize("declared", [[], [(b"content-length", b"9")]])
@pytest.mark.parametrize(("size", "status"), [(1024, 200), (1025, 413)])
def test_actual_size_is_counted_across_chunks(declared, size, status):
    if size == 1024 and declared:
        status = 400
    present, data = asyncio.run(call(application(max_body_bytes=1024),
        (chunk(padded(size)[:700], True), chunk(padded(size)[700:], size > 1024)),
        headers=AUTH + JSON + declared))
    assert present == status
    if status == 413:
        assert data["code"] == "body_too_large"
    if status == 400:
        assert data["code"] == "invalid_request"


@pytest.mark.parametrize(("values", "status", "code"), [
    ([b"1025"], 413, "body_too_large"),
    ([b"9" * 100], 413, "body_too_large"),
    ([b"-1"], 400, "invalid_request"),
    ([b"private-value"], 400, "invalid_request"),
    ([b"3", b"3"], 400, "invalid_request"),
])
def test_invalid_or_excessive_declared_length_does_not_read(values, status, code):
    headers = AUTH + JSON + [(b"content-length", v) for v in values]
    found, result = asyncio.run(call(application(max_body_bytes=1024), headers=headers))
    assert found == status and result["code"] == code
    assert set(result) == {"code", "message"} and "private-value" not in result["message"]


def test_authentication_precedes_length_validation_and_body_reads():
    found, result = asyncio.run(call(application(max_body_bytes=1024),
        headers=JSON + [(b"content-length", b"99999")]))
    assert (found, result["code"]) == (401, "unauthorized")


@pytest.mark.parametrize("count", [0, 2, 3, 4])
def test_dispatch_responder_limit_never_truncates(count):
    settings = Settings(token=TOKEN, max_responders=3)
    with TestClient(create_app(settings), headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        response = client.post("/dispatch", json=dispatch_payload(count))
    if count > 3:
        assert response.status_code == 413 and response.json()["code"] == "too_many_responders"
    else:
        assert response.status_code == 200
        assert [row["staff_id"] for row in response.json()["candidates"]] == [
            uid(10 + n) for n in range(count)]
        assert not response.json()["excluded"]
        assert all(any(reason.startswith("UNSCORED_ORDER") for reason in row["reasons"])
                   for row in response.json()["candidates"])


@pytest.mark.parametrize(("key", "field", "minimum", "maximum"), [
    ("SENTRA_AI_MAX_BODY_BYTES", "max_body_bytes", 1024, 1048576),
    ("SENTRA_AI_MAX_RESPONDERS", "max_responders", 1, 512),
    ("SENTRA_AI_MAX_IN_FLIGHT", "max_in_flight", 1, 16),
    ("SENTRA_AI_BODY_TIMEOUT_S", "body_timeout_s", 1, 30),
])
def test_configuration_bounds(key, field, minimum, maximum):
    for bound in (minimum, maximum):
        assert getattr(Settings.from_env({"SENTRA_AI_TOKEN": TOKEN, key: str(bound)}), field) == bound
    for invalid in ("", "NaN", "inf", "1.5", str(minimum - 1), str(maximum + 1)):
        with pytest.raises(ConfigError, match=key):
            Settings.from_env({"SENTRA_AI_TOKEN": TOKEN, key: invalid})


def pilot_env():
    return {"SENTRA_AI_TOKEN": TOKEN, "SENTRA_AI_PILOT": "1", "SENTRA_AI_HOST": "127.0.0.1",
            "SENTRA_AI_PORT": "8010", "SENTRA_AI_EVENT_IDS": uid(1)}


@pytest.mark.parametrize("key", ["SENTRA_AI_TOKEN", "SENTRA_AI_HOST", "SENTRA_AI_PORT", "SENTRA_AI_EVENT_IDS"])
def test_strict_pilot_fails_when_deployment_setting_is_missing(key):
    env = pilot_env()
    del env[key]
    with pytest.raises(ConfigError):
        Settings.from_env(env)


@pytest.mark.parametrize("override", [
    {"SENTRA_AI_HOST": "0.0.0.0"}, {"SENTRA_AI_PORT": "8011"}, {"SENTRA_AI_MODE": "auto"},
    {"SENTRA_AI_EVENT_IDS": ""}, {"SENTRA_AI_EVENT_IDS": "invalid"}, {"SENTRA_AI_PILOT": "yes"},
    {"SENTRA_AI_TOKEN": "fixture\rsecret"},
])
def test_strict_pilot_fails_for_invalid_configuration(override):
    with pytest.raises(ConfigError):
        Settings.from_env({**pilot_env(), **override})


def test_configured_pilot_keeps_event_isolation_and_rules_mode():
    settings = Settings.from_env(pilot_env())
    with TestClient(create_app(settings), headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        assert client.get("/health").json()["mode"] == "rules"
        assert client.post("/analyze", json={"message": message()}).status_code == 200
        response = client.post("/analyze", json={"message": message(uid(99))})
        assert (response.status_code, response.json()["code"]) == (403, "forbidden_event")


def test_body_reception_deadline_releases_admission():
    async def check():
        app = application(body_timeout_s=1, max_in_flight=1)

        async def receive():
            await asyncio.Event().wait()

        result = await asyncio.wait_for(call(app, headers=AUTH + JSON, receive=receive), timeout=3)
        assert (result[0], result[1]["code"]) == (408, "body_timeout")
        status, _ = await call(app, (chunk(encoded({"message": message()})),), headers=AUTH + JSON)
        assert status == 200

    asyncio.run(check())


@pytest.mark.parametrize("cancel", [True, False])
def test_abandoned_body_releases_admission(cancel):
    async def check():
        app = application(max_in_flight=1)
        entered = asyncio.Event()
        disconnect = asyncio.Event()

        async def receive():
            entered.set()
            await disconnect.wait()
            return {"type": "http.disconnect"}

        caller = asyncio.create_task(call(app, headers=AUTH + JSON, receive=receive))
        await asyncio.wait_for(entered.wait(), 2)
        if cancel:
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
        else:
            disconnect.set()
            assert await asyncio.wait_for(caller, 2) == (None, None)
        status, _ = await call(app, (chunk(encoded({"message": message()})),), headers=AUTH + JSON)
        assert status == 200

    asyncio.run(check())


def test_cancelled_sync_request_keeps_slot_until_worker_finishes(monkeypatch):
    real_analyze = routes.analyze_message
    release = Event()

    async def check():
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        sent = asyncio.Event()

        def held(*args):
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(5)
            return real_analyze(*args)

        monkeypatch.setattr(routes, "analyze_message", held)
        app = application(max_in_flight=1)
        body = (chunk(encoded({"message": message()})),)
        caller = asyncio.create_task(call(app, body, headers=AUTH + JSON, sent=sent))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            assert (await call(app, headers=AUTH + JSON))[0] == 503
            assert (await call(app, method="GET", path="/health"))[0] == 200
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
            busy, detail = await call(app, headers=AUTH + JSON)
            assert (busy, detail["code"]) == (503, "service_busy")
        finally:
            release.set()
        await asyncio.wait_for(sent.wait(), 2)
        await asyncio.sleep(0)  # let the completed-task callback return its slot
        assert (await call(app, body, headers=AUTH + JSON))[0] == 200

    asyncio.run(check())


def test_worker_failure_releases_capacity_and_logs_only_type(monkeypatch, caplog):
    app = application(max_in_flight=1)
    with TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        with monkeypatch.context() as patch:
            def fail(*args):
                raise RuntimeError("PRIVATE-FIXTURE-CONTENT")
            patch.setattr(routes, "analyze_message", fail)
            response = client.post("/analyze", json={"message": message()})
            assert (response.status_code, response.json()["code"]) == (500, "internal_error")
            assert "PRIVATE-FIXTURE-CONTENT" not in response.text + caplog.text
            assert "RuntimeError" in caplog.text
        assert client.post("/analyze", json={"message": message()}).status_code == 200
