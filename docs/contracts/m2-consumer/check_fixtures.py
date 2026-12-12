"""Reference classifier and fixture checker for the edge backend's use of the AI service.

This is a specification you can execute, not production code and not a client: it states, in about
two hundred lines, how an answer from the AI service must be validated and classified, and it proves
that every fixture in ./fixtures agrees. A consumer in another language implements the same
decisions and is accepted when it produces the `expected` object of every fixture.

    python check_fixtures.py [--spec path/to/ai.openapi.yaml]

Requires jsonschema (already pinned in scripts/requirements.txt).
"""
import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

HERE = Path(__file__).resolve().parent
DEFAULT_SPEC = HERE.parents[2] / "shared" / "api" / "ai.openapi.yaml"
FIXTURES = HERE / "fixtures"
CASE_FILES = ("analyze-cases.json", "dispatch-cases.json", "failure-cases.json")
RETRYABLE_STATUSES = {408, 500, 502, 503, 504}
PERMANENT_REASON = {400: "request_rejected", 401: "unauthorized", 403: "forbidden_event", 404: "unknown_route",
                    405: "unknown_route", 413: "payload_limit"}
DISTANCE = re.compile(r"^GEOMETRIC_DISTANCE_ORDER: approximately ([0-9]+(?:\.[0-9]+)?) m\b")


class Validator:
    def __init__(self, spec):
        registry = Registry().with_resources(
            [("urn:ai-spec", Resource.from_contents(spec, default_specification=DRAFT202012))])
        self._check = {name: Draft202012Validator({"$ref": f"urn:ai-spec#/components/schemas/{name}"},
                                                  registry=registry, format_checker=FormatChecker())
                       for name in ("ai-analysis", "Dispatch")}

    def errors(self, name, body):
        return [error.message for error in self._check[name].iter_errors(body)]


def outcome(classification, reason, operation, *, use=False, fallback="none", retry="none", visible="none"):
    source = None
    if operation == "dispatch":
        source = "fallback_rules" if fallback == "same_policy" else "ai"
    return {"classification": classification, "reason": reason, "use_ai_result": use, "fallback": fallback,
            "retry": retry, "visible": visible, "source_label": source}


def failure(classification, reason, operation, retry, visible):
    """Anything that is not a usable answer: dispatch falls back, analysis is simply absent."""
    return outcome(classification, reason, operation, fallback="same_policy" if operation == "dispatch" else "none",
                   retry=retry, visible=visible)


def validate_answer(operation, context, body, validator):
    """Return None for a usable answer, otherwise the reason it must be rejected."""
    if not isinstance(body, dict):
        return "invalid_json"
    if validator.errors("ai-analysis" if operation == "analyze" else "Dispatch", body):
        return "schema"
    if body["requires_human_review"] is not True:
        return "schema"
    if body["event_id"] != context["event_id"]:
        return "identity"
    if operation == "analyze":
        return None if body["source_message_id"] == context["message_id"] else "identity"
    if body["incident_id"] != context["incident_id"]:
        return "identity"
    submitted = context["submitted_staff_ids"]
    listed = [c["staff_id"] for c in body["candidates"]] + [e["staff_id"] for e in body["excluded"]]
    if len(set(listed)) != len(listed) or not set(listed) <= set(submitted) or set(listed) != set(submitted):
        return "roster"
    if [c["rank"] for c in body["candidates"]] != list(range(1, len(body["candidates"]) + 1)):
        return "ranking"
    return None


def classify(operation, context, upstream, validator):
    if upstream["kind"] == "network":
        return failure("ai_unavailable", "transport_failure", operation, "backoff", "degraded")
    status, headers = upstream["status"], {k.lower(): v for k, v in upstream.get("headers", {}).items()}
    if status == 200:
        media_type = headers.get("content-type", "").partition(";")[0].strip().lower()
        if media_type != "application/json" or "body" not in upstream:
            return failure("ai_invalid_response", "invalid_json", operation, "none", "contract_violation")
        reason = validate_answer(operation, context, upstream["body"], validator)
        if reason:
            return failure("ai_invalid_response", reason, operation, "none", "contract_violation")
        body = upstream["body"]
        if operation == "dispatch" and not body["candidates"]:
            return outcome("ai_valid_empty", "valid_empty", operation, use=True)
        if operation == "analyze" and body["is_incident"] is False:
            return outcome("ai_valid_empty", "valid_negative", operation, use=True)
        return outcome("ai_success", "ok", operation, use=True)
    if status in RETRYABLE_STATUSES:
        return failure("ai_unavailable", "retryable_status", operation, "backoff", "degraded")
    if 400 <= status < 500:
        return failure("ai_misconfigured", PERMANENT_REASON.get(status, "unexpected_status"), operation,
                       "none_until_changed", "misconfigured")
    if status >= 500:
        return failure("ai_unavailable", "retryable_status", operation, "backoff", "degraded")
    return failure("ai_invalid_response", "unexpected_status", operation, "none", "contract_violation")


def display_distance_m(candidate):
    """A distance may be shown only when the service itself computed one."""
    for reason in candidate["reasons"]:
        match = DISTANCE.match(reason)
        if match:
            return float(match.group(1))
    return None


def reconcile(context, body):
    """Everyone the caller knew about, exactly once: caller exclusions first, then the service's."""
    merged = {entry["staff_id"]: {"source": "caller", "reasons": [entry["reason"]]} for entry in context["caller_excluded"]}
    for entry in body["excluded"]:
        merged[entry["staff_id"]] = {"source": "service", "reasons": entry["reasons"]}
    ranked = [candidate["staff_id"] for candidate in body["candidates"]]
    return {"ranked": ranked, "excluded": merged}


def check_policy_cases():
    """The same-policy fallback fixtures must be internally consistent."""
    path = HERE / "policy" / "fallback-policy-cases.json"
    problems = []
    for case in json.loads(path.read_text(encoding="utf-8"))["cases"]:
        everyone = sorted(member["id"] for member in case["roster"])
        eligible, excluded = case["expected_eligible_ids"], case["expected_excluded_ids"]
        if sorted(eligible + excluded) != everyone or set(eligible) & set(excluded):
            problems.append(f"{case['id']}: eligible and excluded do not partition the roster")
        if case["incident"]["status"] in ("resolved", "cancelled") and eligible:
            problems.append(f"{case['id']}: a closed incident has eligible people")
        if case["incident"]["category"] != "medical" and eligible:
            problems.append(f"{case['id']}: an unsupported category has eligible people")
    return problems


def load_cases():
    return [
        case
        for name in CASE_FILES
        for case in json.loads((FIXTURES / name).read_text(encoding="utf-8"))["cases"]
    ]


def check(cases, validator):
    problems = []
    for case in cases:
        actual = classify(case["operation"], case["context"], case["upstream"], validator)
        for key, expected in case["expected"].items():
            if actual.get(key) != expected:
                problems.append(f"{case['id']}: {key} expected {expected!r}, reference gives {actual.get(key)!r}")
        if "display_distance_m" in case:
            shown = [display_distance_m(c) for c in case["upstream"]["body"]["candidates"]]
            if shown != case["display_distance_m"]:
                problems.append(f"{case['id']}: displayed distances {shown}")
        if "reconciled" in case:
            merged = reconcile(case["context"], case["upstream"]["body"])
            summary = {"ranked": merged["ranked"], "excluded": {k: v["source"] for k, v in merged["excluded"].items()}}
            if summary != case["reconciled"]:
                problems.append(f"{case['id']}: reconciliation {summary}")
    return problems


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", default=str(DEFAULT_SPEC))
    args = parser.parse_args()
    validator = Validator(json.loads(Path(args.spec).read_text(encoding="utf-8")))
    cases = load_cases()
    problems = check(cases, validator) + check_policy_cases()
    for problem in problems:
        print("FAIL", problem)
    print(f"{len(cases)} fixture cases, {len(problems)} disagreements")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
