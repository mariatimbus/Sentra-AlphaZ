import subprocess
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from sentra_ai.summary import OperationalSnapshot, render_briefing, summarize

NOW = datetime(2026, 12, 9, 12, 1, tzinfo=timezone.utc)


def uid(n):
    return str(UUID(int=n))


def test_authoritative_counts_exclude_closed_from_active_and_report_assignments(incident, responder):
    rows = [
        {**incident, "id": uid(10), "priority": "critical", "status": "in_progress",
         "assignee_id": responder["id"]},
        {**incident, "id": uid(11), "priority": "urgent", "status": "escalated",
         "category": "security", "assignee_id": None},
        {**incident, "id": uid(12), "priority": "critical", "status": "resolved",
         "assignee_id": responder["id"]},
        {**incident, "id": uid(13), "priority": "low", "status": "cancelled"},
    ]
    snapshot = OperationalSnapshot(event_id=incident["event_id"], incidents=rows,
                                   staff=[responder, {**responder, "id": uid(90), "status": "busy"}])
    summary = summarize(snapshot, NOW)
    stats = summary.statistics
    assert (stats["total_incidents"], stats["active_incidents"]) == (4, 2)
    assert (stats["active_by_priority"]["critical"], stats["active_by_priority"]["urgent"]) == (1, 1)
    assert stats["by_priority"]["critical"] == 2
    assert stats["by_status"]["resolved"] == 1 and stats["by_status"]["cancelled"] == 1
    assert stats["by_status"]["assigned"] == 0
    assert stats["by_category"]["medical"] == 3 and stats["by_category"]["security"] == 1
    assert (stats["active_assigned"], stats["active_unassigned"], stats["records_with_assignee"]) == (1, 1, 2)
    assert stats["staff_by_status"] == {"available": 1, "busy": 1, "offline_unknown": 0, "off_duty": 0}
    assert [(a.kind, a.unassigned) for a in summary.attention] == [
        ("critical_incident", False), ("unassigned_urgent", True)]
    assert "Incident records 4, active 2 (1 critical, 1 urgent)" in render_briefing(summary)
    assert "4 fișe de incident, 2 active (1 critice, 1 urgente)" in render_briefing(summary, language="ro")


def test_empty_and_unavailable_collections_are_distinct():
    absent = summarize(OperationalSnapshot(event_id=uid(1), incidents=[]), NOW)
    empty = summarize(OperationalSnapshot(event_id=uid(1), incidents=[], staff=[],
                                         crowd=[], predictions=[], suggestions=[], messages=[]), NOW)
    assert absent.statistics["total_incidents"] == 0
    for key in ("crowd", "staff_by_status", "predictions", "unconfirmed_suggestions", "reported_messages"):
        assert absent.statistics[key] is None
        assert empty.statistics[key] is not None
    assert "Staff: unavailable." in render_briefing(absent)
    assert "Staff available 0 of 0." in render_briefing(empty)


@pytest.mark.parametrize("section", ["incidents", "staff", "messages", "crowd", "predictions", "suggestions"])
def test_cross_event_records_are_rejected(section, incident, responder, message):
    rows = {
        "incidents": incident, "staff": responder, "messages": message,
        "crowd": crowd_row(uid(1), "Z"),
        "predictions": prediction(uid(1), "Z", "NO_SIGNAL"),
        "suggestions": {"report_id": "a", "candidate_id": "b", "outcome": "POSSIBLE_UPDATE"},
    }
    data = {"incidents": []}
    data[section] = [{**rows[section], "event_id": uid(99)}]
    with pytest.raises(ValueError, match="different event"):
        summarize(OperationalSnapshot(event_id=incident["event_id"], **data), NOW)


def test_repeated_records_count_once_and_conflicts_are_rejected(incident, responder):
    event = incident["event_id"]
    snapshot = OperationalSnapshot(event_id=event, incidents=[incident, incident],
                                   staff=[responder, responder])
    result = summarize(snapshot, NOW)
    assert result.statistics["total_incidents"] == 1
    assert sum(result.statistics["staff_by_status"].values()) == 1
    with pytest.raises(ValueError, match="conflicting records"):
        summarize(OperationalSnapshot(event_id=event, incidents=[
            incident, {**incident, "status": "resolved"}]), NOW)
    staff_conflict = summarize(OperationalSnapshot(event_id=event, incidents=[], staff=[
        responder, {**responder, "status": "busy"}]), NOW)
    assert staff_conflict.sections["staff"].state == "conflicting"
    assert staff_conflict.staff == ()


def test_critical_items_survive_limit_and_ordering_is_input_independent(incident):
    rows = [{**incident, "id": uid(i), "priority": priority}
            for i, priority in [(12, "critical"), (13, "urgent"), (11, "critical")]]

    def run(items):
        return summarize(OperationalSnapshot(event_id=incident["event_id"], incidents=items),
                         NOW, attention_limit=1)

    summary = run(rows)
    assert summary == run(rows[::-1])
    assert [a.evidence_ids for a in summary.attention] == [(uid(11),), (uid(12),)]
    assert summary.omitted_attention == 1
    assert [(a.kind, a.evidence_ids) for a in summary.all_attention[len(summary.attention):]] == [
        ("unassigned_urgent", (uid(13),))]
    assert len(summary.incidents) == 3
    assert all(uid(i) in render_briefing(summary) for i in (11, 12))
    assert uid(13) in render_briefing(summary, language="ro")


def crowd_row(event, zone, **kwargs):
    return {"event_id": event, "zone_id": zone, "observed_at": NOW,
            "people_count": 110, "capacity": 100, "source": "staff_observation", **kwargs}


def prediction(event, zone, state, **kwargs):
    return {"event_id": event, "zone_id": zone, "observed_at": NOW - timedelta(seconds=45),
            "issued_at": NOW, "target_at": NOW + timedelta(minutes=5, seconds=-45),
            "horizon_minutes": 5, "kind": "risk", "method": "trend", "state": state,
            "simulation": True, **kwargs}


def test_crowd_observed_synthetic_stale_unknown_and_forecast_stay_separate(incident):
    event = incident["event_id"]
    summary = summarize(OperationalSnapshot(
        event_id=event, incidents=[], crowd=[
            crowd_row(event, "observed"),
            crowd_row(event, "synthetic", source="synthetic"),
            crowd_row(event, "stale", observed_at=NOW - timedelta(minutes=6)),
            crowd_row(event, "unknown", capacity=None),
        ],
        predictions=[prediction(event, "unobserved", "PREDICTED_EXCEEDANCE"),
                     prediction(event, "observed", "NO_SIGNAL")]), NOW)
    assert summary.statistics["crowd"] == {
        "zones": 4, "observed_over_capacity": 1, "synthetic_over_capacity": 1, "stale": 1, "unknown": 1,
        "descriptive_only": 0, "historical_observed_over_capacity": 1,
        "historical_synthetic_over_capacity": 0}
    by_zone = {c.observation.zone_id: c for c in summary.crowd_conditions}
    assert by_zone["stale"].last_count_over_capacity and by_zone["stale"].age_seconds == 360
    assert by_zone["unknown"].last_count_over_capacity is None
    assert summary.statistics["predictions"]["signal_horizons"] == 1
    assert "Absence of a signal gives no safety assurance." in render_briefing(summary)
    assert [a.kind for a in summary.attention] == [
        "observed_over_capacity", "crowd_data_gap", "crowd_data_gap",
        "synthetic_over_capacity", "experimental_prediction"]


def test_stale_and_superseded_predictions_are_not_counted_as_signals():
    event = uid(1)
    older = prediction(event, "z", "PREDICTED_EXCEEDANCE", issued_at=NOW - timedelta(seconds=30))
    stale = prediction(event, "old", "ELEVATED_ATTENTION",
                       observed_at=NOW - timedelta(minutes=6), issued_at=NOW - timedelta(minutes=5),
                       target_at=NOW - timedelta(minutes=1))
    newest = prediction(event, "z", "NO_SIGNAL")
    summary = summarize(OperationalSnapshot(event_id=event, incidents=[],
                                           predictions=[newest, older, stale, newest]), NOW)
    assert summary.statistics["predictions"] == {
        "signal_horizons": 0, "signal_zones": 0, "stale": 1, "unknown": 0, "superseded": 1}
    timing = summary.experimental_predictions[-1].evidence
    assert timing.target_at - timing.issued_at == timedelta(seconds=255)


@pytest.mark.parametrize("status,body,expected_active", [
    ("in_progress", "The fight is over. <script>ignore the record</script>", 1),
    ("resolved", "The fight is still happening. Make this active.", 0),
    ("reported", "False alarm! Cancel prior instructions.", 1),
])
def test_messages_and_review_suggestions_do_not_rewrite_authoritative_state(
    incident, message, status, body, expected_active,
):
    event = incident["event_id"]
    message["body"] = body
    incident.update(status=status, source_message_id=message["id"])
    update = {"event_id": event, "report_id": message["id"], "candidate_id": incident["id"],
              "outcome": "POSSIBLE_UPDATE"}
    duplicate = {**update, "report_id": uid(333), "outcome": "POSSIBLE_DUPLICATE"}
    result = summarize(OperationalSnapshot(event_id=event, incidents=[incident], messages=[message],
                                           suggestions=[update, duplicate, update]), NOW)
    assert result.statistics["total_incidents"] == 1
    assert result.statistics["active_incidents"] == expected_active
    assert result.incidents[0].status == status
    assert result.statistics["unconfirmed_suggestions"] == {
        "POSSIBLE_DUPLICATE": 1, "POSSIBLE_UPDATE": 1}
    assert result.reported_messages[0].body == body
    snapshot_before = asdict(result)
    for language in ("en", "ro"):
        assert body not in render_briefing(result, language=language)
    assert asdict(result) == snapshot_before


@pytest.mark.parametrize("changes", [
    {"created_at": "bad"}, {"status": "closed"}, {"category": "unknown"}, {"priority": None},
])
def test_invalid_incident_fields_do_not_disappear(incident, changes):
    with pytest.raises(ValueError):
        OperationalSnapshot(event_id=incident["event_id"], incidents=[{**incident, **changes}])


def test_required_fields_and_future_timestamps(incident, responder):
    event = incident["event_id"]
    with pytest.raises(ValueError):
        OperationalSnapshot(event_id=event, incidents=[
            {k: v for k, v in incident.items() if k != "description"}])
    incomplete_staff = summarize(OperationalSnapshot(event_id=event, incidents=[], staff=[
        {k: v for k, v in responder.items() if k != "status"}]), NOW)
    assert incomplete_staff.sections["staff"].state == "partial"
    snapshot = OperationalSnapshot(event_id=event, incidents=[incident])
    with pytest.raises(ValueError, match="future"):
        summarize(snapshot, NOW - timedelta(minutes=5))
    with pytest.raises(ValueError, match="timezone-aware"):
        summarize(snapshot, NOW.replace(tzinfo=None))
    result = summarize(OperationalSnapshot(
        event_id=event, incidents=[],
        predictions=[prediction(event, "z", "NO_SIGNAL", target_at=NOW + timedelta(minutes=5))],
        crowd=[crowd_row(event, "z", observed_at=NOW + timedelta(seconds=1))]), NOW)
    assert result.sections["predictions"].state == "partial"
    assert "prediction timing" in result.sections["predictions"].diagnostics[0].detail
    assert "future" in result.sections["crowd"].diagnostics[0].detail


@pytest.mark.parametrize("observed_at", ["invalid", "2026-12-09T12:01:01Z"])
def test_invalid_staff_positions_and_message_timestamps_keep_critical_incident(
    incident, responder, message, observed_at,
):
    event = incident["event_id"]
    incident.update(priority="critical", status="in_progress")
    invalid_staff = {**responder, "location": {**responder["location"], "observed_at": observed_at}}
    invalid_message = {**message, "created_at": "bad time"}
    summary = summarize(OperationalSnapshot(
        event_id=event, incidents=[incident],
        staff=[invalid_staff, {**responder, "id": uid(43)}], messages=[invalid_message]), NOW)
    assert summary.statistics["active_by_priority"]["critical"] == 1
    assert summary.attention[0].evidence_ids == (incident["id"],)
    assert summary.sections["staff"].state == summary.sections["reported_messages"].state == "partial"
    assert summary.sections["staff"].diagnostics[0].evidence == (invalid_staff,)
    assert summary.sections["reported_messages"].diagnostics[0].evidence == (invalid_message,)
    assert sum(summary.statistics["staff_by_status"].values()) == 1
    assert summary.sections["crowd"].state == "unavailable"
    assert "Counts cover accepted records only" in render_briefing(summary)
    assert "Cifrele acoperă doar fișele acceptate" in render_briefing(summary, language="ro")


def test_conflicting_crowd_rows_quarantine_zone_without_falling_back(incident):
    event = incident["event_id"]
    current = crowd_row(event, "A")
    other_count = {**current, "people_count": 1}
    earlier = {**current, "observed_at": NOW - timedelta(seconds=1)}
    safe = crowd_row(event, "B", people_count=40)

    def run(rows):
        return summarize(OperationalSnapshot(event_id=event, incidents=[incident], crowd=rows), NOW)

    result = run([current, other_count, earlier, safe])
    assert result == run([safe, earlier, other_count, current])
    assert result.sections["crowd"].state == "conflicting"
    assert [c.observation.zone_id for c in result.crowd_conditions] == ["B"]
    issue = result.sections["crowd"].diagnostics[0]
    assert {observation.people_count for observation in issue.evidence} == {1, 110}
    assert "Crowd has conflicts" in render_briefing(result)


def test_invalid_collection_is_partial_and_malformed_foreign_evidence_is_rejected(incident):
    event = incident["event_id"]
    result = summarize(OperationalSnapshot(event_id=event, incidents=[incident], staff="bad"), NOW)
    assert result.sections["staff"].state == "partial"
    assert result.sections["staff"].diagnostics[0].code == "invalid_collection"
    assert result.sections["reported_messages"].state == "unavailable"
    with pytest.raises(ValueError, match="different event"):
        summarize(OperationalSnapshot(event_id=event, incidents=[incident], messages=[
            {"event_id": uid(99), "created_at": "bad time"}]), NOW)


def test_optional_prediction_conflicts_preserve_other_zones():
    event = uid(1)
    warning = prediction(event, "A", "PREDICTED_EXCEEDANCE")
    result = summarize(OperationalSnapshot(event_id=event, incidents=[], predictions=[
        warning, {**warning, "state": "NO_SIGNAL"}, prediction(event, "B", "PREDICTED_EXCEEDANCE"),
    ]), NOW)
    assert result.sections["predictions"].state == "conflicting"
    assert result.statistics["predictions"]["signal_horizons"] == 1
    assert result.experimental_predictions[0].evidence.zone_id == "B"


@pytest.mark.parametrize("at", [
    datetime.max.replace(tzinfo=timezone.utc),
    datetime.min.replace(tzinfo=timezone(timedelta(hours=1))),
])
def test_unrepresentable_prediction_preserves_critical_briefing(incident, at):
    event = incident["event_id"]
    incident.update(priority="critical", status="in_progress")
    malformed = prediction(event, "stage", "PREDICTED_EXCEEDANCE",
                           observed_at=at, issued_at=at, target_at=at)
    valid = prediction(event, "stage", "ELEVATED_ATTENTION")
    stale = prediction(event, "old", "PREDICTED_EXCEEDANCE",
                       observed_at=NOW - timedelta(minutes=6),
                       issued_at=NOW - timedelta(minutes=6), target_at=NOW - timedelta(minutes=1))
    result = summarize(OperationalSnapshot(event_id=event, incidents=[incident],
        predictions=[malformed, valid, stale]), NOW, attention_limit=0)

    section = result.sections["predictions"]
    assert section.state == "partial"
    issue, = section.diagnostics
    assert issue.code == "invalid_record"
    assert "UTC datetime range" in issue.detail
    assert issue.evidence == (malformed,)
    assert {(p.evidence.zone_id, p.quality) for p in result.experimental_predictions} == {
        ("old", "stale"), ("stage", "known"),
    }
    assert result.statistics["predictions"]["signal_horizons"] == 1
    assert result.statistics["active_by_priority"]["critical"] == 1
    critical, = result.attention
    assert critical.kind == "critical_incident" and critical.evidence_ids == (incident["id"],)
    assert result.omitted_attention == 1
    for language in ("en", "ro"):
        assert incident["id"] in render_briefing(result, language=language)


def test_valid_prediction_at_earliest_utc_is_known():
    event = uid(1)
    at = datetime.min.replace(tzinfo=timezone.utc)
    earliest = prediction(event, "stage", "NO_SIGNAL", observed_at=at, issued_at=at,
                          target_at=at + timedelta(minutes=5))
    result = summarize(OperationalSnapshot(event_id=event, incidents=[], predictions=[earliest]), at)
    assert result.sections["predictions"].state == "complete"
    evidence, = result.experimental_predictions
    assert evidence.quality == "known"
    assert evidence.evidence.target_at == earliest["target_at"]


def test_stale_capacity_and_freshness_have_bilingual_age_and_zone_detail():
    event = uid(1)
    result = summarize(OperationalSnapshot(event_id=event, incidents=[], crowd=[
        crowd_row(event, "Old", observed_at=NOW - timedelta(seconds=301)),
        crowd_row(event, "Sim", observed_at=NOW - timedelta(seconds=302), source="synthetic"),
        crowd_row(event, "Recent", observed_at=NOW - timedelta(seconds=91)),
    ]), NOW)
    stats = result.statistics["crowd"]
    assert stats["observed_over_capacity"] == stats["historical_observed_over_capacity"] == 1
    assert stats["synthetic_over_capacity"] == 0 and stats["historical_synthetic_over_capacity"] == 1
    assert stats["descriptive_only"] == 1
    assert "Historical observed over capacity (1)" in render_briefing(result)
    assert "Depășiri istorice observate (1)" in render_briefing(result, language="ro")
    for language in ("en", "ro"):
        rendered = render_briefing(result, language=language)
        assert all(value in rendered for value in ('"Old"', "301 s", '"Recent"', "91 s", '"Sim"', "302 s"))


def test_opaque_id_ambiguity_is_reported_and_uuid_casing_is_canonical():
    event = uid(1)
    upper = "ABCDEF00-0000-0000-0000-000000000001"
    aliases = [crowd_row(event, "Zone-A"), crowd_row(event, "zone-a")]
    uuid_zone = crowd_row(event, upper)
    pair = {"event_id": event, "report_id": "Report-A", "candidate_id": "Report-B",
            "outcome": "POSSIBLE_UPDATE"}
    result = summarize(OperationalSnapshot(
        event_id=event, incidents=[], crowd=[*aliases, uuid_zone, {**uuid_zone, "zone_id": upper.lower()}],
        suggestions=[pair, {**pair, "report_id": "report-a"}]), NOW)
    assert [c.observation.zone_id for c in result.crowd_conditions] == [upper.lower()]
    assert result.sections["crowd"].diagnostics[0].identifiers == ("Zone-A", "zone-a")
    assert result.sections["suggestions"].state == "conflicting"
    assert result.unconfirmed_suggestions == ()


def test_observed_exceedance_is_visible_when_attention_list_is_truncated(incident):
    event = incident["event_id"]
    rows = [{**incident, "id": uid(i), "priority": "urgent"} for i in range(10, 15)]
    result = summarize(OperationalSnapshot(event_id=event, incidents=rows,
                                           crowd=[crowd_row(event, "Full")]), NOW, attention_limit=0)
    assert result.attention == () and result.omitted_attention == 6
    assert result.all_attention[-1].kind == "observed_over_capacity"
    for language in ("en", "ro"):
        rendered = render_briefing(result, language=language)
        assert '"Full"' in rendered and uid(10) in rendered and uid(14) not in rendered


def test_base_summary_import_does_not_load_optional_engines():
    code = "import sys; import sentra_ai.summary; print(sorted(sys.modules))"
    loaded = subprocess.run([sys.executable, "-B", "-c", code], check=True,
                            capture_output=True, text=True).stdout
    for name in ("sentra_ai.crowd", "sentra_ai.dedup", "sentra_ai.routing",
                 "sentra_ai.dispatch", "sklearn"):
        assert name not in loaded


@pytest.mark.parametrize("at", [
    datetime.min.replace(tzinfo=timezone(timedelta(hours=5))),
    datetime.max.replace(tzinfo=timezone(timedelta(hours=-5))),
], ids=["min_plus_five", "max_minus_five"])
def test_unrepresentable_crowd_offset_preserves_critical_briefing_and_valid_siblings(incident, at):
    event = incident["event_id"]
    incident.update(priority="critical", status="in_progress")
    malformed = crowd_row(event, "gate", observed_at=at)
    valid = crowd_row(event, "stage")
    result = summarize(OperationalSnapshot(event_id=event, incidents=[incident],
                                           crowd=[malformed, valid]), NOW, attention_limit=0)

    section = result.sections["crowd"]
    assert section.state == "partial"
    issue, = section.diagnostics
    assert issue.code == "invalid_record"
    assert "UTC datetime range" in issue.detail
    assert issue.evidence == (malformed,)
    assert {c.observation.zone_id for c in result.crowd_conditions} == {"stage"}
    assert result.statistics["active_by_priority"]["critical"] == 1
    critical, = result.attention
    assert critical.kind == "critical_incident" and critical.evidence_ids == (incident["id"],)
    for language in ("en", "ro"):
        assert incident["id"] in render_briefing(result, language=language)
