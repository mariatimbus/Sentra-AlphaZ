"""Compare one new report with candidate reports, pair by pair.

Advisory only. Every result needs human review, every report stays visible, and
no grouping is inferred: A~B and B~C say nothing about A~C. Weights, windows
and thresholds are provisional, and a score is not a probability.
"""
from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
from datetime import datetime, timedelta

from sentra_ai.dedup import text as lexical
from sentra_ai.schemas import Incident, Message

ENGINE_VERSION = "dedup-3"  # dedup-1 is the only evaluated version
CATEGORIES = ("medical", "security", "fire_safety", "crowd", "infrastructure", "logistics",
              "other")
STATUSES = ("reported", "reviewed", "assigned", "acknowledged", "in_progress", "escalated",
            "resolved", "cancelled")
CLOSED = ("resolved", "cancelled")
PRIORITIES = ("low", "normal", "urgent", "critical")
OUTCOMES = ("POSSIBLE_DUPLICATE", "POSSIBLE_UPDATE", "INSUFFICIENT_EVIDENCE", "NO_MATCH")


@dataclass(frozen=True)
class Report:
    """`text` is the original message, never rewritten. Unknown stays None."""
    report_id: str
    event_id: str
    text: str
    reported_at: datetime
    category: str | None = None
    category_confirmed: bool = False  # False: inferred or merely claimed
    location: str | None = None  # a place as reported, besides what the text says
    zone_id: str | None = None
    status: str | None = None
    priority: str | None = None
    reporter_id: str | None = None
    incident_id: str | None = None  # an association already confirmed by M2
    references: tuple[str, ...] = ()  # incident or report ids the reporter cites

    def __post_init__(self):
        for value in (self.report_id, self.event_id, self.text):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("report id, event id and text are required")
        if len(self.text) > 4000:
            raise ValueError("report text is too long")
        if not isinstance(self.reported_at, datetime) or self.reported_at.utcoffset() is None:
            raise ValueError("reported_at must be timezone-aware")
        for value, allowed in ((self.category, CATEGORIES), (self.status, STATUSES),
                               (self.priority, PRIORITIES)):
            if value is not None and value not in allowed:
                raise ValueError(f"unknown value {value!r}")
        if not isinstance(self.references, tuple):
            raise ValueError("references must be a tuple")


def report_from_message(message: Message) -> Report:
    return Report(message.id, message.event_id, message.body,
                  datetime.fromisoformat(message.created_at), priority=message.priority,
                  reporter_id=message.sender_id)


def report_from_incident(incident: Incident) -> Report:
    """An incident record is M2's confirmed data, including its category."""
    return Report(incident.id, incident.event_id, incident.description,
                  datetime.fromisoformat(incident.created_at), category=incident.category,
                  category_confirmed=True, zone_id=incident.location.zone_id,
                  status=incident.status, priority=incident.priority,
                  reporter_id=incident.reporter_id, incident_id=incident.id)


@dataclass(frozen=True)
class Policy:
    """approach: "exact", "text" or "contextual" (the first two are baselines)."""
    approach: str = "contextual"
    threshold: float = 0.65  # the value selected on development pairs
    duplicate_window: timedelta = timedelta(minutes=15)
    update_window: timedelta = timedelta(minutes=60)
    clock_tolerance: timedelta = timedelta(seconds=60)
    weight_text: float = 0.4
    weight_concept: float = 0.3
    weight_place: float = 0.2
    weight_time: float = 0.1
    same_incident_text: float = 0.5  # text support when no concept is shared

    def __post_init__(self):
        if self.approach not in ("exact", "text", "contextual"):
            raise ValueError("unknown approach")
        weights = (self.weight_text, self.weight_concept, self.weight_place, self.weight_time)
        if not 0 <= self.threshold <= 1 or any(w < 0 for w in weights) or sum(weights) > 1.000001:
            raise ValueError("invalid threshold or weights")
        if not timedelta(0) < self.duplicate_window <= self.update_window:
            raise ValueError("invalid windows")


@dataclass(frozen=True)
class Assessment:
    candidate_id: str
    outcome: str
    score: float | None  # None when no score was needed or possible
    text_similarity: float
    minutes_apart: float
    evidence: tuple[str, ...]
    contradictions: tuple[str, ...]
    missing: tuple[str, ...]
    explanation: str
    transport_replay: bool = False
    critical: bool = False
    human_review_required: bool = True
    keep_both_visible: bool = True


@dataclass(frozen=True)
class Result:
    report_id: str
    assessments: tuple[Assessment, ...]
    excluded: tuple[tuple[str, str], ...]  # (candidate id, reason); reports are untouched
    engine_version: str = ENGINE_VERSION
    time_checked: bool = False  # False: no as_of, so future timestamps were not checked
    conflicts: tuple[tuple[Report, ...], ...] = ()  # the untouched conflicting records


def _is_critical(report: Report, evidence: lexical.TextEvidence) -> bool:
    return report.priority == "critical" or bool(
        evidence.concepts & {"fire", "gas", "weapon", "cardiac"}) or \
        "breathing" in evidence.concepts


def _evidence(report: Report) -> lexical.TextEvidence:
    full = report.text if report.location is None else f"{report.text}. {report.location}"
    found = lexical.analyse(report.text)
    return found if report.location is None else lexical.TextEvidence(
        **{**found.__dict__, "places": lexical.places(full)})


def _contradictions(new, old, a, b) -> tuple[list[str], list[str], str]:
    """(hard, soft, place relation). Hard ones rule a match out."""
    hard, soft = [], []
    relation = lexical.place_relation(a.places, b.places)
    if new.zone_id and old.zone_id:
        if new.zone_id != old.zone_id:
            relation = "conflict"
        elif relation == "unknown":
            relation = "match"
    if relation == "conflict":
        hard.append(f"different places: {sorted(a.places) or new.zone_id} and "
                    f"{sorted(b.places) or old.zone_id}")
    domains_a = {lexical.DOMAINS[c] for c in a.concepts}
    domains_b = {lexical.DOMAINS[c] for c in b.concepts}
    if domains_a and domains_b and not domains_a & domains_b:
        hard.append(f"different kinds of event: {sorted(a.concepts)} and {sorted(b.concepts)}")
    elif a.concepts and b.concepts and not a.concepts & b.concepts:
        soft.append(f"different signs described: {sorted(a.concepts)} and {sorted(b.concepts)}")
    for name, left, right in (("number of people", a.counts, b.counts),
                              ("gender", a.genders, b.genders), ("age group", a.ages, b.ages),
                              ("clothing colour", a.colours, b.colours)):
        if left and right and not left & right:
            soft.append(f"different {name}: {sorted(left)} and {sorted(right)}")
    if a.another or b.another:
        soft.append("one report mentions another or a second case")
    if new.category and old.category and new.category != old.category:
        if new.category_confirmed and old.category_confirmed:
            soft.append(f"confirmed categories differ: {new.category} and {old.category}")
    return hard, soft, relation


def _assess(new: Report, old: Report, a, b, minutes: float, policy: Policy) -> Assessment:
    text_similarity = lexical.similarity(a, b)
    identical = lexical.normalized_text(a.folded) == lexical.normalized_text(b.folded)
    critical = _is_critical(new, a) or _is_critical(old, b)

    def result(outcome, score, evidence=(), contradictions=(), missing=(), why="",
               replay=False):
        note = " Critical content: keep every report individually visible." if critical else ""
        return Assessment(old.report_id, outcome, score, text_similarity, minutes,
                          tuple(evidence), tuple(contradictions), tuple(missing),
                          why + note + " Advisory only; a person must confirm.", replay,
                          critical)

    if new.report_id.lower() == old.report_id.lower():
        if _identity(new) == _identity(old):  # every field, status and place included
            return result("POSSIBLE_DUPLICATE", 1.0, ("same report id and content",),
                          why="Transport replay of one report.", replay=True)

    if policy.approach == "exact":
        matched = identical and abs(minutes) <= policy.duplicate_window.total_seconds() / 60
        return result("POSSIBLE_DUPLICATE" if matched else "NO_MATCH", float(identical),
                      why="Exact normalized text baseline.")
    if policy.approach == "text":
        matched = text_similarity >= policy.threshold and \
            abs(minutes) <= policy.duplicate_window.total_seconds() / 60
        return result("POSSIBLE_DUPLICATE" if matched else "NO_MATCH", text_similarity,
                      why="Text similarity baseline.")

    hard, soft, relation = _contradictions(new, old, a, b)
    shared = a.concepts & b.concepts
    referenced = bool(
        {old.report_id, old.incident_id} - {None} & set(new.references)
        or {new.report_id, new.incident_id} - {None} & set(old.references)
        or (new.incident_id and new.incident_id == old.incident_id))
    resend = bool(new.reporter_id and new.reporter_id == old.reporter_id
                  and text_similarity >= 0.9 and abs(minutes) <= 2)
    union = a.concepts | b.concepts
    window = policy.update_window.total_seconds() / 60
    score = min(1.0, policy.weight_text * text_similarity
                + policy.weight_concept * (len(shared) / len(union) if union else 0.0)
                + policy.weight_place * (relation == "match")
                + policy.weight_time * max(0.0, 1 - abs(minutes) / window))

    evidence, missing = [f"text similarity {text_similarity:.2f}",
                         f"{abs(minutes):.0f} minutes apart"], []
    if shared:
        evidence.append(f"both describe {sorted(shared)}")
    else:
        missing.append("no shared sign of what happened")
    if relation == "match":
        evidence.append("compatible place")
    elif relation == "unknown":
        missing.append("place unknown or not comparable")
    if referenced:
        evidence.append("explicit reference between the reports")
    if resend:
        evidence.append("same sender repeating a near-identical message")

    # Reports that disagree about how the incident is going are not redundant.
    later, earlier = (a, b) if minutes >= 0 else (b, a)
    changed = (a.changes ^ b.changes) or (a.negated ^ b.negated)
    anchored = referenced or resend or (relation == "match" and (
        bool(shared) or text_similarity >= policy.same_incident_text))

    if hard:
        if referenced:
            return result("INSUFFICIENT_EVIDENCE", score, evidence, hard + soft, missing,
                          "The reports cite each other but contradict each other.")
        return result("NO_MATCH", score, evidence, hard + soft, missing,
                      f"Ruled out: {hard[0]}.")
    if not changed and "unconfirmed" in a.changes | b.changes:
        soft.append("a state is only asked about or conditional")
    if changed:
        label = ", ".join(sorted(a.changes ^ b.changes)) or "negation"
        evidence.append(f"reports differ on the state of the incident: {label}")
        if "unconfirmed" in later.changes | earlier.changes:
            soft.append("a state is only asked about or conditional")
        elif earlier.changes & {"resolved", "recovered", "cancelled"} and not later.changes:
            soft.append("the earlier report says it had ended or improved; this may be new")
        if anchored and not soft:
            return result("POSSIBLE_UPDATE", score, evidence, soft, missing,
                          "Looks like the same incident with a different state; do not treat "
                          "it as redundant.")
        return result("INSUFFICIENT_EVIDENCE", score, evidence, soft, missing,
                      "A change of state is described but the link is not established.")
    if old.status in CLOSED:
        return result("INSUFFICIENT_EVIDENCE", score, evidence,
                      [*soft, f"candidate incident is {old.status}"], missing,
                      "A new report after closure may be a recurrence.")
    if soft:
        return result("INSUFFICIENT_EVIDENCE" if anchored or score >= policy.threshold
                      else "NO_MATCH", score, evidence, soft, missing,
                      f"Not suggested because of: {soft[0]}.")
    within = abs(minutes) <= policy.duplicate_window.total_seconds() / 60
    if within and anchored and (score >= policy.threshold or referenced or resend):
        return result("POSSIBLE_DUPLICATE", score, evidence, (), missing,
                      "May report the same incident.")
    if score >= policy.threshold - 0.2 or anchored:
        return result("INSUFFICIENT_EVIDENCE", score, evidence, (), missing,
                      "Similar, but not enough to say it is the same incident.")
    return result("NO_MATCH", score, evidence, (), missing, "Little in common.")


def _identity(report: Report) -> Report:
    return replace(report, report_id=report.report_id.lower(),
                   event_id=report.event_id.lower())


def _conflict(new: Report, records: list[Report], a, policy: Policy) -> Assessment:
    """One identifier, records that disagree: no record is preferred."""
    def apart(record):
        return (new.reported_at - record.reported_at).total_seconds() / 60

    nearest = min(records, key=lambda r: (abs(apart(r)), repr(r)))
    differing = sorted({
        field.name for record in records for field in fields(Report)
        if getattr(_identity(record), field.name) != getattr(_identity(records[0]), field.name)})
    if not differing:  # the records agree with each other but not with the new report
        differing = sorted(
            field.name for field in fields(Report)
            if getattr(_identity(new), field.name) != getattr(_identity(records[0]), field.name))
    evidence = _evidence(nearest)
    critical = _is_critical(new, a) or any(_is_critical(r, _evidence(r)) for r in records)
    note = " Critical content: keep every report individually visible." if critical else ""
    return Assessment(
        _identity(nearest).report_id, "INSUFFICIENT_EVIDENCE", None,
        lexical.similarity(a, evidence), apart(nearest), (),
        (f"conflicting records for one report id; they differ in: {', '.join(differing)}",),
        (), "Conflicting identifiers; check the source." + note
        + " Advisory only; a person must confirm.", False, critical)


def assess(new: Report, candidates: Iterable[Report], policy: Policy = Policy(),
           as_of: datetime | None = None) -> Result:
    """Assess every candidate identifier on its own. Other events and reports
    outside the update window are listed in `excluded` and never compared.

    Callers judging current conditions must pass a timezone-aware `as_of`.
    Without it (replays and research only) timestamps are not checked against
    any clock and `Result.time_checked` is False. Identical records collapse;
    records that share an id but differ give one conflict result and are kept in
    `Result.conflicts`. The order of `candidates` never matters."""
    if as_of is not None and as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    limit = None if as_of is None else as_of + policy.clock_tolerance
    if limit and new.reported_at > limit:
        raise ValueError("the new report is timestamped in the future")
    evidence = _evidence(new)
    assessments, excluded, conflicts, groups = [], [], [], {}
    for old in sorted(candidates, key=repr):
        if old.event_id.lower() != new.event_id.lower():
            excluded.append((old.report_id.lower(), "different event"))
            continue
        records = groups.setdefault(old.report_id.lower(), [])
        if any(_identity(old) == _identity(r) for r in records):
            excluded.append((old.report_id.lower(), "listed twice in the candidates"))
        else:
            records.append(old)

    window = policy.update_window.total_seconds() / 60
    for identifier, records in sorted(groups.items()):
        def reason(old):
            if limit and old.reported_at > limit:
                return "timestamp is in the future"
            minutes = (new.reported_at - old.reported_at).total_seconds() / 60
            if abs(minutes) > window and identifier != new.report_id.lower():
                return "outside the time window"
            return None

        reasons = [reason(old) for old in records]
        replay_conflict = identifier == new.report_id.lower() and \
            any(_identity(new) != _identity(r) for r in records)
        if len(records) > 1:
            conflicts.append(tuple(records))
        if all(reasons):
            excluded.extend((identifier, why) for why in reasons)
        elif len(records) > 1 or replay_conflict:
            if len(records) == 1:
                conflicts.append(tuple(records))
            assessments.append(_conflict(new, records, evidence, policy))
        else:
            old = records[0]
            minutes = (new.reported_at - old.reported_at).total_seconds() / 60
            assessments.append(_assess(new, old, evidence, _evidence(old), minutes, policy))
    assessments.sort(key=lambda r: (OUTCOMES.index(r.outcome), -(r.score or 0.0),
                                    r.candidate_id))
    return Result(new.report_id, tuple(assessments), tuple(sorted(excluded)),
                  time_checked=as_of is not None, conflicts=tuple(conflicts))
