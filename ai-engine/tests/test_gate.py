"""E1-E8 evidence: computed from predictions, validated from counts only."""
import copy
import math

import pytest

from sentra_ai.training import gate

DATASET = {"name": "acceptance", "sha256": "a" * 64}


def perfect_rows() -> list[dict]:
    """Rows meeting every support minimum, as a deterministic fixture."""
    rows, languages = [], ["ro", "ro", "en", "en", "mixed"]

    def add(is_incident, category, group, tags=()):
        rows.append({"is_incident": is_incident, "category": category, "group_id": group,
                     "language": languages[len(rows) % 5], "tags": list(tags)})

    for c in gate.CATEGORIES:
        for i in range(110):
            add(True, c, f"{c}-{i % 22}", ["critical"] if i < 16 else
                ["explicit_urgent"] if i < 26 else [])
    for i in range(150):
        add(True, None, f"none-{i % 30}", ["sos"] if i < 40 else [])
    for i in range(320):
        rows.append({"is_incident": False, "category": None, "group_id": f"non-{i % 64}",
                     "language": ["ro", "en", "ro", "en", "mixed"][i % 5],
                     "tags": ["cancellation"] if i < 90 else ["drill"] if i < 160 else []})
    return rows


def entries(rows=None, pipeline=None, rules=None, checks=4, failures=0):
    rows = rows or perfect_rows()
    pipeline = pipeline or [(r["is_incident"], r["category"]) for r in rows]
    rules = rules or [(False, None)] * len(rows)
    return gate.compute_gate(rows, pipeline, rules, checks, failures, DATASET)


def test_perfect_evidence_passes_and_meets_support():
    assert gate.validate_gate(entries(), DATASET) == []
    assert gate.support_failures(gate.support_counts(perfect_rows()), "acceptance") == []


def by(entries_, criterion):
    return next(e for e in entries_ if e["criterion"] == criterion)


@pytest.mark.parametrize("tamper,expected", [
    (lambda e: e.pop(3), "E4 is missing"),
    (lambda e: e.append(copy.deepcopy(e[3])), "E4 appears 2 times"),
    (lambda e: e.append({**copy.deepcopy(e[0]), "criterion": "E9"}), "unknown criterion"),
    (lambda e: by(e, "E1").update(value=0.5), "E1 stored result does not match"),
    (lambda e: by(e, "E1").update(value=math.nan), "E1 stored result does not match"),
    (lambda e: by(e, "E1")["counts"].update(detected=10**6), "E1 evidence is invalid"),
    (lambda e: by(e, "E1")["counts"].update(detected=-1), "E1 evidence is invalid"),
    (lambda e: by(e, "E1")["counts"].update(detected=True), "E1 evidence is invalid"),
    (lambda e: by(e, "E4")["counts"].update(outputs=0, correct=0), "E4 evidence is invalid"),
    (lambda e: by(e, "E4").update(dataset={"name": "tune", "sha256": "b" * 64}),
     "E4 was measured on another dataset"),
    (lambda e: by(e, "E5")["counts"]["per_class"].pop("other"), "E5 evidence is invalid"),
    (lambda e: by(e, "E8")["counts"].update(checks=0, failed=0), "E8 evidence is invalid"),
    (lambda e: by(e, "E3")["counts"].update(incidents=0), "E3 evidence is invalid"),
    (lambda e: by(e, "E2")["counts"]["missed"].update(overall=3), "E2 evidence is invalid"),
])
def test_tampered_evidence_is_rejected(tamper, expected):
    evidence = entries()
    tamper(evidence)
    problems = gate.validate_gate(evidence, DATASET)
    assert any(expected in p for p in problems), problems


def test_a_failed_criterion_cannot_be_marked_passed():
    rows = perfect_rows()
    silent = [(r["is_incident"], None) for r in rows]  # abstains on every category
    evidence = entries(rows, silent)
    assert any("E4" in p for p in gate.validate_gate(evidence, DATASET))
    for e in evidence:
        e["passed"] = True
    problems = gate.validate_gate(evidence, DATASET)
    assert any("does not match" in p for p in problems)


def test_flagging_everything_or_abstaining_cannot_pass():
    rows = perfect_rows()
    everything = [(True, r["category"]) for r in rows]
    problems = gate.validate_gate(entries(rows, everything), DATASET)
    assert "E7 failed" in problems
    silent = [(r["is_incident"], None) for r in rows]
    problems = gate.validate_gate(entries(rows, silent), DATASET)
    assert "E4 evidence is invalid (denominator is zero)" in problems
    assert "E5 failed" in problems


def test_safeguard_failures_fail_e8():
    assert "E8 failed" in gate.validate_gate(entries(failures=1), DATASET)


def test_mismatched_inputs_are_rejected():
    rows = perfect_rows()
    with pytest.raises(ValueError):
        gate.compute_gate(rows, [(True, None)], [(True, None)] * len(rows), 1, 0, DATASET)


def test_support_minimums_by_role():
    counts = gate.support_counts(perfect_rows()[: len(perfect_rows()) // 2])
    assert gate.support_failures(counts, "acceptance")
    assert gate.support_failures({}, "tune") == ["support counts are incomplete"]


@pytest.mark.parametrize("change,problem", [
    ({"t_low": math.nan}, "t_low"),
    ({"t_low": math.inf}, "t_low"),
    ({"category_score": 1.5}, "category_score"),
    ({"category_margin": -0.1}, "category_margin"),
    ({"t_override": 0.9, "t_low": 0.5}, "t_override is above t_low"),
    ({"conflict_score": 0.5}, "conflict_score is below"),
    ({"conflict_margin": 0.0, "category_margin": 0.2}, "conflict_margin is below"),
    ({"t_low": "0.5"}, "t_low"),
    ({"extra": 0.1}, "unknown fields"),
])
def test_threshold_validation(change, problem):
    values = {"t_low": 0.5, "t_override": 0.4, "category_score": 0.7, "category_margin": 0.1,
              "conflict_score": 0.8, "conflict_margin": 0.2, **change}
    assert any(problem in p for p in gate.validate_thresholds(values))


def test_valid_thresholds_pass():
    assert gate.validate_thresholds({"t_low": 0.5, "t_override": 0.4, "category_score": 0.7,
                                     "category_margin": 0.1, "conflict_score": 1.0,
                                     "conflict_margin": 1.0}) == []


def test_development_gate_is_recomputed():
    counts = {"incidents": 100, "detected": 99, "non_incidents": 10, "dismissed": 7,
              "labelled": 80, "covered": 60, "outputs": 62, "correct": 60}
    values, passed = gate.evaluate_development(counts)
    assert passed
    record = {"counts": counts, "values": values, "passed": True}
    assert gate.validate_development(record) == []
    failing = {**counts, "dismissed": 5}
    assert gate.validate_development({"counts": failing, "values": values, "passed": True})


def test_runtime_code_hash_covers_the_decision_code():
    assert len(gate.runtime_code_hash()) == 64
    assert "nlp/fusion.py" in gate.RUNTIME_CODE_FILES
