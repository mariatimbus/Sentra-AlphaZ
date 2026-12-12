"""The decision policy, with hand-written model scores."""
import itertools

import pytest

from sentra_ai.nlp.fusion import Prediction, Thresholds, decide, keyword_evidence

T = Thresholds(t_low=0.40, t_override=0.20, category_score=0.70, category_margin=0.20)
PRIORITIES = ["low", "normal", "urgent", "critical"]


def run(body, score=0.9, categories=None, priority="normal"):
    return decide(body, priority, Prediction(score, categories or {}), T)


def sure(category):
    return {category: 0.9, "other" if category != "other" else "crowd": 0.05}


def note_codes(decision):
    return {note.split(":")[0] for note in decision.notes}


@pytest.mark.parametrize("priority", ["urgent", "critical"])
def test_reporter_priority_cannot_be_overridden(priority):
    decision = run("Ne vedem la cort", score=0.0, priority=priority)
    assert decision.is_incident
    assert decision.priority == priority


def test_critical_keyword_outweighs_the_model():
    decision = run("Cineva nu respiră", score=0.0)
    assert decision.is_incident and decision.priority == "critical"
    assert "RULE_OVERRIDE" in note_codes(decision)


@pytest.mark.parametrize("score,incident,code", [
    (0.19, False, "MODEL_OVERRIDES_KEYWORD"),
    (0.20, True, "WEAK_KEYWORD_KEPT"),  # only strictly below overrides
    (0.39, True, "WEAK_KEYWORD_KEPT"),
])
def test_weak_keywords_need_a_confident_model_to_be_dismissed(score, incident, code):
    decision = run("Nu mai e nevoie de medic", score=score)
    assert decision.is_incident is incident
    assert code in note_codes(decision)


@pytest.mark.parametrize("score,incident", [(0.39, False), (0.40, True)])
def test_without_keywords_the_threshold_decides(score, incident):
    assert run("Ne vedem la cort", score=score).is_incident is incident


def test_uncertain_region_stays_an_incident_and_is_marked():
    assert "MODEL_UNCERTAIN" in note_codes(run("Ne vedem la cort", score=0.50))
    assert "MODEL_UNCERTAIN" not in note_codes(run("Ne vedem la cort", score=0.65))
    unknown = run("Ne vedem la cort", score=None)
    assert unknown.is_incident and "MODEL_UNCERTAIN" in note_codes(unknown)


def test_dismissed_message_keeps_the_senders_priority():
    decision = run("Nu mai e nevoie de medic", score=0.0, priority="low")
    assert not decision.is_incident
    assert decision.priority == "low" and decision.category is None


@pytest.mark.parametrize("body", [
    "SOS la scena principală", "sos la scena principală", "sos ajutor urgent",
    "SOS", "sos la standul de burgeri", "am rămas fără sos", "sos de la scenă",
    "sos de roșii vărsat, cineva a căzut, ajutor",
    "sos pentru burgeri, sos la poarta 2",  # one culinary use does not cover the other
])
def test_emergency_or_ambiguous_sos_is_protected(body):
    signals, culinary = keyword_evidence(body, "normal")
    assert signals and not culinary
    decision = run(body, score=0.0)
    assert decision.is_incident and decision.priority == "critical"


@pytest.mark.parametrize("body", [
    "Avem nevoie de sos pentru burgeri.", "Adu sos de roșii la stand.",
    "SOS DE ROȘII la stand", "Vrei sos picant?",
])
def test_culinary_sos_is_not_an_emergency_signal(body):
    assert keyword_evidence(body, "normal") == ([], True)
    decision = run(body, score=0.0)
    assert not decision.is_incident and decision.priority == "normal"


@pytest.mark.parametrize("priority", ["urgent", "critical"])
def test_flagged_sender_keeps_sos_protected(priority):
    signals, culinary = keyword_evidence("sos de rosii", priority)
    assert signals and not culinary


@pytest.mark.parametrize("body,categories,expected,code", [
    ("Se întâmplă ceva", sure("crowd"), "crowd", "MODEL_CATEGORY"),
    ("Iese fum din cort", sure("fire_safety"), "fire_safety", "MODEL_CATEGORY"),
    ("Iese fum din cort", sure("medical"), None, "CATEGORY_CONFLICT"),
    ("A leșinat cineva", sure("crowd"), None, "CATEGORY_CONFLICT"),
    ("Bătaie și un om rănit", sure("security"), None, "CATEGORY_CONFLICT"),
    ("A leșinat cineva", {}, "medical", "RULE_CATEGORY"),
    ("E o bătaie", {"security": 0.4, "crowd": 0.3}, "security", "RULE_CATEGORY"),
    ("Trimiteți un medic", {}, None, "CATEGORY_UNDETERMINED"),
    ("Iese fum din cort", {}, None, "CATEGORY_UNDETERMINED"),
    ("Ajutor", {"medical": 0.69, "crowd": 0.1}, None, "CATEGORY_UNDETERMINED"),
    ("Ajutor", {"medical": 0.72, "crowd": 0.55}, None, "CATEGORY_UNDETERMINED"),
])
def test_category_evidence(body, categories, expected, code):
    decision = run(body, categories=categories)
    assert decision.category == expected
    assert code in note_codes(decision)


def test_priority_is_never_lowered_and_flagged_messages_are_incidents():
    bodies = ["Ne vedem la cort", "nu respira", "avem nevoie de medic", "sos de rosii", "sos"]
    for body, priority, score in itertools.product(bodies, PRIORITIES, [None, 0.0, 0.5, 1.0]):
        decision = run(body, score=score, priority=priority)
        assert PRIORITIES.index(decision.priority) >= PRIORITIES.index(priority)
        if priority in ("urgent", "critical"):
            assert decision.is_incident


# --- fusion-2 options (each off by default, so the tests above are the V1 policy) ---

from sentra_ai.nlp.fusion import FusionOptions  # noqa: E402

T2 = Thresholds(t_low=0.40, t_override=0.20, category_score=0.70, category_margin=0.20,
                conflict_score=0.85, conflict_margin=0.50)


def run2(body, score=0.9, categories=None, priority="normal", **options):
    return decide(body, priority, Prediction(score, categories or {}), T2,
                  FusionOptions(**options))


def test_negated_weak_keyword_is_not_evidence_with_negation_scope():
    off = run2("Nu mai e nevoie de medic", score=0.3)  # between t_override and t_low
    on = run2("Nu mai e nevoie de medic", score=0.3, negation_scope=True)
    assert off.is_incident and not on.is_incident
    assert "NEGATED_KEYWORD" in note_codes(on)


@pytest.mark.parametrize("body", [
    "Nu mai e fum, dar cineva nu respiră", "Nu e foc", "No fire", "nu e sos", "not an SOS",
    "Exercițiu: incendiu la scena mare",
])
def test_negated_critical_keywords_stay_critical(body):
    """D3: negation never removes a critical keyword or any non-culinary sos."""
    decision = run2(body, score=0.0, negation_scope=True)
    assert decision.is_incident and decision.priority == "critical"


def test_negation_scope_ends_at_contrast():
    decision = run2("Nu e nevoie de ajutor la bar, dar avem un rănit la poarta 2", score=0.3,
                    negation_scope=True)
    assert decision.is_incident


def test_weak_conflict_needs_the_stricter_thresholds():
    body = "Iese fum din cort"  # weak fire keyword
    medical = {"medical": 0.90, "fire_safety": 0.05}
    assert run2(body, categories=medical).category is None  # V1 veto
    assert run2(body, categories=medical, weak_conflict=True).category == "medical"
    close = {"medical": 0.80, "fire_safety": 0.15}  # passes plain, not conflict thresholds
    assert run2(body, categories=close, weak_conflict=True).category is None


def test_strong_conflict_still_vetoes():
    decision = run2("A leșinat cineva", categories={"crowd": 0.99, "medical": 0.0},
                    weak_conflict=True)
    assert decision.category is None and "CATEGORY_CONFLICT" in note_codes(decision)


def test_several_model_categories_give_none():
    T3 = Thresholds(0.4, 0.2, 0.30, 0.0)
    both = Prediction(0.9, {"medical": 0.45, "security": 0.40, "crowd": 0.15})
    assert decide("Ajutor", "normal", both, T3).category == "medical"
    assert decide("Ajutor", "normal", both, T3,
                  FusionOptions(multi_category_null=True)).category is None


def test_none_class_means_the_model_abstains():
    decision = run2("Ajutor", categories={"none": 0.9, "medical": 0.1})
    assert decision.category is None and "CATEGORY_UNDETERMINED" in note_codes(decision)
    rule = run2("A leșinat cineva", categories={"none": 0.9, "medical": 0.1})
    assert rule.category == "medical" and "RULE_CATEGORY" in note_codes(rule)


def test_options_never_weaken_priority_safeguards():
    bodies = ["Ne vedem la cort", "nu respira", "nu mai e nevoie de medic", "sos de rosii",
              "SOS", "nu e sos", "if there is a fire use exit B"]
    for body, priority, score in itertools.product(bodies, PRIORITIES, [None, 0.0, 0.5, 1.0]):
        for flags in itertools.product([False, True], repeat=3):
            decision = decide(body, priority, Prediction(score, {"medical": 1.0}), T2,
                              FusionOptions(*flags))
            assert PRIORITIES.index(decision.priority) >= PRIORITIES.index(priority)
            if priority in ("urgent", "critical"):
                assert decision.is_incident
