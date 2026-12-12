"""Internal, deterministic operational briefing from a validated event snapshot."""
import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import AwareDatetime, Field, SkipValidation, ValidationError, model_validator

from sentra_ai.schemas import (
    Category, Contract, Incident, IncidentStatus, Message, Priority, Staff, StaffStatus, Text, Uuid,
)

CLOSED = ("resolved", "cancelled")
CROWD_MAX_AGE = timedelta(minutes=5)
FORECAST_MAX_AGE = timedelta(seconds=90)
ATTENTION_ORDER = (
    "critical_incident", "unassigned_urgent", "observed_over_capacity",
    "crowd_data_gap", "synthetic_over_capacity", "experimental_prediction", "unconfirmed_suggestion",
)
Count = Annotated[int, Field(ge=0)]


def _identity(value):
    """Canonicalize contract-shaped UUIDs, leaving opaque identifiers unchanged."""
    if isinstance(value, str) and len(value) == 36:
        try:
            canonical = str(UUID(value))
        except ValueError:
            return value
        if canonical == value.lower():
            return canonical
    return value


class CrowdCount(Contract):
    event_id: Uuid
    zone_id: Text
    observed_at: AwareDatetime
    people_count: Count | None
    capacity: Annotated[int, Field(gt=0)] | None
    source: Literal["synthetic", "staff_observation", "access_counter", "authorized_sensor"]


class PredictiveEvidence(Contract):
    event_id: Uuid
    zone_id: Text
    kind: Literal["forecast", "risk"]
    method: Text
    observed_at: AwareDatetime
    issued_at: AwareDatetime
    target_at: AwareDatetime
    horizon_minutes: Literal[5, 10, 15]
    state: Literal["PREDICTED_EXCEEDANCE", "ELEVATED_ATTENTION", "NO_SIGNAL", "UNKNOWN"]
    simulation: bool

    @model_validator(mode="after")
    def check_timing(self):
        try:
            observed = self.observed_at.astimezone(timezone.utc)
            issued = self.issued_at.astimezone(timezone.utc)
            target = self.target_at.astimezone(timezone.utc)
            expected = observed + timedelta(minutes=self.horizon_minutes)
        except OverflowError as error:
            raise ValueError("prediction timestamp or horizon is outside the UTC datetime range") from error
        if issued < observed or target != expected:
            raise ValueError("prediction timing must use the original observation and horizon")
        return self


class DedupSuggestion(Contract):
    event_id: Uuid
    report_id: Text
    candidate_id: Text
    outcome: Literal["POSSIBLE_DUPLICATE", "POSSIBLE_UPDATE"]

    @model_validator(mode="after")
    def check_pair(self):
        if (not self.report_id.strip() or not self.candidate_id.strip()
                or _identity(self.report_id) == _identity(self.candidate_id)):
            raise ValueError("a suggestion needs two distinct non-empty identifiers")
        return self


class OperationalSnapshot(Contract):
    event_id: Uuid
    incidents: list[Incident]
    # Optional evidence is validated per record at summarize(), even if a section is malformed.
    staff: SkipValidation[list[Staff] | None] = None
    messages: SkipValidation[list[Message] | None] = None
    crowd: SkipValidation[list[CrowdCount] | None] = None
    predictions: SkipValidation[list[PredictiveEvidence] | None] = None
    suggestions: SkipValidation[list[DedupSuggestion] | None] = None


@dataclass(frozen=True)
class SectionDiagnostic:
    code: str
    identifiers: tuple[str, ...]
    detail: str
    evidence: tuple[object, ...]


@dataclass(frozen=True)
class SectionStatus:
    state: Literal["complete", "partial", "conflicting", "unavailable"]
    diagnostics: tuple[SectionDiagnostic, ...] = ()


@dataclass(frozen=True)
class CrowdCondition:
    observation: CrowdCount
    quality: Literal["known", "stale", "unknown"]
    age_seconds: float
    last_count_over_capacity: bool | None
    within_predictive_age: bool


@dataclass(frozen=True)
class PredictionCondition:
    evidence: PredictiveEvidence
    quality: Literal["known", "stale", "unknown", "superseded"]


@dataclass(frozen=True)
class AttentionItem:
    kind: str
    evidence_ids: tuple[str, ...]
    unassigned: bool | None = None


@dataclass(frozen=True)
class OperationalSummary:
    event_id: str
    as_of: datetime
    statistics: dict
    incidents: tuple[Incident, ...]
    staff: tuple[Staff, ...] | None
    reported_messages: tuple[Message, ...] | None
    crowd_conditions: tuple[CrowdCondition, ...] | None
    experimental_predictions: tuple[PredictionCondition, ...] | None
    unconfirmed_suggestions: tuple[DedupSuggestion, ...] | None
    attention: tuple[AttentionItem, ...]
    omitted_attention: int
    all_attention: tuple[AttentionItem, ...]
    sections: dict[str, SectionStatus]


def _canonical(row):
    """Compare supported UUID fields by identity, not display casing."""
    data = row.model_dump()
    for fields in (data, data.get("location")):
        if isinstance(fields, dict):
            for name in ("id", "event_id", "zone_id", "reporter_id", "assignee_id", "source_message_id",
                         "sender_id", "channel_id", "recipient_id", "report_id", "candidate_id"):
                if name in fields:
                    fields[name] = _identity(fields[name])
    return type(row).model_validate(data)


def _unique(rows, event_id, key):
    if rows is None:
        return None
    indexed = {}
    for row in rows:
        row = _canonical(row)
        if row.event_id.lower() != event_id:
            raise ValueError("snapshot contains a record from a different event")
        identity = key(row)
        if identity in indexed and indexed[identity] != row:
            raise ValueError(f"conflicting records for {identity!r}")
        indexed[identity] = row
    return tuple(indexed[k] for k in sorted(indexed))


def _not_future(value, as_of):
    at = datetime.fromisoformat(value) if isinstance(value, str) else value
    if at.astimezone(timezone.utc) > as_of:
        raise ValueError("snapshot contains a future observation or record timestamp")


def _raw(row):
    return row.model_dump(warnings=False) if isinstance(row, Contract) else row


def _ambiguous_id_groups(values):
    folded = {}
    for value in values:
        if isinstance(value, str):
            value = _identity(value)
            folded.setdefault(value.casefold(), set()).add(value)
    return [tuple(sorted(ids)) for ids in folded.values() if len(ids) > 1]


def _optional(rows, event, model, key, check, *, scope=None, identifiers=(), aliases=()):
    if rows is None:
        return None, SectionStatus("unavailable")
    if not isinstance(rows, (list, tuple)):
        issue = SectionDiagnostic("invalid_collection", (), "expected a record list", ())
        return (), SectionStatus("partial", (issue,))
    accepted, diagnostics, blocked = {}, [], set()
    for row in rows:
        raw = _raw(row)
        fields = raw if isinstance(raw, dict) else {}
        owner = _identity(fields.get("event_id"))
        if isinstance(owner, str) and owner != event:
            try:
                foreign = str(UUID(owner)) != event
            except ValueError:
                foreign = False
            if foreign:
                raise ValueError("snapshot contains a record from a different event")
        ref = _identity(fields.get(scope)) if scope else None
        try:
            item = _canonical(model.model_validate(raw))
            try:
                check(item)
            except OverflowError as overflow:
                # An aware instant near the datetime limits cannot be shifted to UTC.
                raise ValueError(
                    "record timestamp is outside the representable UTC datetime range") from overflow
        except ValueError as error:
            # A malformed prediction cannot contribute evidence. Independently
            # valid forecasts for the zone can still be displayed as partial.
            if model is not PredictiveEvidence and isinstance(ref, str) and owner == event:
                blocked.add(ref)
            detail = (", ".join(f"{'.'.join(map(str, e['loc'])) or 'record'}: {e['msg']}"
                                for e in error.errors(include_input=False))
                      if isinstance(error, ValidationError) else str(error))
            diagnostics.append(SectionDiagnostic(
                "invalid_record", (ref,) if isinstance(ref, str) else (), detail,
                (deepcopy(raw),) if owner == event else ()))
            continue
        accepted.setdefault(key(item), []).append(item)

    kept = []
    for identity, group in sorted(accepted.items()):
        if any(item != group[0] for item in group[1:]):
            ids = identity if isinstance(identity, tuple) else (identity,)
            diagnostics.append(SectionDiagnostic("conflict", tuple(str(v) for v in ids),
                                                 "contradictory records", tuple(sorted(group, key=repr))))
            if scope:
                blocked.add(getattr(group[0], scope))
        else:
            kept.append(group[0])

    if model is CrowdCount:
        by_zone = {}
        for item in kept:
            by_zone.setdefault(item.zone_id, []).append(item)
        for zone, history in by_zone.items():
            if len({r.source == "synthetic" for r in history}) > 1:
                blocked.add(zone)
                diagnostics.append(SectionDiagnostic("conflict", (zone,),
                    "synthetic and observed crowd histories overlap", tuple(history)))

    if identifiers:
        own = {getattr(item, name) for item in kept for name in identifiers}
        for variants in _ambiguous_id_groups([*own, *aliases]):
            affected = tuple(item for item in kept if any(
                getattr(item, name) in variants for name in identifiers))
            if affected:
                blocked.update(variants)
                diagnostics.append(SectionDiagnostic(
                    "ambiguous_identifier", variants, "opaque identifiers differ only by case", affected))

    def blocked_item(item):
        names = identifiers or ((scope,) if scope else ())
        return any(getattr(item, name) in blocked for name in names)

    if scope and blocked:
        related = tuple(item for item in kept if getattr(item, scope) in blocked)
        if related:
            diagnostics.append(SectionDiagnostic(
                "quarantined_scope", tuple(sorted({getattr(item, scope) for item in related})),
                "related records withheld from totals", related))
    state = "conflicting" if any(d.code in {"conflict", "ambiguous_identifier"} for d in diagnostics) else (
        "partial" if diagnostics else "complete")
    ordered = tuple(sorted(diagnostics, key=lambda d: (d.code, d.identifiers, d.detail, repr(d.evidence))))
    return tuple(sorted((i for i in kept if not blocked_item(i)), key=key)), SectionStatus(state, ordered)


def _breakdown(rows, field, vocabulary):
    counts = dict.fromkeys(get_args(vocabulary), 0)
    for row in rows:
        counts[getattr(row, field)] += 1
    return counts


def _crowd_conditions(rows, as_of):
    if rows is None:
        return None
    latest = {}
    for row in rows:
        latest[row.zone_id] = row
    conditions = []
    for row in latest.values():
        age = as_of - row.observed_at.astimezone(timezone.utc)
        has_values = row.people_count is not None and row.capacity is not None
        quality = "stale" if age > CROWD_MAX_AGE else "known" if has_values else "unknown"
        over = row.people_count > row.capacity if has_values else None
        conditions.append(CrowdCondition(row, quality, age.total_seconds(), over, age <= FORECAST_MAX_AGE))
    return tuple(conditions)


def _prediction_conditions(rows, as_of):
    if rows is None:
        return None
    latest = {}
    for row in rows:
        series = (row.zone_id, row.kind, row.method, row.horizon_minutes, row.simulation)
        issued = row.issued_at.astimezone(timezone.utc)
        latest[series] = max(issued, latest.get(series, issued))
    conditions = []
    for row in rows:
        series = (row.zone_id, row.kind, row.method, row.horizon_minutes, row.simulation)
        expired = (row.target_at <= as_of
                   or as_of - row.observed_at.astimezone(timezone.utc) > FORECAST_MAX_AGE)
        if row.issued_at.astimezone(timezone.utc) < latest[series]:
            quality = "superseded"
        else:
            quality = "stale" if expired else "unknown" if row.state == "UNKNOWN" else "known"
        conditions.append(PredictionCondition(row, quality))
    return tuple(conditions)


def _check_crowd(row, as_of):
    _not_future(row.observed_at, as_of)
    if not row.zone_id.strip():
        raise ValueError("crowd zone identifier must be non-empty")


def _check_prediction(row, as_of):
    _not_future(row.issued_at, as_of)
    if not row.zone_id.strip() or not row.method.strip():
        raise ValueError("prediction zone and method must be non-empty")


def _zone_ids(rows, event):
    for row in rows if isinstance(rows, (list, tuple)) else ():
        raw = _raw(row)
        if isinstance(raw, dict) and _identity(raw.get("event_id")) == event:
            yield raw.get("zone_id")


def summarize(
    snapshot: OperationalSnapshot, as_of: datetime, *, attention_limit: int = 12,
) -> OperationalSummary:
    """Summarize one event. None means unavailable for optional collections."""
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("as_of must be an explicit timezone-aware timestamp")
    if type(attention_limit) is not int or attention_limit < 0:
        raise ValueError("attention_limit must be a non-negative integer")
    as_of = as_of.astimezone(timezone.utc)
    # Revalidate nested records at entry, including Pydantic instances mutated by callers.
    required = OperationalSnapshot.model_validate({
        "event_id": snapshot.event_id, "incidents": [_raw(row) for row in snapshot.incidents],
    })
    event = required.event_id.lower()
    incidents = _unique(required.incidents, event, lambda r: r.id)
    sections = {}
    staff, sections["staff"] = _optional(
        snapshot.staff, event, Staff, lambda r: r.id,
        lambda r: _not_future(r.location.observed_at, as_of) if r.location is not None else None,
        scope="id")
    messages, sections["reported_messages"] = _optional(
        snapshot.messages, event, Message, lambda r: r.id,
        lambda r: _not_future(r.created_at, as_of), scope="id")
    crowd_rows, sections["crowd"] = _optional(
        snapshot.crowd, event, CrowdCount, lambda r: (
            r.zone_id, r.observed_at.astimezone(timezone.utc)),
        lambda r: _check_crowd(r, as_of), scope="zone_id", identifiers=("zone_id",),
        aliases=_zone_ids(snapshot.predictions, event))
    crowd = _crowd_conditions(crowd_rows, as_of)
    prediction_rows, sections["predictions"] = _optional(
        snapshot.predictions, event, PredictiveEvidence, lambda r: (
            r.zone_id, r.kind, r.method, r.issued_at.astimezone(timezone.utc),
            r.horizon_minutes, r.simulation),
        lambda r: _check_prediction(r, as_of), scope="zone_id", identifiers=("zone_id",),
        aliases=_zone_ids(snapshot.crowd, event))
    predictions = _prediction_conditions(prediction_rows, as_of)
    suggestions, sections["suggestions"] = _optional(
        snapshot.suggestions, event, DedupSuggestion, lambda r: (r.report_id, r.candidate_id),
        lambda r: None, identifiers=("report_id", "candidate_id"))

    for row in incidents:
        for at in (row.created_at, row.updated_at, row.location.observed_at):
            _not_future(at, as_of)
        if datetime.fromisoformat(row.updated_at) < datetime.fromisoformat(row.created_at):
            raise ValueError("incident update precedes creation")

    active = tuple(row for row in incidents if row.status not in CLOSED)
    items = [
        AttentionItem("critical_incident" if row.priority == "critical" else "unassigned_urgent",
                      (row.id,), unassigned=row.assignee_id is None)
        for row in active if row.priority == "critical"
        or (row.priority == "urgent" and row.assignee_id is None)
    ]
    for condition in crowd or ():
        row = condition.observation
        evidence = (row.zone_id, row.observed_at.isoformat())
        if condition.quality != "known":
            items.append(AttentionItem("crowd_data_gap", evidence))
        elif condition.last_count_over_capacity:
            kind = "synthetic_over_capacity" if row.source == "synthetic" else "observed_over_capacity"
            items.append(AttentionItem(kind, evidence))
    signals = tuple(p.evidence for p in predictions or () if p.quality == "known" and
                    p.evidence.state in ("PREDICTED_EXCEEDANCE", "ELEVATED_ATTENTION"))
    items.extend(AttentionItem("experimental_prediction", (
        row.zone_id, row.kind, row.method, row.issued_at.isoformat(), row.target_at.isoformat()))
        for row in signals)
    items.extend(AttentionItem("unconfirmed_suggestion", (row.report_id, row.candidate_id))
                 for row in suggestions or ())
    items.sort(key=lambda i: (ATTENTION_ORDER.index(i.kind), i.evidence_ids))
    count_critical = sum(row.priority == "critical" for row in active)
    kept = tuple(items[:max(attention_limit, count_critical)])

    stats = {
        "total_incidents": len(incidents), "active_incidents": len(active),
        "by_status": _breakdown(incidents, "status", IncidentStatus),
        "by_category": _breakdown(incidents, "category", Category),
        "by_priority": _breakdown(incidents, "priority", Priority),
        "active_by_priority": _breakdown(active, "priority", Priority),
        "records_with_assignee": sum(row.assignee_id is not None for row in incidents),
        "records_without_assignee": sum(row.assignee_id is None for row in incidents),
        "active_assigned": sum(row.assignee_id is not None for row in active),
        "active_unassigned": sum(row.assignee_id is None for row in active),
        "staff_by_status": None if staff is None else _breakdown(staff, "status", StaffStatus),
        "reported_messages": None if messages is None else len(messages),
        "crowd": None if crowd is None else {
            "zones": len(crowd),
            "observed_over_capacity": sum(i.kind == "observed_over_capacity" for i in items),
            "synthetic_over_capacity": sum(i.kind == "synthetic_over_capacity" for i in items),
            "stale": sum(c.quality == "stale" for c in crowd),
            "unknown": sum(c.quality == "unknown" for c in crowd),
            "descriptive_only": sum(c.quality == "known" and not c.within_predictive_age for c in crowd),
            "historical_observed_over_capacity": sum(
                c.quality == "stale" and c.last_count_over_capacity is True
                and c.observation.source != "synthetic" for c in crowd),
            "historical_synthetic_over_capacity": sum(
                c.quality == "stale" and c.last_count_over_capacity is True
                and c.observation.source == "synthetic" for c in crowd),
        },
        "predictions": None if predictions is None else {
            "signal_horizons": len({(p.zone_id, p.target_at, p.simulation) for p in signals}),
            "signal_zones": len({p.zone_id for p in signals}),
            "stale": sum(p.quality == "stale" for p in predictions),
            "unknown": sum(p.quality == "unknown" for p in predictions),
            "superseded": sum(p.quality == "superseded" for p in predictions),
        },
        "unconfirmed_suggestions": None if suggestions is None else {
            outcome: sum(row.outcome == outcome for row in suggestions)
            for outcome in ("POSSIBLE_DUPLICATE", "POSSIBLE_UPDATE")
        },
    }
    return OperationalSummary(event, as_of, stats, incidents, staff, messages, crowd, predictions,
                              suggestions, kept, len(items) - len(kept), tuple(items), sections)


_TEXT = {
    "en": {
        "title": "Operational briefing at {as_of}",
        "incidents": "Incident records {total_incidents}, active {active_incidents} "
                     "({critical} critical, {urgent} urgent). "
                     "Active assignments recorded for {active_assigned}, with {active_unassigned} unassigned.",
        "staff": "Staff available {available} of {total}.",
        "crowd": "Crowd across {zones} supplied zones: {observed_over_capacity} observed over capacity, "
                 "{synthetic_over_capacity} synthetic over capacity, {stale} stale, {unknown} unknown. "
                 "Current conditions are unknown for stale observations.",
        "predictions": "Experimental predictions: {signal_horizons} signals across {signal_zones} zones, "
                       "{stale} stale, {unknown} unknown, {superseded} superseded. "
                       "Absence of a signal gives no safety assurance.",
        "suggestions": "Unconfirmed suggestions for review: {POSSIBLE_DUPLICATE} duplicates, "
                       "{POSSIBLE_UPDATE} possible updates.",
        "reported_messages": "{count} original reports supplied as unconfirmed information.",
        "unavailable": "{section}: unavailable.",
        "sections": ("Staff", "Crowd", "Experimental predictions", "Suggestions", "Original reports"),
        "attention": "Review items shown {shown}, with {omitted} omitted.",
        "critical": "Review active critical incidents {ids}.",
        "partial": "{section} is partial. Counts cover accepted records only ({count} diagnostics).",
        "conflicting": "{section} has conflicts. Counts cover accepted records only ({count} diagnostics).",
        "urgent": "Unassigned urgent incidents for review ({count}) — {examples}.",
        "observed_over": "Current observed over capacity ({count}) — {examples}.",
        "synthetic_over": "Current synthetic over capacity ({count}) — {examples}.",
        "historical_observed": "Historical observed over capacity ({count}) — {examples}.",
        "historical_synthetic": "Historical synthetic over capacity ({count}) — {examples}.",
        "descriptive_only": "{count} current descriptive observations are too old for prediction.",
        "zone_sample": "{zone} ({people}/{capacity}, {age:g} s old)",
        "more": " and {count} more",
    },
    "ro": {
        "title": "Rezumat operațional la {as_of}",
        "incidents": "{total_incidents} fișe de incident, {active_incidents} active "
                     "({critical} critice, {urgent} urgente). "
                     "Dintre cele active, {active_assigned} au alocare înregistrată și "
                     "{active_unassigned} sunt nealocate.",
        "staff": "Personal disponibil {available} din {total}.",
        "crowd": "Aglomerație în {zones} zone primite: {observed_over_capacity} peste capacitate din "
                 "observații, {synthetic_over_capacity} peste capacitate în simulare, "
                 "{stale} cu date vechi, {unknown} cu date necunoscute. "
                 "Condițiile curente sunt necunoscute pentru observațiile vechi.",
        "predictions": "Prognoze experimentale: {signal_horizons} semnale în {signal_zones} zone, "
                       "{stale} vechi, {unknown} necunoscute, {superseded} înlocuite. "
                       "Absența unui semnal nu confirmă siguranța.",
        "suggestions": "Sugestii neconfirmate de verificat: {POSSIBLE_DUPLICATE} duplicate, "
                       "{POSSIBLE_UPDATE} actualizări posibile.",
        "reported_messages": "{count} mesaje originale furnizate ca informații neconfirmate.",
        "unavailable": "{section}: indisponibil.",
        "sections": ("Personal", "Aglomerație", "Prognoze experimentale", "Sugestii", "Mesaje originale"),
        "attention": "Elemente afișate pentru verificare {shown}. Elemente omise {omitted}.",
        "critical": "Verificați incidentele critice active {ids}.",
        "partial": "{section} are date parțiale. Cifrele acoperă doar fișele acceptate ({count} diagnostice).",
        "conflicting": "{section} are date în conflict. Cifrele acoperă doar fișele acceptate ({count} diagnostice).",
        "urgent": "Incidente urgente nealocate de verificat ({count}) — {examples}.",
        "observed_over": "Depășiri curente observate ({count}) — {examples}.",
        "synthetic_over": "Depășiri curente sintetice ({count}) — {examples}.",
        "historical_observed": "Depășiri istorice observate ({count}) — {examples}.",
        "historical_synthetic": "Depășiri istorice sintetice ({count}) — {examples}.",
        "descriptive_only": "{count} observații curente pentru descriere sunt prea vechi pentru prognoză.",
        "zone_sample": "{zone} ({people}/{capacity}, vechime {age:g} s)",
        "more": " și încă {count}",
    },
}


def render_briefing(summary: OperationalSummary, *, language: str = "en") -> str:
    """Render plain text from counts and validated incident UUIDs. No source text."""
    if language not in _TEXT:
        raise ValueError(f"unsupported briefing language: {language}")
    templates = _TEXT[language]
    stats = summary.statistics
    staff = stats["staff_by_status"]
    sections = (
        ("staff", None if staff is None else {**staff, "total": sum(staff.values())}),
        ("crowd", stats["crowd"]), ("predictions", stats["predictions"]),
        ("suggestions", stats["unconfirmed_suggestions"]),
        ("reported_messages", None if stats["reported_messages"] is None
         else {"count": stats["reported_messages"]}),
    )
    lines = [
        templates["title"].format(as_of=summary.as_of.isoformat()),
        templates["incidents"].format(**stats, **stats["active_by_priority"]),
    ]
    for (name, data), label in zip(sections, templates["sections"], strict=True):
        status = summary.sections[name]
        if status.state in ("partial", "conflicting"):
            lines.append(templates[status.state].format(section=label, count=len(status.diagnostics)))
        lines.append(templates["unavailable"].format(section=label) if data is None
                     else templates[name].format(**data))
    lines.append(templates["attention"].format(shown=len(summary.attention),
                                               omitted=summary.omitted_attention))
    critical = [item.evidence_ids[0] for item in summary.attention if item.kind == "critical_incident"]
    if critical:
        lines.append(templates["critical"].format(ids=", ".join(critical)))
    urgent = [i.evidence_ids[0] for i in summary.all_attention if i.kind == "unassigned_urgent"]

    def samples(label, rows, display):
        if rows:
            examples = ", ".join(display(row) for row in rows[:3])
            if len(rows) > 3:
                examples += templates["more"].format(count=len(rows) - 3)
            lines.append(templates[label].format(count=len(rows), examples=examples))

    samples("urgent", urgent, str)
    if stats["crowd"] and stats["crowd"]["descriptive_only"]:
        lines.append(templates["descriptive_only"].format(count=stats["crowd"]["descriptive_only"]))
    for label, quality, synthetic in (
        ("observed_over", "known", False), ("historical_observed", "stale", False),
        ("synthetic_over", "known", True), ("historical_synthetic", "stale", True),
    ):
        conditions = [c for c in summary.crowd_conditions or () if c.quality == quality
                      and c.last_count_over_capacity and (c.observation.source == "synthetic") == synthetic]
        samples(label, conditions, lambda c: templates["zone_sample"].format(
            zone=escape(json.dumps(c.observation.zone_id), quote=False),
            people=c.observation.people_count, capacity=c.observation.capacity, age=c.age_seconds))
    return "\n".join(lines)
