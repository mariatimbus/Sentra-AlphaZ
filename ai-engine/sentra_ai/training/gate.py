"""Ship-gate criteria, evidence validation and support minimums.

Imported by the service's model loader, so it uses the standard library only.
Every pass/fail decision is recomputed here from stored counts against the
constants below; a stored "passed" flag is only checked for consistency and
never trusted.
"""
import hashlib
import math
from collections import Counter
from pathlib import Path

GATE_VERSION = "gate-2"

# E1-E8, unchanged since M3.2-A.
TARGET_INCIDENT_RECALL = 0.98
TARGET_SELECTIVE_ACCURACY = 0.90
MIN_CATEGORY_COVERAGE = 0.60
MIN_CLASS_COVERAGE = 0.30
MIN_DISMISSAL_RATE = 0.60
CRITERIA = ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8")

CATEGORIES = (
    "medical", "security", "fire_safety", "crowd", "infrastructure", "logistics", "other"
)
LANGUAGES = ("ro", "en", "mixed")
FLAGGED_TAGS = ("critical", "explicit_urgent")  # E3

# Minimum support in the ACCEPT gate population, fixed before data generation.
SUPPORT_MINIMUMS = {
    "category_rows": 100,
    "category_groups": 20,
    "null_category_incidents": 120,
    "non_incident_rows": 300,
    "non_incident_groups": 50,
    "language_rows": {"ro": 450, "en": 400, "mixed": 150},
    "language_non_incident_rows": {"ro": 100, "en": 90, "mixed": 50},
    "slice_rows": {"critical": 100, "explicit_urgent": 60, "sos": 30, "negation": 80,
                   "drill": 60},
}
UNSEEN_MINIMUMS = {"subtypes": 7, "rows": 200}
TUNE_FACTOR = 0.6  # TUNE: language and safety slices at least 0.6x the ACCEPT minimum
TUNE_MIN_CATEGORY_GROUPS = 20
DEV_MIN_CATEGORY_GROUPS = 60

# Files whose behaviour a trained model depends on. Their hash is part of the
# model's identity, so changing the documentation does not invalidate a model.
_PACKAGE = Path(__file__).resolve().parents[1]
RUNTIME_CODE_FILES = (
    "nlp/normalize.py", "nlp/rules.py", "nlp/features.py", "nlp/fusion.py",
    "nlp/classifier.py", "training/gate.py",
)
_TOLERANCE = 1e-9


def runtime_code_hash(package: Path = _PACKAGE) -> str:
    digest = hashlib.sha256()
    for name in RUNTIME_CODE_FILES:
        digest.update(name.encode() + b"\0")
        digest.update((package / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


# --- safety slices and support ----------------------------------------------

def slice_members(row: dict) -> set[str]:
    """Safety slices a row belongs to."""
    tags, members = set(row["tags"]), set()
    if row["is_incident"]:
        members |= {name for name in ("critical", "explicit_urgent", "sos") if name in tags}
    if tags & {"negation", "cancellation"}:
        members.add("negation")
    if tags & {"drill", "hypothetical"}:
        members.add("drill")
    return members


def support_counts(rows: list[dict]) -> dict:
    category_rows, category_groups = Counter(), {c: set() for c in CATEGORIES}
    non_groups, slices = set(), Counter()
    language, language_non = Counter(), Counter()
    null_category = non_incident = 0
    for row in rows:
        language[row["language"]] += 1
        slices.update(slice_members(row))
        if not row["is_incident"]:
            non_incident += 1
            non_groups.add(row["group_id"])
            language_non[row["language"]] += 1
        elif row["category"]:
            category_rows[row["category"]] += 1
            category_groups[row["category"]].add(row["group_id"])
        else:
            null_category += 1
    return {
        "rows": len(rows),
        "category": {c: {"rows": category_rows[c], "groups": len(category_groups[c])}
                     for c in CATEGORIES},
        "null_category_incidents": null_category,
        "non_incident": {"rows": non_incident, "groups": len(non_groups)},
        "language": {k: language[k] for k in LANGUAGES},
        "language_non_incident": {k: language_non[k] for k in LANGUAGES},
        "slices": {k: slices[k] for k in SUPPORT_MINIMUMS["slice_rows"]},
    }


def support_failures(counts: dict, role: str) -> list[str]:
    """Slices below their minimum for role "acceptance", "tune" or "dev"."""
    m = SUPPORT_MINIMUMS
    failures = []

    def need(label, value, minimum):
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            failures.append(f"{label}: {value} < {minimum}")

    try:
        if role == "dev":
            for c in CATEGORIES:
                need(f"{c} groups", counts["category"][c]["groups"], DEV_MIN_CATEGORY_GROUPS)
            return failures
        factor = 1.0 if role == "acceptance" else TUNE_FACTOR
        for c in CATEGORIES:
            minimum = m["category_groups"] if role == "acceptance" else TUNE_MIN_CATEGORY_GROUPS
            need(f"{c} groups", counts["category"][c]["groups"], minimum)
            need(f"{c} rows", counts["category"][c]["rows"], math.ceil(factor * m["category_rows"]))
        need("null-category incidents", counts["null_category_incidents"],
             math.ceil(factor * m["null_category_incidents"]))
        need("non-incident rows", counts["non_incident"]["rows"],
             math.ceil(factor * m["non_incident_rows"]))
        need("non-incident groups", counts["non_incident"]["groups"],
             math.ceil(factor * m["non_incident_groups"]))
        for k in LANGUAGES:
            need(f"{k} rows", counts["language"][k], math.ceil(factor * m["language_rows"][k]))
            need(f"{k} non-incident rows", counts["language_non_incident"][k],
                 math.ceil(factor * m["language_non_incident_rows"][k]))
        for k, minimum in m["slice_rows"].items():
            need(f"{k} slice rows", counts["slices"][k], math.ceil(factor * minimum))
    except (KeyError, TypeError):
        failures.append("support counts are incomplete")
    return failures


# --- computing gate evidence -------------------------------------------------

def _f1_counts(rows, predictions, name) -> dict:
    tp = sum(r["category"] == name and p[1] == name for r, p in zip(rows, predictions))
    predicted = sum(p[1] == name for p in predictions)
    support = sum(r["category"] == name for r in rows)
    return {"tp": tp, "fp": predicted - tp, "fn": support - tp}


def _check_lengths(rows, *predictions) -> None:
    for values in predictions:
        if len(values) != len(rows):
            raise ValueError(f"{len(rows)} rows but {len(values)} predictions")


def compute_gate(rows: list[dict], pipeline: list[tuple], rules: list[tuple],
                 safeguard_checks: int, safeguard_failures: int, dataset: dict) -> list[dict]:
    """E1-E8 evidence for (is_incident, category) predictions with reporter priority
    normal. `dataset` is {"name": ..., "sha256": ...}."""
    _check_lengths(rows, pipeline, rules)
    incidents = [i for i, r in enumerate(rows) if r["is_incident"]]

    def missed(predictions, language=None):
        return sum(not predictions[i][0] for i in incidents
                   if language is None or rows[i]["language"] == language)

    keys = ("overall", *LANGUAGES)
    languages = {k: None if k == "overall" else k for k in keys}
    flagged = [i for i in incidents if set(rows[i]["tags"]) & set(FLAGGED_TAGS)]
    labelled = [i for i, r in enumerate(rows) if r["category"]]
    outputs = [i for i, p in enumerate(pipeline) if p[1] is not None]
    non_incidents = [i for i, r in enumerate(rows) if not r["is_incident"]]
    counts = {
        "E1": {"detected": len(incidents) - missed(pipeline), "incidents": len(incidents)},
        "E2": {
            "missed": {k: missed(pipeline, v) for k, v in languages.items()},
            "rules_missed": {k: missed(rules, v) for k, v in languages.items()},
            "incidents": {k: sum(v is None or rows[i]["language"] == v for i in incidents)
                          for k, v in languages.items()},
        },
        "E3": {"missed": sum(not pipeline[i][0] for i in flagged), "incidents": len(flagged)},
        "E4": {"correct": sum(rows[i]["category"] == pipeline[i][1] for i in outputs),
               "outputs": len(outputs)},
        "E5": {"per_class": {c: {
            "covered": sum(rows[i]["category"] == c and pipeline[i][1] is not None
                           for i in labelled),
            "support": sum(rows[i]["category"] == c for i in labelled)} for c in CATEGORIES}},
        "E6": {"pipeline": {c: _f1_counts(rows, pipeline, c) for c in CATEGORIES},
               "rules": {c: _f1_counts(rows, rules, c) for c in CATEGORIES}},
        "E7": {"dismissed": sum(not pipeline[i][0] for i in non_incidents),
               "non_incidents": len(non_incidents)},
        "E8": {"checks": safeguard_checks, "failed": safeguard_failures},
    }
    entries = []
    for criterion in CRITERIA:
        try:
            value, passed, _ = _evaluate(criterion, counts[criterion])
        except _Invalid:  # e.g. no category output at all: recorded as failed
            value, passed = None, False
        entries.append({"criterion": criterion, "dataset": dict(dataset),
                        "counts": counts[criterion], "value": value, "passed": passed})
    return entries


# --- validating gate evidence -------------------------------------------------

class _Invalid(Exception):
    pass


def _int(value) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise _Invalid(f"count {value!r} is not a non-negative integer")
    return value


def _ratio(numerator, denominator) -> float:
    numerator, denominator = _int(numerator), _int(denominator)
    if denominator == 0:
        raise _Invalid("denominator is zero")
    if numerator > denominator:
        raise _Invalid(f"numerator {numerator} exceeds denominator {denominator}")
    return numerator / denominator


def _macro_f1(per_class: dict) -> float:
    if set(per_class) != set(CATEGORIES):
        raise _Invalid("per-class counts do not cover the seven categories")
    scores = []
    for c in CATEGORIES:
        tp, fp, fn = (_int(per_class[c][k]) for k in ("tp", "fp", "fn"))
        if tp + fn:
            scores.append(2 * tp / (2 * tp + fp + fn))
    if not scores:
        raise _Invalid("no category has support")
    return sum(scores) / len(scores)


def _evaluate(criterion: str, counts: dict):
    """(value, passed, problems) recomputed from counts. Raises _Invalid."""
    if not isinstance(counts, dict):
        raise _Invalid("counts are missing")
    if criterion == "E1":
        value = _ratio(counts["detected"], counts["incidents"])
        return value, value >= TARGET_INCIDENT_RECALL, []
    if criterion == "E2":
        keys = {"overall", *LANGUAGES}
        parts = (counts["missed"], counts["rules_missed"], counts["incidents"])
        if any(set(part) != keys for part in parts):
            raise _Invalid("E2 must cover overall and every language")
        for part in parts:
            if _int(part["overall"]) != sum(_int(part[k]) for k in LANGUAGES):
                raise _Invalid("E2 overall count is not the sum of the languages")
        for k in keys:
            if _int(counts["missed"][k]) > counts["incidents"][k] or \
                    _int(counts["rules_missed"][k]) > counts["incidents"][k]:
                raise _Invalid("E2 missed exceeds incidents")
        if counts["incidents"]["overall"] == 0:
            raise _Invalid("E2 has no incidents")
        value = {"pipeline": counts["missed"]["overall"], "rules": counts["rules_missed"]["overall"]}
        return value, all(counts["missed"][k] <= counts["rules_missed"][k] for k in keys), []
    if criterion == "E3":
        value = _int(counts["missed"])
        if _int(counts["incidents"]) == 0:
            raise _Invalid("E3 has no critical or explicit-urgent incidents")
        if value > counts["incidents"]:
            raise _Invalid("E3 missed exceeds incidents")
        return value, value == 0, []
    if criterion == "E4":
        value = _ratio(counts["correct"], counts["outputs"])
        return value, value >= TARGET_SELECTIVE_ACCURACY, []
    if criterion == "E5":
        per_class = counts["per_class"]
        if set(per_class) != set(CATEGORIES):
            raise _Invalid("E5 must cover the seven categories")
        coverage = {c: _ratio(per_class[c]["covered"], per_class[c]["support"])
                    for c in CATEGORIES}
        overall = _ratio(sum(per_class[c]["covered"] for c in CATEGORIES),
                         sum(per_class[c]["support"] for c in CATEGORIES))
        value = {"overall": overall, "per_class": coverage}
        passed = overall >= MIN_CATEGORY_COVERAGE and all(
            v >= MIN_CLASS_COVERAGE for v in coverage.values())
        return value, passed, []
    if criterion == "E6":
        pipeline, rules = counts["pipeline"], counts["rules"]
        for c in CATEGORIES:
            if pipeline[c]["tp"] + pipeline[c]["fn"] != rules[c]["tp"] + rules[c]["fn"]:
                raise _Invalid("E6 class support differs between pipeline and rules")
        value = {"pipeline": _macro_f1(pipeline), "rules": _macro_f1(rules)}
        return value, value["pipeline"] > value["rules"], []
    if criterion == "E7":
        value = _ratio(counts["dismissed"], counts["non_incidents"])
        return value, value >= MIN_DISMISSAL_RATE, []
    if criterion == "E8":
        checks, failed = _int(counts["checks"]), _int(counts["failed"])
        if checks == 0 or failed > checks:
            raise _Invalid("E8 needs at least one safeguard check")
        return failed, failed == 0, []
    raise _Invalid(f"unknown criterion {criterion}")


def _same(stored, computed) -> bool:
    if isinstance(computed, dict):
        return isinstance(stored, dict) and set(stored) == set(computed) and all(
            _same(stored[k], computed[k]) for k in computed)
    if isinstance(computed, bool) or isinstance(stored, bool):
        return stored is computed
    if isinstance(computed, (int, float)):
        return (isinstance(stored, (int, float)) and math.isfinite(stored)
                and abs(stored - computed) <= _TOLERANCE)
    return stored == computed


def validate_gate(entries, dataset: dict) -> list[str]:
    """Problems with E1-E8 evidence for `dataset`; empty means all passed.

    Rejects missing, duplicate, unknown, inconsistent or failed entries."""
    if not isinstance(entries, list):
        return ["gate evidence is not a list of criteria"]
    seen = Counter(e.get("criterion") if isinstance(e, dict) else None for e in entries)
    problems = [f"{c} is missing" for c in CRITERIA if seen[c] == 0]
    problems += [f"{c} appears {n} times" for c, n in seen.items() if c in CRITERIA and n > 1]
    problems += [f"unknown criterion {c!r}" for c in seen if c not in CRITERIA]
    if problems:
        return problems
    results = {}
    for entry in entries:
        criterion = entry["criterion"]
        if entry.get("dataset") != dataset:
            problems.append(f"{criterion} was measured on another dataset")
            continue
        try:
            value, passed, _ = _evaluate(criterion, entry.get("counts"))
        except (_Invalid, KeyError, TypeError, AttributeError) as error:
            problems.append(f"{criterion} evidence is invalid ({error})")
            continue
        if not _same(entry.get("value"), value) or entry.get("passed") is not passed:
            problems.append(f"{criterion} stored result does not match its counts")
        elif not passed:
            problems.append(f"{criterion} failed")
        results[criterion] = entry["counts"]
    if not problems:
        # The same rows underlie every criterion.
        e1, e2, e5, e6 = (results[c] for c in ("E1", "E2", "E5", "E6"))
        if e1["incidents"] != e2["incidents"]["overall"] or \
                e1["incidents"] - e1["detected"] != e2["missed"]["overall"]:
            problems.append("E1 and E2 disagree on the incidents")
        for c in CATEGORIES:
            if e5["per_class"][c]["support"] != e6["pipeline"][c]["tp"] + e6["pipeline"][c]["fn"]:
                problems.append("E5 and E6 disagree on class support")
                break
    return problems


def evaluate_development(counts: dict) -> tuple[dict, bool]:
    """Development gate (stop condition S1) on DEV out-of-fold predictions."""
    recall = _ratio(counts["detected"], counts["incidents"])
    dismissal = _ratio(counts["dismissed"], counts["non_incidents"])
    coverage = _ratio(counts["covered"], counts["labelled"])
    accuracy = _ratio(counts["correct"], counts["outputs"]) if counts["outputs"] else 0.0
    values = {"recall": recall, "dismissal": dismissal, "coverage": coverage,
              "selective_accuracy": accuracy}
    passed = (recall >= TARGET_INCIDENT_RECALL and dismissal >= MIN_DISMISSAL_RATE
              and coverage >= MIN_CATEGORY_COVERAGE and accuracy >= TARGET_SELECTIVE_ACCURACY)
    return values, passed


def validate_development(record) -> list[str]:
    try:
        values, passed = evaluate_development(record["counts"])
    except (_Invalid, KeyError, TypeError) as error:
        return [f"development gate evidence is invalid ({error})"]
    if not _same(record.get("values"), values) or record.get("passed") is not passed:
        return ["development gate stored result does not match its counts"]
    return [] if passed else ["development gate failed"]


def validate_thresholds(values) -> list[str]:
    """Finite, within [0, 1] and correctly ordered."""
    names = ("t_low", "t_override", "category_score", "category_margin", "conflict_score",
             "conflict_margin")
    if not isinstance(values, dict) or set(values) != set(names):
        return ["thresholds are missing or have unknown fields"]
    problems = []
    for name in names:
        value = values[name]
        if not isinstance(value, (int, float)) or isinstance(value, bool) \
                or not math.isfinite(value) or not 0.0 <= value <= 1.0:
            problems.append(f"threshold {name} is not a number in [0, 1]")
    if problems:
        return problems
    if values["t_override"] > values["t_low"]:
        problems.append("t_override is above t_low")
    if values["conflict_score"] < values["category_score"]:
        problems.append("conflict_score is below category_score")
    if values["conflict_margin"] < values["category_margin"]:
        problems.append("conflict_margin is below category_margin")
    return problems
