import pytest

from sentra_ai.config import ConfigError, Settings
from sentra_ai.dispatch.policy import load_policy
from tests.conftest import TOKEN, make_client


@pytest.mark.parametrize("header", [
    None, "", "Bearer", "Bearer wrong", f"Basic {TOKEN}", TOKEN, f"Bearer {TOKEN}x",
])
@pytest.mark.parametrize("path", ["/analyze", "/dispatch"])
def test_missing_or_wrong_token_is_401(client, path, header):
    del client.headers["Authorization"]
    headers = {} if header is None else {"Authorization": header}
    response = client.post(path, json={}, headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_authentication_precedes_body_parsing(client):
    del client.headers["Authorization"]
    response = client.post(
        "/analyze", content="{broken", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 401


def test_health_needs_no_token(client):
    del client.headers["Authorization"]
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "mode": "rules", "model_version": "rules-0.3"}


def test_event_restriction(message, incident, responder):
    with make_client(event_ids=frozenset({"11111111-1111-1111-1111-111111111111"})) as client:
        analyze = client.post("/analyze", json={"message": message})
        dispatch = client.post("/dispatch", json={"incident": incident, "staff": [responder]})
    assert analyze.status_code == dispatch.status_code == 403
    assert analyze.json()["code"] == "forbidden_event"

    with make_client(event_ids=frozenset({message["event_id"]})) as client:
        assert client.post("/analyze", json={"message": message}).status_code == 200


@pytest.mark.parametrize("method,path,status", [
    ("get", "/nothing", 404), ("get", "/analyze", 405), ("get", "/docs", 404),
])
def test_routing_errors_use_the_error_shape(client, method, path, status):
    response = getattr(client, method)(path)
    assert response.status_code == status
    assert set(response.json()) == {"code", "message"}


def test_internal_failure_is_contained(client, message, monkeypatch):
    def fail(*args):
        raise RuntimeError("PRIVATE-DETAIL")

    monkeypatch.setattr("sentra_ai.api.routes.analyze_message", fail)
    response = client.post("/analyze", json={"message": message})
    assert response.status_code == 500
    assert response.json()["code"] == "internal_error"
    assert "PRIVATE-DETAIL" not in response.text


@pytest.mark.parametrize("env", [
    {},
    {"SENTRA_AI_TOKEN": ""},
    {"SENTRA_AI_TOKEN": " padded "},
    {"SENTRA_AI_TOKEN": "tokén"},
    {"SENTRA_AI_TOKEN": "t", "SENTRA_AI_PORT": "abc"},
    {"SENTRA_AI_TOKEN": "t", "SENTRA_AI_PORT": "70000"},
    {"SENTRA_AI_TOKEN": "t", "SENTRA_AI_EVENT_IDS": "festival"},
    {"SENTRA_AI_TOKEN": "t", "SENTRA_AI_EVENT_IDS": " , "},
])
def test_bad_configuration_stops_startup(env):
    with pytest.raises(ConfigError):
        Settings.from_env(env)


def test_configuration_defaults_to_loopback_and_hides_the_token():
    settings = Settings.from_env({"SENTRA_AI_TOKEN": "very-secret"})
    assert (settings.host, settings.port, settings.event_ids) == ("127.0.0.1", 8010, None)
    assert "very-secret" not in repr(settings)


@pytest.mark.parametrize("categories", [
    '{"medical": {"any_of_roles": [], "all_of_qualifications": ["first_aid"]}}',
    '{"medical": {"any_of_roles": ["medical_responder"], "all_of_qualifications": []}}',
    '{"medcal": {"any_of_roles": ["staff"], "all_of_qualifications": ["x"]}}',
])
def test_permissive_or_misspelled_policy_is_rejected(tmp_path, categories):
    path = tmp_path / "policy.json"
    path.write_text(
        f'{{"status": "provisional", "note": "n", "categories": {categories}, '
        '"departments": {}}',
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_policy(path)
