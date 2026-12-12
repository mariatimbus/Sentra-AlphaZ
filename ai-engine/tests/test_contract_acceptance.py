"""M3 contract acceptance, cases A-10 to A-49 of docs/contracts/ai-contract-acceptance.md.

Fictional events, staff, incidents and synthetic messages only; no network, no service process.
The tests marked as known limitations describe what rules-0.3 does today so that a change is
reviewed deliberately. They are not guarantees and must not be read as detection promises.
"""
import asyncio
import copy
import logging
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

from sentra_ai.config import DEFAULT_ACTIVATION_PATH, ConfigError, Settings
from tests.contract_harness import (
    BEARER, EVENT, FOREIGN_EVENT, JSON_TYPE, SECRET_MARKER, STAMP, TOKEN, ZONE, HeldAnalysis,
    analyze_request, asgi, call, chunk, dispatch_request, encoded, incident, location, make_app,
    message, occupy_and_probe, padded, staff, uid,
)

ROOT = Path(__file__).resolve().parents[1]
NOT_SAFE = "not evidence that the situation is safe"


def analyze(app, text=None, **changes):
    if text is not None:
        changes["body"] = text
    return call(app, "POST", "/analyze", body=analyze_request(**changes))


def dispatch(app, roster=None, **changes):
    return call(app, "POST", "/dispatch", body=dispatch_request(roster, **changes))


def codes(reasons):
    return [reason.split(":", 1)[0] for reason in reasons]


@pytest.fixture(scope="module")
def app():
    return make_app()


# ===================================================== authentication (A-14, A-22, A-24)
def test_health_is_public_and_identifies_the_rules_engine(app):
    result = call(app, "GET", "/health", headers={})
    assert result.status == 200
    assert result.json() == {"status": "ok", "mode": "rules", "model_version": "rules-0.3"}
    assert call(app, "GET", "/health", headers={"Authorization": "Bearer wrong"}).status == 200


def test_health_accepts_no_other_method_and_needs_no_token_to_say_so(app):
    for headers in ({}, BEARER):
        result = call(app, "POST", "/health", headers=headers)
        assert (result.status, result.json()["code"]) == (405, "method_not_allowed")


@pytest.mark.parametrize("header", [
    {}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {TOKEN}"},
    {"Authorization": "Bearer"}, {"Authorization": TOKEN}, {"Authorization": f"Bearer {TOKEN}x"},
    {"Authorization": f"Bearer {TOKEN} extra"}, {"Authorization": f"Token {TOKEN}"},
], ids=["none", "wrong", "basic", "no-token", "no-scheme", "longer", "extra-word", "other-scheme"])
@pytest.mark.parametrize("path,payload", [("/analyze", analyze_request()), ("/dispatch", dispatch_request())])
def test_missing_or_invalid_bearer_is_401_with_challenge(app, header, path, payload):
    result = call(app, "POST", path, headers=header, body=payload)
    assert result.status == 401
    assert result.json() == {"code": "unauthorized", "message": "A valid bearer token is required."}
    assert result.headers["www-authenticate"] == "Bearer"


def test_scheme_name_is_case_insensitive(app):
    for scheme in ("bearer", "BEARER", "Bearer"):
        result = call(app, "POST", "/analyze", headers={"Authorization": f"{scheme} {TOKEN}"},
                      body=analyze_request())
        assert result.status == 200


@pytest.mark.parametrize("method,path", [("PUT", "/analyze"), ("DELETE", "/dispatch"), ("GET", "/dispatch"),
                                         ("GET", "/nope"), ("OPTIONS", "/analyze"), ("GET", "/docs")])
def test_unknown_routes_and_methods_answer_401_without_token_and_envelope_with_it(app, method, path):
    assert call(app, method, path, headers={}).status == 401
    result = call(app, method, path)
    assert result.status in (404, 405)
    assert result.json()["code"] in ("not_found", "method_not_allowed")
    assert set(result.json()) == {"code", "message"}


def test_authentication_precedes_body_validation_event_check_and_size_limits():
    app = make_app(max_body_bytes=1024)
    cases = [
        dict(raw=b"{", headers={**JSON_TYPE}),
        dict(raw=encoded(analyze_request(event_id=FOREIGN_EVENT)), headers={**JSON_TYPE}),
        dict(raw=padded(analyze_request(), 4000), headers={**JSON_TYPE}),
    ]
    for case in cases:
        result = call(app, "POST", "/analyze", **case)
        assert (result.status, result.json()["code"]) == (401, "unauthorized")


# ============================================================ event allowlist (A-15, A-16, A-48)
@pytest.mark.parametrize("path,builder", [("/analyze", lambda **c: analyze_request(**c)),
                                           ("/dispatch", lambda **c: dispatch_request(**c))])
def test_foreign_event_is_403_with_stable_message(app, path, builder):
    result = call(app, "POST", path, body=builder(event_id=FOREIGN_EVENT))
    assert result.status == 403
    assert result.json() == {"code": "forbidden_event",
                             "message": "This service is not configured for the event."}


def test_allowed_event_is_accepted_in_any_letter_case(app):
    assert analyze(app, event_id=EVENT.upper()).status == 200


def test_unrestricted_deployment_serves_any_event():
    open_app = make_app(event_ids=None)
    assert analyze(open_app, event_id=FOREIGN_EVENT).status == 200


def test_invalid_body_for_a_foreign_event_is_400_not_403(app):
    result = call(app, "POST", "/analyze", body=analyze_request(event_id=FOREIGN_EVENT, priority="nope"))
    assert (result.status, result.json()["code"]) == (400, "invalid_request")


def test_event_check_precedes_the_responder_limit():
    app = make_app(max_responders=2)
    roster = [staff(10 + n) for n in range(3)]
    foreign = call(app, "POST", "/dispatch", body=dispatch_request(roster, event_id=FOREIGN_EVENT))
    assert foreign.json()["code"] == "forbidden_event"
    own = call(app, "POST", "/dispatch", body=dispatch_request(roster))
    assert (own.status, own.json()["code"]) == (413, "too_many_responders")


def test_only_the_incident_event_is_authorized_other_staff_are_excluded(app):
    result = dispatch(app, [staff(10), staff(11, event_id=FOREIGN_EVENT)])
    body = result.json()
    assert result.status == 200
    assert [c["staff_id"] for c in body["candidates"]] == [uid(10)]
    assert [(e["staff_id"], codes(e["reasons"])) for e in body["excluded"]] == [(uid(11), ["EVENT_MISMATCH"])]


# ====================================================== request validation (A-11, A-12, A-13)
def mutate(payload, path, value):
    copy_ = copy.deepcopy(payload)
    node = copy_
    for key in path[:-1]:
        node = node[key]
    if value is DELETE:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return copy_


DELETE = object()
MESSAGE_FIELDS = ["id", "event_id", "sender_id", "channel_id", "recipient_id", "body", "priority",
                  "created_at", "expires_at", "delivery_state"]


@pytest.mark.parametrize("field", MESSAGE_FIELDS)
def test_every_message_field_is_required(app, field):
    result = call(app, "POST", "/analyze", body=mutate(analyze_request(), ("message", field), DELETE))
    assert (result.status, result.json()["code"]) == (400, "invalid_request")


@pytest.mark.parametrize("field,value", [
    ("id", "not-a-uuid"), ("id", 5), ("id", None), ("event_id", "0000"), ("sender_id", ""),
    ("body", ""), ("body", 12), ("body", None), ("body", ["x"]), ("priority", "urgentt"),
    ("priority", None), ("delivery_state", "teleported"), ("created_at", "2026-12-09T12:00:00"),
    ("created_at", "2026-12-09T12:00:00+00:00"), ("created_at", "2026-12-09T12:00:00z"),
    ("created_at", "2026-02-30T12:00:00Z"), ("created_at", "2026-12-09T24:00:00Z"),
    ("created_at", "yesterday"), ("expires_at", 0), ("created_at", None),
])
def test_invalid_message_values_are_rejected(app, field, value):
    result = call(app, "POST", "/analyze", body=mutate(analyze_request(), ("message", field), value))
    assert (result.status, result.json()["code"]) == (400, "invalid_request")


def test_timestamp_fraction_and_uuid_case_are_accepted(app):
    assert analyze(app, created_at="2026-12-09T12:00:00.123Z").status == 200
    assert analyze(app, id=uid(2).upper()).status == 200


def test_body_length_boundary(app):
    assert analyze(app, "a" * 2000).status == 200
    assert analyze(app, "a" * 2001).status == 400


def test_exactly_one_of_channel_and_recipient(app):
    assert analyze(app, channel_id=None, recipient_id=uid(6)).status == 200
    assert analyze(app, channel_id=uid(4), recipient_id=uid(6)).status == 400
    assert analyze(app, channel_id=None, recipient_id=None).status == 400


@pytest.mark.parametrize("raw", [b"", b"{", b"[]", b"null", b'"text"', b'{"message":}'])
def test_unparseable_or_wrong_shaped_bodies_are_400(app, raw):
    result = call(app, "POST", "/analyze", headers={**BEARER, **JSON_TYPE}, raw=raw)
    assert (result.status, result.json()["code"]) == (400, "invalid_request")


@pytest.mark.parametrize("content_type", [None, "text/plain", "application/x-www-form-urlencoded"])
def test_non_json_content_type_is_rejected(app, content_type):
    headers = dict(BEARER)
    if content_type:
        headers["Content-Type"] = content_type
    result = call(app, "POST", "/analyze", headers=headers, raw=encoded(analyze_request()))
    assert (result.status, result.json()["code"]) == (400, "invalid_request")


def test_json_content_type_with_charset_is_accepted(app):
    headers = {**BEARER, "Content-Type": "application/json; charset=utf-8"}
    assert call(app, "POST", "/analyze", headers=headers, raw=encoded(analyze_request())).status == 200


def test_unknown_fields_are_rejected_at_every_level(app):
    assert call(app, "POST", "/analyze", body={**analyze_request(), "extra": 1}).status == 400
    assert analyze(app, extra=1).status == 400
    assert call(app, "POST", "/dispatch", body={**dispatch_request(), "extra": 1}).status == 400
    assert dispatch(app, [staff(extra=1)]).status == 400
    assert dispatch(app, incident_extra=1).status == 400


def test_validation_messages_name_fields_but_never_echo_values(app):
    result = analyze(app, priority=SECRET_MARKER)
    assert "priority" in result.json()["message"]
    assert SECRET_MARKER not in result.json()["message"]
    huge = call(app, "POST", "/analyze", body={"message": {k: SECRET_MARKER for k in MESSAGE_FIELDS}})
    assert huge.json()["message"].count(";") <= 4  # at most five problems are reported


@pytest.mark.parametrize("length", ["abc", "-1", "1.5", " ", "1,2", "+5"])
def test_invalid_content_length_is_400(app, length):
    headers = {**BEARER, **JSON_TYPE, "Content-Length": length}
    result = call(app, "POST", "/analyze", headers=headers, raw=b"{}")
    assert result.status == 400


def test_declared_length_that_differs_from_the_body_is_400():
    async def run():
        body = encoded(analyze_request())
        headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", str(len(body) + 5))]
        return await asgi(make_app(), "POST", "/analyze", headers=headers, chunks=(chunk(body),))

    result = asyncio.run(run())
    assert (result.status, result.json()["code"]) == (400, "invalid_request")


# ---- dispatch request validation
@pytest.mark.parametrize("changes", [
    dict(roles=["wizard"]), dict(roles=None), dict(qualifications=[""]), dict(qualifications=[5]),
    dict(qualifications="first_aid"), dict(status="asleep"), dict(version=0), dict(version=1.5),
    dict(id="x"), dict(display_name=""), dict(event_id="x"),
])
def test_invalid_staff_values_are_rejected(app, changes):
    assert dispatch(app, [staff(**changes)]).status == 400


@pytest.mark.parametrize("changes", [dict(category="weather"), dict(status="paused"), dict(priority="x"),
                                      dict(description=""), dict(version=0)])
def test_invalid_incident_values_are_rejected(app, changes):
    assert dispatch(app, **changes).status == 400


def test_duplicate_staff_identities_are_rejected_in_any_letter_case(app):
    assert dispatch(app, [staff(10), staff(10)]).status == 400
    twin = staff(10, id=uid(10).upper())
    assert dispatch(app, [staff(10), twin]).status == 400


def test_nullable_properties_are_accepted(app):
    assert dispatch(app, [staff(10, location=None)]).status == 200
    assert dispatch(app, [staff(10)], assignee_id=None, source_message_id=None,
                    location=location(None, None, accuracy=None, zone=None)).status == 200
    assert analyze(app, channel_id=None, recipient_id=uid(6)).status == 200


# ==================================================================== limits (A-17..A-20)
def test_body_byte_boundary_declared_and_chunked():
    app = make_app(max_body_bytes=1024)
    headers = {**BEARER, **JSON_TYPE}
    assert call(app, "POST", "/analyze", headers=headers, raw=padded(analyze_request(), 1024)).status == 200
    over = call(app, "POST", "/analyze", headers=headers, raw=padded(analyze_request(), 1025))
    assert (over.status, over.json()["code"]) == (413, "body_too_large")

    async def chunked(size):
        body = padded(analyze_request(), size)
        pieces = (chunk(body[:300], True), chunk(body[300:700], True), chunk(body[700:]))
        return await asgi(app, "POST", "/analyze", headers=[*BEARER.items(), *JSON_TYPE.items()], chunks=pieces)

    assert asyncio.run(chunked(1024)).status == 200
    assert asyncio.run(chunked(1025)).status == 413


def test_oversize_declared_length_is_rejected_without_reading_the_body():
    async def run():
        async def refuse():
            raise AssertionError("the body must not be read")

        headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", "1025")]
        return await asgi(make_app(max_body_bytes=1024), "POST", "/analyze", headers=headers, receive=refuse)

    assert asyncio.run(run()).status == 413


def test_default_body_limit_is_128_kibibytes():
    headers = {**BEARER, **JSON_TYPE}
    app = make_app()
    assert call(app, "POST", "/analyze", headers=headers, raw=padded(analyze_request(), 131072)).status == 200
    assert call(app, "POST", "/analyze", headers=headers, raw=padded(analyze_request(), 131073)).status == 413


def test_responder_boundary_at_the_default_and_a_configured_limit():
    roster = [staff(1000 + n) for n in range(129)]
    default = make_app()
    ok = dispatch(default, roster[:128])
    assert ok.status == 200 and len(ok.json()["candidates"]) == 128  # never truncated
    over = dispatch(default, roster)
    assert (over.status, over.json()["code"]) == (413, "too_many_responders")
    small = make_app(max_responders=3)
    assert dispatch(small, roster[:3]).status == 200
    assert dispatch(small, roster[:4]).status == 413


def test_stalled_body_times_out_then_the_service_recovers():
    async def run():
        app = make_app(body_timeout_s=1, max_in_flight=1)

        async def stalled():
            await asyncio.Event().wait()

        headers = [*BEARER.items(), *JSON_TYPE.items(), ("Content-Length", "50")]
        timed = await asyncio.wait_for(
            asgi(app, "POST", "/analyze", headers=headers, receive=stalled), 6)
        after = await asgi(app, "POST", "/analyze", headers=[*BEARER.items(), *JSON_TYPE.items()],
                           chunks=(chunk(encoded(analyze_request())),))
        return timed, after

    timed, after = asyncio.run(run())
    assert (timed.status, timed.json()["code"]) == (408, "body_timeout")
    assert timed.json()["message"] == "The request body reception deadline expired."
    assert after.status == 200


def test_saturation_rejects_immediately_keeps_health_and_recovers():
    async def run():
        async def probe(app):
            headers = [*BEARER.items(), *JSON_TYPE.items()]
            good = await asgi(app, "POST", "/dispatch", headers=headers, chunks=(chunk(encoded(dispatch_request())),))
            invalid = await asgi(app, "POST", "/analyze", headers=headers, chunks=(chunk(b"{"),))
            anonymous = await asgi(app, "POST", "/analyze", headers=list(JSON_TYPE.items()),
                                   chunks=(chunk(encoded(analyze_request())),))
            health = await asgi(app, "GET", "/health", headers=[])
            return good, invalid, anonymous, health

        (good, invalid, anonymous, health), first = await occupy_and_probe(probe)
        again = await asgi(make_app(max_in_flight=1), "POST", "/analyze",
                           headers=[*BEARER.items(), *JSON_TYPE.items()], chunks=(chunk(encoded(analyze_request())),))
        return good, invalid, anonymous, health, first, again

    good, invalid, anonymous, health, first, again = asyncio.run(run())
    assert (good.status, good.json()["code"]) == (503, "service_busy")
    assert (invalid.status, invalid.json()["code"]) == (503, "service_busy")  # capacity precedes validation
    assert anonymous.status == 401                                             # authentication precedes capacity
    assert health.status == 200
    assert first.status == 200 and again.status == 200


def test_internal_failure_is_500_with_fixed_message_logs_only_the_type_and_recovers(caplog):
    from sentra_ai.api import routes

    saved = routes.analyze_message

    def boom(*args, **kwargs):
        raise RuntimeError(SECRET_MARKER)

    routes.analyze_message = boom
    try:
        app = make_app(max_in_flight=1)
        with caplog.at_level(logging.DEBUG):
            failed = analyze(app)
    finally:
        routes.analyze_message = saved
    assert failed.json() == {"code": "internal_error", "message": "Unexpected error; use the manual workflow."}
    assert SECRET_MARKER not in caplog.text and SECRET_MARKER.encode() not in failed.body
    assert "RuntimeError" in caplog.text
    assert analyze(app).status == 200


# ================================================================== analyze semantics (A-30..A-38)
def test_analysis_identity_and_determinism(app):
    first, second = analyze(app).json(), analyze(app).json()
    assert first == second
    assert first["event_id"] == EVENT and first["source_message_id"] == uid(2)
    assert first["requires_human_review"] is True
    assert first["model_version"] == "rules-0.3"
    assert analyze(app, "A different synthetic report: smoke near the food stand.").json()["id"] != first["id"]


@pytest.mark.parametrize("text", [
    "O persoană a leșinat lângă scena principală", "A person collapsed near the main stage, need a medic",
    "cineva a lesinat langa scena",
])
def test_active_medical_wording_is_an_incident_with_a_category(app, text):
    body = analyze(app, text).json()
    assert body["is_incident"] is True and body["category"] == "medical"
    assert body["recommended_department"] == "medical"
    assert body["priority_suggestion"] in ("urgent", "critical")


@pytest.mark.parametrize("priority", ["critical", "urgent"])
def test_reporter_priority_alone_makes_an_incident_without_inventing_a_category(app, priority):
    body = analyze(app, "Please come to the north gate.", priority=priority).json()
    assert body["is_incident"] is True
    assert body["category"] is None and body["recommended_department"] is None
    assert set(body["missing_fields"]) == {"category", "location"}


@pytest.mark.parametrize("text", ["sos", "SOS persoană rănită la intrarea de nord"])
def test_distress_word_is_an_incident(app, text):
    assert analyze(app, text).json()["is_incident"] is True


@pytest.mark.parametrize("text", [
    "Echipa de curățenie preia zona C la ora 14", "Verificăm stingătoarele la ora 10", "ok",
    "Cine e medicul de serviciu azi?",
])
def test_routine_text_is_not_an_incident_and_never_claims_safety(app, text):
    body = analyze(app, text).json()
    assert body["is_incident"] is False
    assert NOT_SAFE in body["explanation"]
    assert body["missing_fields"] == [] and body["category"] is None


@pytest.mark.parametrize("text", [
    "Alarmă falsă, nu mai e nevoie de medic", "False alarm, no medic needed anymore",
    "Nu este niciun incendiu în zona B", "There is no fire in zone B",
    "Exercițiu: simulăm o persoană leșinată la poarta 2", "This is a drill: simulated fire at gate 2",
    "Mai avem sos de roșii pentru standul 5?",
])
def test_tested_cancellation_negation_drill_and_culinary_phrasings_are_not_incidents(app, text):
    body = analyze(app, text).json()
    assert body["is_incident"] is False
    assert NOT_SAFE in body["explanation"]


@pytest.mark.parametrize("text,is_incident", [
    ("Alarmă falsă la poarta 1, dar acum un copil s-a pierdut", False),        # a real report is suppressed
    ("poate trece cineva pe la cortul 4? nu arata bine un om", False),         # indirect request is missed
    ("dude on the floor not moving by the bar", False),                        # unlisted wording is missed
    ("Persoana leșinată și-a revenit, totul e bine", True),                    # a resolved event is flagged
    ("nu mai e fum la cortul 3", False),                                       # negated hazard word
])
def test_known_limitation_rules_0_3_is_not_a_detector(app, text, is_incident):
    """Characterisation only: the contract promises no detection for wording outside the tested set."""
    assert analyze(app, text).json()["is_incident"] is is_incident


def test_priority_is_never_lowered_and_confidence_is_never_set(app):
    order = ["low", "normal", "urgent", "critical"]
    for priority in order:
        for text in ("Ok", "Echipa preia zona C", "Cineva a leșinat lângă scenă", "Fum la cortul 3, foc!"):
            body = analyze(app, text, priority=priority).json()
            assert body["priority_suggestion"] is not None
            assert order.index(body["priority_suggestion"]) >= order.index(priority)
            assert body["confidence"] is None
            assert body["requires_human_review"] is True


def test_a_failing_classifier_falls_back_to_rules_not_to_an_error():
    class Broken:
        model_version = "fictional-model"

        def predict(self, *args, **kwargs):
            raise RuntimeError("fictional")

        def __getattr__(self, name):
            raise RuntimeError("fictional")

    from sentra_ai.api.app import create_app
    from tests.conftest import NOW

    app = create_app(Settings(token=TOKEN, event_ids=frozenset({EVENT})), clock=lambda: NOW, classifier=Broken())
    result = analyze(app)
    assert result.status == 200 and result.json()["model_version"] in ("rules-0.3", "fictional-model")


def test_rules_only_startup_activates_no_model_and_imports_no_inference_library(tmp_path):
    assert not DEFAULT_ACTIVATION_PATH.exists()
    empty = dict(model_dir=tmp_path / "models", data_dir=tmp_path / "data", activation_path=tmp_path / "a.json")
    for mode in ("rules", "auto"):
        app = make_app(mode=mode, **empty)
        assert call(app, "GET", "/health", headers={}).json()["mode"] == "rules"
    for bad in ("ml", "classifier", ""):
        if bad:
            with pytest.raises(ConfigError):
                Settings(token=TOKEN, mode=bad)
    code = (
        "import sys, json\n"
        "from datetime import datetime, timezone\n"
        "from fastapi.testclient import TestClient\n"
        "from sentra_ai.api.app import create_app\n"
        "from sentra_ai.config import Settings\n"
        "c = TestClient(create_app(Settings(token='t')), raise_server_exceptions=False)\n"
        "c.get('/health')\n"
        "banned = ['sklearn', 'numpy', 'scipy', 'joblib', 'torch', 'transformers', 'onnxruntime', 'cv2', 'ollama']\n"
        "print(json.dumps([m for m in banned if m in sys.modules]))\n"
    )
    out = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-300:]
    assert out.stdout.strip() == "[]"


# ================================================================ dispatch semantics (A-40..A-49)
def test_response_identity_and_human_review_flag(app):
    body = dispatch(app).json()
    assert body["event_id"] == EVENT and body["incident_id"] == uid(5)
    assert body["requires_human_review"] is True
    assert [(c["staff_id"], c["rank"]) for c in body["candidates"]] == [(uid(10), 1)]


@pytest.mark.parametrize("changes,code", [
    (dict(roles=["supervisor"]), "ROLE_MISSING"),
    (dict(roles=["medical_responder"], qualifications=[]), "QUALIFICATION_MISSING"),
    (dict(roles=["staff"], qualifications=["first_aid"]), "ROLE_MISSING"),
    (dict(roles=["security_responder"], qualifications=["first_aid"]), "ROLE_MISSING"),
    (dict(qualifications=["cpr"]), "QUALIFICATION_MISSING"),
    (dict(status="busy"), "NOT_AVAILABLE"), (dict(status="offline_unknown"), "NOT_AVAILABLE"),
    (dict(status="off_duty"), "NOT_AVAILABLE"), (dict(event_id=FOREIGN_EVENT), "EVENT_MISMATCH"),
])
def test_each_hard_filter_excludes_with_its_stable_code(app, changes, code):
    body = dispatch(app, [staff(10, **changes)]).json()
    assert body["candidates"] == []
    assert [e["staff_id"] for e in body["excluded"]] == [uid(10)]
    assert code in codes(body["excluded"][0]["reasons"])  # an exclusion may list several reasons


def test_mandatory_medical_requirements_have_no_override(app):
    """Role and qualification are both required; neither location, rank nor priority can waive them."""
    both = dispatch(app, [staff(10), staff(11, qualifications=[]), staff(12, roles=["staff"])], priority="critical")
    assert [c["staff_id"] for c in both.json()["candidates"]] == [uid(10)]


@pytest.mark.parametrize("status", ["resolved", "cancelled"])
def test_closed_incident_has_no_candidates(app, status):
    body = dispatch(app, [staff(10), staff(11)], status=status).json()
    assert body["candidates"] == []
    assert all(codes(e["reasons"]) == ["INCIDENT_CLOSED"] for e in body["excluded"]) and len(body["excluded"]) == 2  # available staff


@pytest.mark.parametrize("category", ["security", "fire_safety", "crowd", "infrastructure", "logistics", "other"])
def test_unsupported_categories_return_the_valid_empty_advisory(app, category):
    roster = [staff(10), staff(11, roles=["security_responder"], qualifications=[])]
    result = dispatch(app, roster, category=category)
    body = result.json()
    assert result.status == 200
    assert body["candidates"] == []
    assert sorted(e["staff_id"] for e in body["excluded"]) == [uid(10), uid(11)]
    assert all(codes(e["reasons"]) == ["POLICY_UNDEFINED"] for e in body["excluded"])
    assert body["requires_human_review"] is True


def test_empty_roster_is_a_valid_empty_advisory(app):
    result = dispatch(app, [])
    assert result.status == 200
    assert result.json()["candidates"] == [] and result.json()["excluded"] == []


def test_status_age_is_not_judged_by_the_service(app):
    """No status timestamp exists in the contract: freshness of availability belongs to the caller."""
    old = staff(10, version=1, location=location(observed_at="2020-01-01T00:00:00Z"))
    assert [c["staff_id"] for c in dispatch(app, [old]).json()["candidates"]] == [uid(10)]


# ---- location: ordering only (A-45)
def staff_at(n, lat, lon, **loc):
    return staff(n, location=location(lat, lon, **loc))


def ranked(body):
    return [(c["staff_id"], c["rank"], codes(c["reasons"])) for c in body["candidates"]]


def test_usable_positions_order_by_distance_not_by_identifier(app):
    far, near = staff_at(10, 45.010, 25.010), staff_at(11, 45.001, 25.001)
    body = dispatch(app, [far, near]).json()
    assert [(s, r) for s, r, _ in ranked(body)] == [(uid(11), 1), (uid(10), 2)]
    assert all("GEOMETRIC_DISTANCE_ORDER" in c for _, _, c in ranked(body))
    assert re.search(r"approximately \d", body["candidates"][0]["reasons"][1])


@pytest.mark.parametrize("changes", [
    dict(observed_at="2026-12-09T11:00:00Z"),   # stale (older than 300 s)
    dict(observed_at="2026-12-09T13:00:00Z"),   # in the future
    dict(accuracy=None), dict(accuracy=80.0), dict(source="unknown"),
], ids=["stale", "future", "accuracy-missing", "accuracy-poor", "source-unknown"])
def test_unusable_staff_position_changes_ranking_only(app, changes):
    unusable = staff_at(10, 45.001, 25.001, **changes)
    body = dispatch(app, [unusable]).json()
    assert [c["staff_id"] for c in body["candidates"]] == [uid(10)] and body["excluded"] == []
    assert codes(body["candidates"][0]["reasons"])[1] == "UNSCORED_ORDER"
    assert not re.search(r"\d+(\.\d+)? ?(m|km)\b", " ".join(body["candidates"][0]["reasons"]))


def test_missing_position_or_coordinates_changes_ranking_only(app):
    for member in (staff(10, location=None), staff_at(10, None, None)):
        body = dispatch(app, [member]).json()
        assert [c["staff_id"] for c in body["candidates"]] == [uid(10)]
        assert codes(body["candidates"][0]["reasons"])[1] == "UNSCORED_ORDER"


def test_one_unusable_position_makes_the_whole_list_unscored_in_identifier_order(app):
    usable_low, usable_high = staff_at(12, 45.001, 25.001), staff_at(10, 45.020, 25.020)
    unusable = staff(11, location=None)
    body = dispatch(app, [usable_low, usable_high, unusable]).json()
    assert [(s, r) for s, r, _ in ranked(body)] == [(uid(10), 1), (uid(11), 2), (uid(12), 3)]
    assert all(c[1] == "UNSCORED_ORDER" for _, _, c in ranked(body))
    text = " ".join(" ".join(c["reasons"]) for c in body["candidates"])
    assert "GEOMETRIC_DISTANCE_ORDER" not in text


@pytest.mark.parametrize("place", [
    location(None, None), location(observed_at="2026-12-09T11:00:00Z"), location(accuracy=None),
    location(accuracy=80.0), location(source="unknown"), location(observed_at="2026-12-09T13:00:00Z"),
], ids=["no-coordinates", "stale", "accuracy-missing", "accuracy-poor", "source-unknown", "future"])
def test_unusable_incident_position_leaves_everyone_eligible_but_unscored(app, place):
    body = dispatch(app, [staff(10), staff(11)], location=place).json()
    assert [c["staff_id"] for c in body["candidates"]] == [uid(10), uid(11)]
    assert all(c[1] == "UNSCORED_ORDER" for _, _, c in ranked(body))


def test_incident_position_staleness_threshold_is_longer_than_for_staff(app):
    body = dispatch(app, [staff(10)], location=location(observed_at="2026-12-09T11:50:00Z")).json()  # 630 s old
    assert codes(body["candidates"][0]["reasons"])[1] == "GEOMETRIC_DISTANCE_ORDER"


def test_reason_codes_are_drawn_from_the_documented_vocabulary(app):
    allowed_candidates = {"ELIGIBLE", "GEOMETRIC_DISTANCE_ORDER", "UNSCORED_ORDER", "PROVISIONAL_POLICY"}
    allowed_excluded = {"INCIDENT_CLOSED", "EVENT_MISMATCH", "NOT_AVAILABLE", "POLICY_UNDEFINED",
                        "ROLE_MISSING", "QUALIFICATION_MISSING"}
    roster = [staff(10), staff(11, status="busy"), staff(12, roles=["staff"]), staff(13, qualifications=[]),
              staff(14, event_id=FOREIGN_EVENT)]
    body = dispatch(app, roster).json()
    assert {code for c in body["candidates"] for code in codes(c["reasons"])} <= allowed_candidates
    assert {code for e in body["excluded"] for code in codes(e["reasons"])} <= allowed_excluded
    closed = dispatch(app, roster, status="resolved").json()
    assert all("INCIDENT_CLOSED" in codes(e["reasons"]) for e in closed["excluded"]) and len(closed["excluded"]) == 5
    assert {code for e in closed["excluded"] for code in codes(e["reasons"])} <= allowed_excluded


# ---- partition and determinism (A-46)
def test_candidates_and_exclusions_partition_the_submitted_roster_for_random_inputs(app):
    rng = random.Random(20261209)
    categories = ["medical"] * 5 + ["security", "crowd"]
    roles = ["staff", "medical_responder", "security_responder", "supervisor"]
    for _ in range(120):
        roster = []
        for n in range(rng.randint(0, 8)):
            place = rng.choice([None, location(), location(None, None), location(observed_at="2026-12-09T11:00:00Z"),
                                location(45 + rng.random() / 100, 25 + rng.random() / 100, accuracy=rng.choice([5.0, 90.0, None]))])
            roster.append(staff(100 + n, roles=rng.sample(roles, rng.randint(1, 2)),
                                qualifications=rng.choice([[], ["first_aid"], ["first_aid", "cpr"]]),
                                status=rng.choice(["available", "available", "busy", "off_duty"]),
                                event_id=rng.choice([EVENT] * 9 + [FOREIGN_EVENT]), location=place))
        record = incident(category=rng.choice(categories), status=rng.choice(["reported", "assigned", "resolved"]))
        result = call(app, "POST", "/dispatch", body={"incident": record, "staff": roster})
        assert result.status == 200
        body = result.json()
        submitted = sorted(member["id"] for member in roster)
        listed = [c["staff_id"] for c in body["candidates"]] + [e["staff_id"] for e in body["excluded"]]
        assert sorted(listed) == submitted
        assert [c["rank"] for c in body["candidates"]] == list(range(1, len(body["candidates"]) + 1))
        by_id = {member["id"]: member for member in roster}
        for entry in body["candidates"]:
            member = by_id[entry["staff_id"]]
            assert record["category"] == "medical" and record["status"] not in ("resolved", "cancelled")
            assert member["status"] == "available" and member["event_id"] == EVENT
            assert "medical_responder" in member["roles"] and "first_aid" in member["qualifications"]


def test_dispatch_is_deterministic_for_identical_input(app):
    roster = [staff_at(12, 45.003, 25.003), staff_at(10, 45.001, 25.001), staff(11, status="busy")]
    assert dispatch(app, roster).body == dispatch(app, list(roster)).body
    shuffled = [roster[2], roster[0], roster[1]]
    first, second = dispatch(app, roster).json(), dispatch(app, shuffled).json()
    assert [c["staff_id"] for c in first["candidates"]] == [c["staff_id"] for c in second["candidates"]]


# ================================================ M2 pre-filter reconciliation (dispatch alignment)
def test_a_prefiltered_roster_reconciles_without_losing_caller_exclusions(app):
    """M2 owns availability, assignments and declines: it submits only who it considers eligible and
    keeps its own exclusions. The two records together account for every person exactly once."""
    everyone = [staff(10), staff(11), staff(12), staff(13, qualifications=[]), staff(14, event_id=FOREIGN_EVENT)]
    caller_exclusions = {uid(11): "status stale", uid(12): "already assigned elsewhere", uid(14): "other event"}
    submitted = [member for member in everyone if member["id"] not in caller_exclusions]
    body = dispatch(app, submitted).json()
    advisory_excluded = {e["staff_id"]: e["reasons"] for e in body["excluded"]}
    merged = {**{k: [v] for k, v in caller_exclusions.items()}, **advisory_excluded}
    ranked_ids = [c["staff_id"] for c in body["candidates"]]
    assert sorted(ranked_ids + list(merged)) == sorted(member["id"] for member in everyone)
    assert set(ranked_ids).isdisjoint(merged)
    assert ranked_ids == [uid(10)] and codes(merged[uid(13)]) == ["QUALIFICATION_MISSING"]


def test_stale_or_poor_position_never_removes_a_person_the_caller_considers_eligible(app):
    roster = [staff_at(10, 45.0, 25.0, observed_at="2026-12-09T11:00:00Z"), staff(11, location=None),
              staff_at(12, 45.0, 25.0, accuracy=500.0)]
    body = dispatch(app, roster).json()
    assert sorted(c["staff_id"] for c in body["candidates"]) == [uid(10), uid(11), uid(12)] and body["excluded"] == []


def test_current_assignee_and_earlier_declines_are_not_judged_by_the_service(app):
    """Operational eligibility beyond the request schema (active assignments, the current assignee,
    declines) belongs to the caller, which submits a roster that already excludes those people."""
    body = dispatch(app, [staff(10), staff(11)], assignee_id=uid(10), status="assigned").json()
    assert [c["staff_id"] for c in body["candidates"]] == [uid(10), uid(11)]
    assert body["excluded"] == []
