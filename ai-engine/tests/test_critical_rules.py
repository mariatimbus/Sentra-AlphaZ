"""M3.10-B1: suppression defects, emergency wording and false-positive controls.

Every message here is fictional and written for the test.
"""
import pytest

from sentra_ai.dispatch.policy import load_policy
from sentra_ai.config import DEFAULT_POLICY_PATH
from sentra_ai.nlp.rules import analyze_message
from sentra_ai.schemas import Message

POLICY = load_policy(DEFAULT_POLICY_PATH)


def result(body, priority="normal"):
    zero = "00000000-0000-0000-0000-000000000000"
    message = Message(id=zero, event_id=zero, sender_id=zero, channel_id=zero, recipient_id=None,
                      body=body, priority=priority, created_at="2026-12-11T00:00:00Z",
                      expires_at="2026-12-11T01:00:00Z", delivery_state="queued")
    found = analyze_message(message, POLICY, "2026-12-11T00:00:00Z")
    assert found.requires_human_review is True and found.confidence is None
    return found


def outcome(body):
    found = result(body)
    return found.is_incident, found.category, found.priority_suggestion


# --- A. "over" as a place is not a cancellation ------------------------------

@pytest.mark.parametrize("body, category", [
    ("The fire is over there.", "fire_safety"),
    ("The fire is over there near Gate 2.", "fire_safety"),
    ("The fire is over by the main stage", "fire_safety"),
    ("The fire is over here!", "fire_safety"),
    ("The knife is over there", "security"),
])
def test_locative_over_keeps_the_signal(body, category):
    assert outcome(body) == (True, category, "critical")


@pytest.mark.parametrize("body", [
    "The fire is over.", "The fire is over now.", "The fire is over, thanks.",
    "The fire is over and everyone is fine.", "The fire has been extinguished.",
    "There is no fire.", "The fire was put out.", "Focul a fost stins.",
])
def test_real_resolutions_stay_filtered(body):
    assert outcome(body) == (False, None, "normal")


# --- B. a report after a help contingency ------------------------------------

@pytest.mark.parametrize("body, category", [
    ("Dacă nu vine nimeni, omul sângerează.", "medical"),
    ("Daca nu veniti repede, fata nu mai respira", "medical"),
    ("Dacă nu ajunge ambulanța, un om se sufocă", "medical"),
    ("If nobody comes, the man is bleeding.", "medical"),
    ("If no one arrives, she is not breathing", "medical"),
    ("If you don't come now, someone is choking", "medical"),
    ("Dacă nu vine nimeni, the man is bleeding", "medical"),
])
def test_factual_report_after_a_help_contingency_is_kept(body, category):
    found = result(body)
    assert found.is_incident and found.category == category


@pytest.mark.parametrize("body", [
    "Dacă un om sângerează, sunați medicul.",
    "Dacă cineva nu respiră, chemați ambulanța",
    "If someone is bleeding, call the medic.",
    "If nobody comes, someone could get injured.",
    "Dacă nu vine nimeni, omul o să sângereze",
    "If it rains, the stage floods and there is no power",
    "In case of fire, use the exit.",
])
def test_hypotheticals_and_drills_stay_filtered(body):
    assert result(body).is_incident is False


# --- C. requests for responders and injury wording ---------------------------

@pytest.mark.parametrize("body", [
    "We need medics at Gate 2 now", "Send paramedics!", "Please call a doctor",
    "Avem nevoie de un doctor la intrare", "Chemați pompierii!", "Call the fire brigade",
    "Send security to the main stage", "Need police at zone B", "Chemați poliția",
    "Trimiteți paza la bar", "Doctor needed at the food court", "Call the fire team now",
    "There is no doctor here!",
])
def test_responder_request_is_an_incident_without_an_invented_category(body):
    assert outcome(body)[:2] == (True, None)
    assert outcome(body)[2] != "critical"


@pytest.mark.parametrize("body", [
    "The doctor is on break", "Medics are on standby", "Security briefing at nine",
    "We need security passes for the crew", "Need medics for next week's shift schedule",
    "We don't need a doctor", "No need to call the police", "Nu mai avem nevoie de doctor",
    "Pompierii sunt la post", "Do not send security", "If needed, call a doctor.",
    "Drill: send paramedics", "The police station is closed",
])
def test_mentions_and_routine_staffing_are_not_incidents(body):
    assert result(body).is_incident is False


@pytest.mark.parametrize("body, priority", [
    ("A woman is hurt near the barrier", "urgent"),
    ("My friend got hurt", "urgent"),
    ("Lady cut her foot, lots of blood", "urgent"),
    ("He is losing blood", "urgent"),
    ("The guy can't get air", "critical"),
    ("Nu mai pot respira", "critical"),
    ("Fata nu mai are aer", "critical"),
    ("She is struggling to breathe", "critical"),
    ("Possible anaphylaxis at the first aid tent", "critical"),
])
def test_injury_and_breathing_wording(body, priority):
    assert outcome(body) == (True, "medical", priority)


@pytest.mark.parametrize("body", [
    "No one is hurt", "He is not hurt", "Nobody got hurt", "My feet hurt from dancing",
    "Blood donation tent opens at ten", "Nu are aer condiționat în cort",
])
def test_injury_wording_controls(body):
    assert result(body).is_incident is False


# --- D. false positives ------------------------------------------------------

@pytest.mark.parametrize("body", [
    "Fire exit.", "The fire exit is on the left", "Fire team.",
    "The fire team meets at noon", "Check the fire extinguisher", "Can I help?",
    "How can we help?", "The medical team is no longer needed.",
])
def test_infrastructure_offers_and_stand_downs_are_not_incidents(body):
    assert result(body).is_incident is False


@pytest.mark.parametrize("body, category, priority", [
    ("Help! Someone is not breathing.", "medical", "critical"),
    ("Fire blocking the exit.", "fire_safety", "critical"),
    ("We need the medical team now.", "medical", "urgent"),
    ("The fire exit is blocked", "crowd", "urgent"),
    ("Smoke at the fire exit", "fire_safety", "urgent"),
    ("Can I get help?", None, "urgent"),
    ("The medical team is no longer needed, but he is not breathing", "medical", "critical"),
])
def test_genuine_emergencies_remain(body, category, priority):
    assert outcome(body) == (True, category, priority)


@pytest.mark.parametrize("body", ["Fire exit.", "Can I help?", "The fire is over."])
def test_sender_priority_still_wins(body):
    assert result(body, "critical").is_incident is True


@pytest.mark.parametrize("body", [
    "The fire crew is understaffed", "Fire team missing two", "Fire crew-ul e incomplet",
])
def test_a_short_staffed_crew_is_flagged_without_category_or_severity(body):
    assert outcome(body) == (True, None, "normal")


@pytest.mark.parametrize("body", ["The fire crew is complete", "Fire team meeting is short"])
def test_crew_mentions_stay_routine(body):
    assert result(body).is_incident is False


@pytest.mark.parametrize("body, category, priority, location", [
    ("Fire lane is blocked.", "infrastructure", "urgent", None),
    ("Fire marshal needed at Gate 2.", None, "urgent", "Gate 2"),
    ("Fire department needed now.", None, "urgent", None),
    ("The fire assembly point is blocked.", "infrastructure", "urgent", None),
    ("Fire safety hazard behind the stage.", "fire_safety", "urgent", None),
    ("The fire extinguisher is broken.", "fire_safety", "urgent", None),
    ("There is a fire near the extinguisher.", "fire_safety", "critical", None),
    ("We need the fire team now.", None, "urgent", None),
    ("The fire marshal is at Gate 2, flames behind the stage.", "fire_safety", "critical", "Gate 2"),
])
def test_fire_context_preserves_independent_evidence(body, category, priority, location):
    found = result(body)
    assert (found.is_incident, found.category, found.priority_suggestion, found.reported_location) == (
        True, category, priority, location)


@pytest.mark.parametrize("body", [
    "Where is the fire exit?", "The fire team is on duty.",
    "Fire extinguisher inspection tomorrow.", "The fire marshal is at Gate 2.",
    "The fire lane is clear.", "Fire department briefing tomorrow.",
    "There is no fire safety hazard.", "The fire extinguisher is not broken.",
    "If there is a fire, use the emergency exit.", "The fire team is no longer needed.",
    "Don't call the fire marshal.", "Drill: fire department needed now.",
])
def test_fire_references_without_active_evidence_stay_filtered(body):
    assert outcome(body) == (False, None, "normal")


def test_fire_context_preserves_explicit_critical_priority():
    found = result("Fire marshal needed at Gate 2.", "critical")
    assert found.is_incident and found.category is None and found.priority_suggestion == "critical"
