"""Filter staff before producing an advisory dispatch order.

Every reason starts with a stable code followed by English text.
"""
from datetime import datetime

from sentra_ai.dispatch.policy import Policy, Requirement
from sentra_ai.dispatch.scoring import (
    DEFAULT_SCORING, ScoringSettings, distance_score, geometric_distance_m, location_issue,
)
from sentra_ai.schemas import Candidate, Dispatch, Exclusion, Incident, Staff

CLOSED_STATUSES = frozenset({"resolved", "cancelled"})


def _exclusion_reasons(
    incident: Incident, member: Staff, requirement: Requirement | None
) -> list[str]:
    reasons = []
    if incident.status in CLOSED_STATUSES:
        reasons.append(f"INCIDENT_CLOSED: incident status is {incident.status}.")
    if member.event_id.lower() != incident.event_id.lower():
        reasons.append("EVENT_MISMATCH: staff member belongs to another event.")
    if member.status != "available":
        reasons.append(f"NOT_AVAILABLE: status is {member.status}.")
    if requirement is None:
        reasons.append(
            f"POLICY_UNDEFINED: no approved requirements for category {incident.category}."
        )
        return reasons
    if not set(requirement.any_of_roles) & set(member.roles):
        reasons.append(f"ROLE_MISSING: needs one of {', '.join(requirement.any_of_roles)}.")
    missing = [q for q in requirement.all_of_qualifications if q not in member.qualifications]
    if missing:
        reasons.append(f"QUALIFICATION_MISSING: {', '.join(missing)}.")
    return reasons


def suggest_dispatch(
    incident: Incident, staff: list[Staff], policy: Policy, at: datetime,
    *, scoring: ScoringSettings = DEFAULT_SCORING,
) -> Dispatch:
    requirement = policy.categories.get(incident.category)
    eligible, excluded = [], []
    for member in sorted(staff, key=lambda s: s.id.lower()):
        reasons = _exclusion_reasons(incident, member, requirement)
        if reasons:
            excluded.append(Exclusion(staff_id=member.id, reasons=reasons))
            continue
        eligible.append(member)

    candidates = []
    if requirement is not None and eligible:
        ranking = _rank_eligible(incident, eligible, at, scoring)
        for rank, (member, reason) in enumerate(ranking, start=1):
            roles = [role for role in requirement.any_of_roles if role in member.roles]
            candidates.append(Candidate(staff_id=member.id, rank=rank, reasons=[
                f"ELIGIBLE: available, role {', '.join(roles)}, qualifications "
                f"{', '.join(requirement.all_of_qualifications)}.",
                reason,
                "PROVISIONAL_POLICY: requirements and ranking settings await team approval.",
            ]))
    return Dispatch(
        event_id=incident.event_id,
        incident_id=incident.id,
        candidates=candidates,
        excluded=excluded,
        requires_human_review=True,
        generated_at=at.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _rank_eligible(
    incident: Incident, eligible: list[Staff], at: datetime, scoring: ScoringSettings,
) -> list[tuple[Staff, str]]:
    incident_issue = location_issue(
        incident.location, at, scoring.max_incident_age_s, scoring.max_accuracy_m)
    issues = {
        member.id: location_issue(
            member.location, at, scoring.max_staff_age_s, scoring.max_accuracy_m)
        for member in eligible
    }
    if incident_issue or any(issues.values()):
        ranking = []
        for member in eligible:
            if incident_issue:
                reason = f"incident {incident_issue}"
            elif issues[member.id]:
                reason = f"staff {issues[member.id]}"
            else:
                reason = "another eligible staff position is unavailable or unusable"
            ranking.append((member, f"UNSCORED_ORDER: identifier order because {reason}. "
                                    "Distance and workload do not determine rank."))
        return ranking

    measured = []
    for member in eligible:
        distance = geometric_distance_m(incident.location.coordinates, member.location.coordinates)
        measured.append((member, distance, distance_score(distance, scoring)))
    measured.sort(key=lambda row: (-row[2], row[0].id.lower()))
    return [
        (member, f"GEOMETRIC_DISTANCE_ORDER: approximately {distance:.1f} m between "
                 "usable reported coordinates. Rank uses geometric distance only. "
                 "Travel time and workload are unavailable.")
        for member, distance, _ in measured
    ]
