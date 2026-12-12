"""Duplicate suggestions: conservative, explainable, offline, never transitive."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from sentra_ai.api.routes import router
from sentra_ai.dedup import text
from sentra_ai.dedup.engine import (
    Policy, Report, assess, report_from_incident, report_from_message,
)
from sentra_ai.schemas import Incident, Message
from tests.conftest import load_shared

START = datetime(2030, 1, 1, 12, tzinfo=timezone.utc)


def report(body, minute=0, name="a", event="e1", **fields):
    return Report(name, event, body, START + timedelta(minutes=minute), **fields)


def one(new, old, **kwargs):
    result = assess(new, [old], **kwargs)
    assert len(result.assessments) == 1, result.excluded
    return result.assessments[0]


def pair(first, second, minutes=2, **fields):
    return one(report(second, minutes, "b", **fields), report(first))


def test_replay_is_distinguished_from_a_separate_report():
    first = report("A leșinat cineva la poarta 2")
    replay = one(first, first)
    assert (replay.outcome, replay.transport_replay) == ("POSSIBLE_DUPLICATE", True)
    separate = one(replace(first, report_id="b"), first)
    assert (separate.outcome, separate.transport_replay) == ("POSSIBLE_DUPLICATE", False)
    conflicting = one(replace(first, text="Foc la poarta 2"), first)
    assert conflicting.outcome == "INSUFFICIENT_EVIDENCE" and conflicting.contradictions


@pytest.mark.parametrize("first,second", [
    ("A leșinat cineva la poarta 2", "Someone fainted at gate 2"),
    ("O fată a leșinat lângă scena mare", "o fata a lesinat langa main stage"),
    ("Bătaie la food court", "avem un fight la food court"),
    ("Iese fum din cortul 4", "Smoke coming out of tent 4"),
])
def test_paraphrases_and_languages(first, second):
    result = pair(first, second)
    assert result.outcome == "POSSIBLE_DUPLICATE", result
    assert result.human_review_required and result.keep_both_visible
    assert "confirm" in result.explanation


@pytest.mark.parametrize("first,second", [
    ("A leșinat cineva la poarta 2", "A leșinat cineva la poarta 3"),
    ("Bătaie în zona A", "Bătaie în zona B"),
    ("Foc la scena mare", "Foc la scena mică"),
    ("A leșinat cineva la food court", "Bătaie la food court"),
])
def test_contradictions_rule_a_match_out(first, second):
    result = pair(first, second)
    assert result.outcome == "NO_MATCH" and result.contradictions


@pytest.mark.parametrize("first,second", [
    ("O fată a leșinat la bar", "Un băiat a leșinat la bar"),
    ("Doi oameni răniți la poarta 2", "Trei oameni răniți la poarta 2"),
    ("A leșinat cineva la bar", "Încă o persoană a leșinat la bar"),
    ("Un copil în tricou roșu plânge la info point", "Un copil în tricou albastru la info point"),
])
def test_distinguishing_details_block_a_suggestion(first, second):
    assert pair(first, second).outcome != "POSSIBLE_DUPLICATE"


@pytest.mark.parametrize("first,second", [
    ("Foc la cortul 3", "Focul de la cortul 3 a fost stins"),
    ("A leșinat cineva la bar", "Cel leșinat de la bar și-a revenit"),
    ("Foc la scena mare", "Nu e foc la scena mare"),
    ("A leșinat cineva la zona A", "A leșinat cineva la zona A, acum nu mai respiră"),
])
def test_changes_of_state_are_not_redundant(first, second):
    result = pair(first, second)
    assert result.outcome in ("POSSIBLE_UPDATE", "INSUFFICIENT_EVIDENCE"), result


def test_absence_of_a_resource_is_not_a_negated_incident():
    assert pair("Power is out at the food court", "No power at the food court").outcome == \
        "POSSIBLE_DUPLICATE"
    restored = pair("No power at the food court", "Power is back at the food court")
    assert restored.outcome != "POSSIBLE_DUPLICATE"


def test_missing_place_never_confirms_identity():
    result = pair("A leșinat cineva", "A leșinat cineva")
    assert result.outcome == "INSUFFICIENT_EVIDENCE"
    assert any("place" in item for item in result.missing)
    resent = one(report("A leșinat cineva", 1, "b", reporter_id="s"),
                 report("A leșinat cineva", reporter_id="s"))
    assert resent.outcome == "POSSIBLE_DUPLICATE"
    cited = pair("A leșinat cineva", "Despre leșin: vin medicii?", references=("a",))
    assert cited.outcome == "POSSIBLE_DUPLICATE"


def test_events_time_windows_and_future_timestamps():
    first = report("Foc la poarta 2")
    other = assess(report("Foc la poarta 2", 1, "b", event="e2"), [first])
    assert other.assessments == () and other.excluded == (("a", "different event"),)
    assert pair("Foc la poarta 2", "Foc la poarta 2", 15).outcome == "POSSIBLE_DUPLICATE"
    assert pair("Foc la poarta 2", "Foc la poarta 2", 16).outcome == "INSUFFICIENT_EVIDENCE"
    late = assess(report("Foc la poarta 2", 61, "b"), [first])
    assert late.excluded == (("a", "outside the time window"),)
    future = assess(report("Foc la poarta 2", 0, "b"), [report("Foc la poarta 2", 5)],
                    as_of=START)
    assert future.excluded == (("a", "timestamp is in the future"),)
    with pytest.raises(ValueError, match="future"):
        assess(report("x", 5), [], as_of=START)


@pytest.mark.parametrize("fields", [
    {"report_id": ""}, {"event_id": " "}, {"text": ""}, {"reported_at": datetime(2030, 1, 1)},
    {"category": "weather"}, {"status": "open"}, {"priority": "high"}, {"references": ["a"]},
])
def test_invalid_reports_are_rejected(fields):
    with pytest.raises(ValueError):
        replace(report("x"), **fields)


def test_closed_incidents_and_confirmed_categories():
    new = report("Foc la poarta 2", 2, "b")
    assert one(new, report("Foc la poarta 2", status="resolved")).outcome == \
        "INSUFFICIENT_EVIDENCE"
    inferred = one(replace(new, category="other"),
                   report("Foc la poarta 2", category="fire_safety"))
    assert inferred.outcome == "POSSIBLE_DUPLICATE"  # unverified categories do not veto
    confirmed = one(replace(new, category="other", category_confirmed=True),
                    report("Foc la poarta 2", category="fire_safety", category_confirmed=True))
    assert confirmed.outcome == "INSUFFICIENT_EVIDENCE"


def test_originals_are_preserved_and_results_are_independent_of_the_batch():
    body = "  SOS!! Foc la POARTA 2 \n"
    new, same = report(body, 2, "n"), report("Foc la poarta 2", 0, "a")
    others = [report("Bătaie în zona B", 1, "c"), report("ajutor", 1, "d")]
    alone = assess(new, [same]).assessments[0]
    batch = assess(new, [others[1], same, others[0]])
    assert alone in batch.assessments and new.text == body
    assert batch == assess(new, [same, *others])
    assert [a.outcome for a in batch.assessments][0] == "POSSIBLE_DUPLICATE"
    assert alone.critical and "visible" in alone.explanation
    assert assess(new, []).assessments == ()


def test_no_transitive_grouping():
    a = report("Foc în zona A", 0, "a")
    b = report("Foc în zona A lângă poarta 2", 1, "b")
    c = report("Foc la poarta 2", 2, "c")
    outcomes = {x.candidate_id: x.outcome for x in assess(c, [a, b]).assessments}
    assert outcomes["b"] == "POSSIBLE_DUPLICATE" and outcomes["a"] != "POSSIBLE_DUPLICATE"


def test_places_and_negation_are_read_carefully():
    assert text.places("zona a fost curățată") == frozenset()
    assert text.places("Poarta 2, gate 2, zone B") == {"gate:2", "zone:B"}
    assert text.place_relation(frozenset({"gate:2"}), frozenset({"zone:A"})) == "unknown"
    assert text.analyse("nu mai e foc").negated == {"fire"}
    assert text.analyse("alb la fata scenei").genders == frozenset()


def test_adapters_use_the_shared_contracts_without_changing_them():
    message = Message(**load_shared("mocks/messages.json")[0])
    incident = Incident(**load_shared("mocks/incidents.json")[0])
    assert report_from_message(message).text == message.body
    assert report_from_message(message).category is None
    converted = report_from_incident(incident)
    assert (converted.category_confirmed, converted.incident_id) == (True, incident.id)


@pytest.mark.parametrize("fields", [
    {"approach": "magic"}, {"threshold": 1.5}, {"weight_text": 2.0},
    {"duplicate_window": timedelta(0)},
])
def test_policy_is_validated(fields):
    with pytest.raises(ValueError):
        Policy(**fields)


def test_no_public_endpoint_was_added():
    # Contract 0.3.0 adds /summary, /simulate and /crowd; no other path may appear.
    assert {route.path for route in router.routes} == {
        "/health", "/analyze", "/dispatch", "/summary", "/simulate", "/crowd"}


# --- state changes (regression cases, not evaluation evidence) -----------------

from sentra_ai.dedup import state  # noqa: E402

FIGHT = "Fight between two groups near gate 8."
BATAIE = "Bătaie între două grupuri la poarta 8."


@pytest.mark.parametrize("first,second", [
    (FIGHT, "The fight at gate 8 is over."),  # the known false positive
    (FIGHT, "The fight at gate 8 is over, groups left."),
    (FIGHT, "The fight at gate 8 has ended."),
    (BATAIE, "Bătaia de la poarta 8 s-a terminat."),
    (BATAIE, "Bătaia de la poarta 8 s-a încheiat."),
    ("A leșinat cineva la bar", "Cel leșinat la bar și-a revenit"),
    ("A man fainted at the bar", "The man who fainted at the bar has recovered"),
    ("A man fainted at the bar", "The man who fainted at the bar is much better"),
    ("A leșinat cineva la bar", "Leșinul de la bar: starea s-a agravat"),
    ("Smoke at tent 4", "The smoke at tent 4 got worse"),
    ("Foc la cortul 4", "Focul de la cortul 4 se extinde"),
    ("Foc la cortul 4", "Focul de la cortul 4 a fost stins"),
    ("Fire at tent 4", "The fire at tent 4 has been extinguished"),
    ("Fire at tent 4", "False alarm about the fire at tent 4"),
])
def test_a_stated_change_is_never_a_redundant_duplicate(first, second):
    for result in (pair(first, second), pair(second, first)):  # either order
        assert result.outcome in ("POSSIBLE_UPDATE", "INSUFFICIENT_EVIDENCE"), result
        assert result.keep_both_visible and result.human_review_required


def test_the_known_case_is_a_possible_update():
    result = pair(FIGHT, "The fight at gate 8 is over.")
    assert result.outcome == "POSSIBLE_UPDATE" and "resolved" in " ".join(result.evidence)


@pytest.mark.parametrize("message", [
    "The fight is not over", "The fight isn't over", "The fight has not ended",
    "Bătaia nu s-a terminat", "Bătaia n-a fost rezolvată", "Focul nu e stins",
    "Fire has not been extinguished", "She has not recovered", "Nu și-a revenit",
    "Încă nu s-a încheiat", "Not a false alarm",
])
def test_negated_resolution_is_not_an_end(message):
    states, _ = state.read(text.fold(message))
    assert states == {"ongoing"}, states
    assert "fire" not in text.analyse(message).negated


@pytest.mark.parametrize("message,expected", [
    ("Generatorul de la scena mică s-a oprit", set()),
    ("S-au stins luminile în camping", set()),
    ("S-a terminat apa la punctul de apă", set()),
    ("Concertul s-a terminat, lumea pleacă", set()),
    ("The tent is over capacity", set()),
    ("The man is over there by the bar", set()),
    ("Is the fight over?", {"unconfirmed"}),
    ("Dacă s-a terminat, anunțați", {"unconfirmed"}),
    ("The seizure has not got worse", set()),
    ("Bătaia s-a oprit", {"resolved"}),
    ("S-a terminat bătaia de la concert", {"resolved"}),
    ("Focul de la generator a fost stins", {"resolved"}),
    ("The fight next to the speakers has stopped", {"resolved"}),
])
def test_phrases_are_read_in_context(message, expected):
    assert state.read(text.fold(message))[0] == expected


@pytest.mark.parametrize("second", [
    "It is over now", "S-a terminat", "Totul s-a agravat",
])
def test_a_state_alone_does_not_link_two_reports(second):
    assert pair(FIGHT, second).outcome in ("INSUFFICIENT_EVIDENCE", "NO_MATCH")
    elsewhere = pair(FIGHT, "The fight at gate 3 is over.")
    assert elsewhere.outcome == "NO_MATCH"
    other_event = assess(report("The fight at gate 8 is over.", 1, "b", event="e2"),
                         [report(FIGHT)])
    assert other_event.assessments == ()


@pytest.mark.parametrize("second", [
    "Another fight near gate 8.", "One more injured in the fight near gate 8.",
    "Încă doi răniți în bătaia de la poarta 8.",
])
def test_additional_victims_stay_separate(second):
    assert pair(FIGHT, second).outcome not in ("POSSIBLE_DUPLICATE", "POSSIBLE_UPDATE")


def test_a_report_after_an_ending_is_not_a_duplicate_of_it():
    result = pair("The fight at gate 8 is over.", FIGHT)
    assert result.outcome == "INSUFFICIENT_EVIDENCE"
    assert any("may be new" in item for item in result.contradictions)


@pytest.mark.parametrize("first,second", [
    (FIGHT, "Two groups are in a fight at gate 8."),
    (BATAIE, "bataie intre doua grupuri la poarta 8"),
    ("Generator off at the second stage", "The generator has stopped at the second stage"),
    ("The fight at gate 8 is over.", "Fight at gate 8 is over."),
])
def test_ordinary_duplicates_are_still_suggested(first, second):
    result = pair(first, second)
    assert result.outcome == "POSSIBLE_DUPLICATE", result


def test_cannot_breathe_is_a_symptom_not_a_negation():
    assert text.analyse("A girl can't breathe at tent 7").negated == frozenset()
    assert pair("Girl having an asthma attack at tent 7",
                "At tent 7 a girl can't breathe, asthma").outcome == "POSSIBLE_DUPLICATE"


def test_the_original_text_is_untouched_by_state_reading():
    original = "  The fight ISN'T over — Gate 8!  "
    kept = report(original, 1, "b")
    assess(kept, [report(FIGHT)])
    assert kept.text == original


# --- M3.7-D1: conflicting records, default threshold, questions, locative "over" ---

GATE_FIGHT = "Fight between two groups near gate 8."


@pytest.mark.parametrize("change", [
    {"status": "resolved"}, {"priority": "critical"}, {"category": "security"},
    {"location": "food court"}, {"text": "Fire at gate 8"},
    {"reported_at": START + timedelta(minutes=1)},
])
def test_conflicting_candidate_records_are_order_independent(change):
    new = report(GATE_FIGHT, 2, "n")
    first = report(GATE_FIGHT, 0, "a", status="in_progress")
    second = replace(first, **change)
    forward = assess(new, [first, second, first], as_of=START + timedelta(minutes=5))
    backward = assess(new, [first, first, second], as_of=START + timedelta(minutes=5))
    assert forward == backward
    (only,) = forward.assessments
    assert (only.outcome, only.score) == ("INSUFFICIENT_EVIDENCE", None)
    assert "conflicting records" in only.contradictions[0] and only.keep_both_visible
    assert forward.conflicts == (tuple(sorted((first, second), key=repr)),)
    assert forward.excluded == (("a", "listed twice in the candidates"),)


@pytest.mark.parametrize("change", [
    {"status": "resolved"}, {"zone_id": "z"}, {"priority": "critical"}, {"reporter_id": "r"},
])
def test_a_replay_with_other_metadata_is_a_conflict(change):
    original = report(GATE_FIGHT, name="a", status="in_progress", priority="normal")
    result = assess(replace(original, **change), [original])
    (only,) = result.assessments
    assert (only.outcome, only.transport_replay) == ("INSUFFICIENT_EVIDENCE", False)
    assert result.conflicts == ((original,),)
    assert assess(original, [original]).assessments[0].transport_replay


def test_identifier_case_and_other_events():
    first = report(GATE_FIGHT, name="a")
    assert assess(report(GATE_FIGHT, 1, "n"), [first, replace(first, report_id="A")]) == \
        assess(report(GATE_FIGHT, 1, "n"), [replace(first, report_id="A"), first])
    other = replace(first, event_id="e2", status="resolved")
    result = assess(report(GATE_FIGHT, 1, "n"), [other, first])
    assert result.conflicts == () and result.excluded == (("a", "different event"),)
    assert result.assessments[0].outcome == "POSSIBLE_DUPLICATE"


def test_the_default_is_the_selected_threshold():
    assert Policy().threshold == 0.65
    new = report("Cineva lesinat si ranit la poarta 2, veniti", 2, "b")
    old = report("A man fainted at gate 2")
    default = assess(new, [old]).assessments[0]
    research = assess(new, [old], Policy("contextual", 0.55)).assessments[0]
    assert 0.55 < default.score < 0.65 and default.score == research.score
    assert default.outcome == "INSUFFICIENT_EVIDENCE"
    assert research.outcome == "POSSIBLE_DUPLICATE"


@pytest.mark.parametrize("question", [
    "Is the fight at gate 8 over?", "Fight at gate 8 over?", "Is the fight over at gate 8?",
])
def test_a_state_question_is_neither_an_end_nor_a_duplicate(question):
    assert state.read(text.fold(question))[0] == {"unconfirmed"}
    for result in (pair(GATE_FIGHT, question), pair(question, GATE_FIGHT),
                   pair(question, "Is the fight at gate 8 over now?")):
        assert result.outcome in ("INSUFFICIENT_EVIDENCE", "NO_MATCH"), result


def test_over_at_a_place_is_a_location_not_an_end():
    message = "He is over at gate 8 and bleeding"
    assert state.read(text.fold(message))[0] == set()
    assert pair("A man is bleeding at gate 8", message).outcome != "POSSIBLE_UPDATE"
    for ended in ("The fight is over at gate 8", "The brawl is over by gate 8",
                  "It is over at gate 8"):
        assert state.read(text.fold(ended))[0] == {"resolved"}, ended
        assert pair(GATE_FIGHT, ended).outcome != "POSSIBLE_DUPLICATE"
    assert state.read(text.fold("Gate 8 is over by the bar"))[0] == {"unconfirmed"}


def test_unchecked_timestamps_are_reported_as_unchecked():
    new, old = report(GATE_FIGHT, 2, "b"), report(GATE_FIGHT)
    assert assess(new, [old]).time_checked is False
    assert assess(new, [old], as_of=START + timedelta(minutes=3)).time_checked is True
