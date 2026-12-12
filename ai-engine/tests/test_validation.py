"""Inputs that the JSON schemas alone do not cover."""
import json

import pytest


def post_raw(client, path, text, content_type="application/json"):
    return client.post(path, content=text, headers={"Content-Type": content_type})


@pytest.mark.parametrize("text", ["", "{", "[]", "null", '"message"', "[" * 100_000])
def test_malformed_bodies_are_rejected(client, text):
    response = post_raw(client, "/analyze", text)
    assert response.status_code == 400
    assert set(response.json()) == {"code", "message"}


def test_non_json_content_type_is_rejected(client, message):
    text = json.dumps({"message": message})
    assert post_raw(client, "/analyze", text, "text/plain").status_code == 400


@pytest.mark.parametrize("timestamp", [
    "2026-13-40T12:00:00Z", "2026-12-09T25:00:00Z", "2026-12-09T12:00:00",
    "2026-12-09 12:00:00Z", "2026-12-09T12:00:00z", "2026-12-09T12:00:00Z\n",
])
def test_invalid_timestamps_are_rejected(client, message, timestamp):
    message["created_at"] = timestamp
    assert client.post("/analyze", json={"message": message}).status_code == 400


@pytest.mark.parametrize("timestamp", [
    "2026-12-09T12:00:00Z", "2026-12-09T12:00:00.5Z",
    "2026-12-09T12:00:00.1234567Z",  # .NET's default precision
])
def test_utc_precisions_are_accepted(client, message, timestamp):
    message["created_at"] = timestamp
    assert client.post("/analyze", json={"message": message}).status_code == 200


@pytest.mark.parametrize("changes", [
    {"body": "x" * 2001},
    {"channel_id": None, "recipient_id": None},
    {"recipient_id": "00000000-0000-0000-0000-000000000003"},  # channel is set too
    {"id": "{00000000-0000-0000-0000-000000000005}"},
    {"id": "00000000000000000000000000000005"},
])
def test_message_constraints(client, message, changes):
    message.update(changes)
    assert client.post("/analyze", json={"message": message}).status_code == 400


def test_unpaired_surrogate_is_rejected(client, message):
    message["body"] = "ajutor \ud800"
    response = post_raw(client, "/analyze", json.dumps({"message": message}))
    assert response.status_code == 400


@pytest.mark.parametrize("latitude", ["NaN", "Infinity"])
def test_non_finite_numbers_are_rejected(client, incident, responder, latitude):
    incident["location"]["coordinates"] = {"latitude": 1.0, "longitude": 1.0}
    text = json.dumps({"incident": incident, "staff": [responder]})
    text = text.replace('"latitude": 1.0', f'"latitude": {latitude}')
    assert post_raw(client, "/dispatch", text).status_code == 400


def test_duplicate_staff_ids_are_rejected(client, incident, responder):
    request = {"incident": incident, "staff": [responder, responder]}
    assert client.post("/dispatch", json=request).status_code == 400


def test_errors_do_not_repeat_submitted_text(client, message):
    secret = "PRIVATE-MEDICAL-DETAIL"
    message["body"] = secret + "x" * 2000
    message["priority"] = secret
    message[secret] = secret
    response = client.post("/analyze", json={"message": message})
    assert response.status_code == 400
    assert secret not in response.text
