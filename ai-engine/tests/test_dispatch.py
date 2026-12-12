import itertools
import uuid
from datetime import datetime

import pytest


def dispatch(client, incident, staff):
    response = client.post("/dispatch", json={"incident": incident, "staff": staff})
    assert response.status_code == 200, response.text
    return response.json()


def codes(reasons):
    return [reason.split(":")[0] for reason in reasons]


@pytest.mark.parametrize("changes,code", [
    ({"status": "busy"}, "NOT_AVAILABLE"),
    ({"status": "off_duty"}, "NOT_AVAILABLE"),
    ({"status": "offline_unknown"}, "NOT_AVAILABLE"),
    ({"roles": ["security_responder"]}, "ROLE_MISSING"),
    ({"roles": []}, "ROLE_MISSING"),
    ({"qualifications": []}, "QUALIFICATION_MISSING"),
    ({"qualifications": ["First_Aid"]}, "QUALIFICATION_MISSING"),
    ({"qualifications": ["advanced_life_support"]}, "QUALIFICATION_MISSING"),
    ({"event_id": "11111111-1111-1111-1111-111111111111"}, "EVENT_MISMATCH"),
])
def test_each_hard_filter(client, incident, responder, changes, code):
    responder.update(changes)
    result = dispatch(client, incident, [responder])
    assert result["candidates"] == []
    assert codes(result["excluded"][0]["reasons"]) == [code]


@pytest.mark.parametrize("category", [
    "security", "fire_safety", "crowd", "infrastructure", "logistics", "other",
])
@pytest.mark.parametrize("priority", ["normal", "critical"])
def test_categories_without_policy_fail_closed(client, incident, responder, category, priority):
    incident.update(category=category, priority=priority)
    responder["roles"] = ["medical_responder", "security_responder", "supervisor"]
    result = dispatch(client, incident, [responder])
    assert result["candidates"] == []
    assert "POLICY_UNDEFINED" in codes(result["excluded"][0]["reasons"])


@pytest.mark.parametrize("status", ["resolved", "cancelled"])
def test_closed_incident_has_no_candidates(client, incident, responder, status):
    incident["status"] = status
    result = dispatch(client, incident, [responder])
    assert result["candidates"] == []
    assert "INCIDENT_CLOSED" in codes(result["excluded"][0]["reasons"])


def test_no_staff(client, incident):
    result = dispatch(client, incident, [])
    assert result["candidates"] == result["excluded"] == []
    assert result["requires_human_review"] is True


def test_order_is_stable_and_declared_unscored(client, incident, responder):
    staff = [
        {**responder, "id": str(uuid.UUID(int=number))} for number in (30, 10, 20)
    ]
    first = dispatch(client, incident, staff)
    assert dispatch(client, incident, staff[::-1]) == first
    assert [c["rank"] for c in first["candidates"]] == [1, 2, 3]
    assert [c["staff_id"] for c in first["candidates"]] == sorted(s["id"] for s in staff)
    for candidate in first["candidates"]:
        assert codes(candidate["reasons"]) == [
            "ELIGIBLE", "UNSCORED_ORDER", "PROVISIONAL_POLICY"
        ]


def test_location_neither_excludes_nor_is_claimed(client, incident, responder):
    responder["location"] = None
    result = dispatch(client, incident, [responder])
    assert len(result["candidates"]) == 1
    assert "incident coordinates missing" in " ".join(result["candidates"][0]["reasons"])


def test_candidates_are_exactly_the_eligible_staff(client, incident, responder):
    statuses = ["available", "busy", "offline_unknown", "off_duty"]
    roles = [[], ["staff"], ["medical_responder"], ["supervisor", "medical_responder"]]
    qualifications = [[], ["driver"], ["first_aid"], ["driver", "first_aid"]]
    events = [incident["event_id"], "11111111-1111-1111-1111-111111111111"]
    staff, eligible = [], set()
    for number, (status, role, qualification, event) in enumerate(
        itertools.product(statuses, roles, qualifications, events), start=1
    ):
        member_id = str(uuid.UUID(int=number))
        staff.append({**responder, "id": member_id, "status": status, "roles": role,
                      "qualifications": qualification, "event_id": event})
        if (status == "available" and "medical_responder" in role
                and "first_aid" in qualification and event == incident["event_id"]):
            eligible.add(member_id)

    result = dispatch(client, incident, staff)
    ranked = {c["staff_id"] for c in result["candidates"]}
    excluded = {e["staff_id"] for e in result["excluded"]}
    assert ranked == eligible
    assert excluded == {s["id"] for s in staff} - eligible
    assert all(e["reasons"] for e in result["excluded"])


def position(longitude, **fields):
    return {
        "zone_id": None,
        "coordinates": {"latitude": 0.0, "longitude": longitude},
        "observed_at": "2026-12-09T12:00:00Z",
        "accuracy_m": 5.0,
        "source": "gps",
        **fields,
    }


def test_distance_ranks_only_eligible_staff_for_critical_incident(client, incident, responder):
    incident.update(location=position(0), priority="critical")
    far = {**responder, "id": str(uuid.UUID(int=1)), "location": position(0.002)}
    near = {**responder, "id": str(uuid.UUID(int=3)), "location": position(0.001)}
    tie = {**near, "id": str(uuid.UUID(int=4))}
    closer_but_unqualified = {
        **responder, "id": str(uuid.UUID(int=2)), "location": position(0), "qualifications": [],
    }
    no_position_and_busy = {
        **responder, "id": str(uuid.UUID(int=5)), "location": None, "status": "busy",
    }
    staff = [far, tie, closer_but_unqualified, near, no_position_and_busy]
    result = dispatch(client, incident, staff)
    assert result == dispatch(client, incident, staff[::-1])
    assert [c["staff_id"] for c in result["candidates"]] == [near["id"], tie["id"], far["id"]]
    assert [c["rank"] for c in result["candidates"]] == [1, 2, 3]
    assert [codes(e["reasons"]) for e in result["excluded"]] == [
        ["QUALIFICATION_MISSING"], ["NOT_AVAILABLE"],
    ]
    reasons = result["candidates"][0]["reasons"]
    assert codes(reasons) == ["ELIGIBLE", "GEOMETRIC_DISTANCE_ORDER", "PROVISIONAL_POLICY"]
    assert "111.2 m" in reasons[1]
    assert "Travel time and workload are unavailable" in reasons[1]
    assert result["requires_human_review"] is True


@pytest.mark.parametrize("unusable,issue", [
    (None, "coordinates missing"),
    (position(0, coordinates=None), "coordinates missing"),
    (position(0, source="unknown"), "source unknown"),
    (position(0, accuracy_m=None), "accuracy missing"),
    (position(0, accuracy_m=100), "accuracy exceeds"),
    (position(0, observed_at="2026-12-09T11:55:29Z"), "stale"),
    (position(0, observed_at="2026-12-09T12:00:31Z"), "in the future"),
])
def test_incomparable_eligible_pool_uses_identifier_order(
    client, incident, responder, unusable, issue,
):
    incident["location"] = position(0)
    first = {**responder, "id": str(uuid.UUID(int=1)), "location": unusable}
    second = {**responder, "id": str(uuid.UUID(int=2)), "location": position(0.001)}
    result = dispatch(client, incident, [second, first])
    assert [c["staff_id"] for c in result["candidates"]] == [first["id"], second["id"]]
    assert result["excluded"] == []
    reasons = [candidate["reasons"][1] for candidate in result["candidates"]]
    assert codes(reasons) == ["UNSCORED_ORDER", "UNSCORED_ORDER"]
    assert issue in reasons[0]
    assert "another eligible staff position" in reasons[1]


def test_stale_incident_position_prevents_distance_ranking(client, incident, responder):
    incident["location"] = position(0, observed_at="2026-12-09T11:45:29Z")
    responder["location"] = position(0.001)
    result = dispatch(client, incident, [responder])
    assert "incident position is stale" in result["candidates"][0]["reasons"][1]


@pytest.mark.parametrize("observed_at,code,detail", [
    ("2026-12-09T12:00:30.200Z", "GEOMETRIC_DISTANCE_ORDER", "111.2 m"),
    ("2026-12-09T12:00:30.701Z", "UNSCORED_ORDER", "in the future"),
    ("2026-12-09T11:55:30.699Z", "UNSCORED_ORDER", "stale"),
])
def test_dispatch_freshness_uses_subsecond_server_time(
    client, incident, responder, monkeypatch, observed_at, code, detail,
):
    now = datetime.fromisoformat("2026-12-09T12:00:30.700Z")
    monkeypatch.setattr(client.app.state, "clock", lambda: now)
    incident["location"] = position(0, observed_at="2026-12-09T12:00:30.200Z")
    responder["location"] = position(0.001, observed_at=observed_at)

    result = dispatch(client, incident, [responder])

    assert result["generated_at"] == "2026-12-09T12:00:30Z"
    reason = result["candidates"][0]["reasons"][1]
    assert reason.startswith(f"{code}:")
    assert detail in reason


@pytest.mark.parametrize("fields", [
    {"location": position(181)},
    {"location": position(0, accuracy_m=-1)},
    {"active_assignments": 0},
    {"refused_incident_ids": []},
])
def test_invalid_or_unsupported_staff_ranking_inputs_are_rejected(
    client, incident, responder, fields,
):
    responder.update(fields)
    response = client.post("/dispatch", json={"incident": incident, "staff": [responder]})
    assert response.status_code == 400
