"""Fictional request builders for the advanced operations (contract 0.3.0).

Synthetic identifiers and counts only. The same builders feed the tests and the published examples.
"""
import copy
from datetime import datetime, timedelta, timezone

from uuid import UUID


def uid(n: int) -> str:
    return str(UUID(int=n))


EVENT = uid(1)

AS_OF = "2026-12-09T12:00:00Z"
_AS_OF = datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc)
ZONE_MAIN = uid(20)
ZONE_CAMP = uid(21)


def stamp(minutes_before: float = 0) -> str:
    return (_AS_OF - timedelta(minutes=minutes_before)).strftime("%Y-%m-%dT%H:%M:%SZ")


def summary_incident(n=100, **changes):
    row = {"id": uid(n), "event_id": EVENT, "category": "medical", "priority": "urgent", "status": "reported",
           "assignee_id": None, "created_at": stamp(20), "updated_at": stamp(10)}
    row.update(changes)
    return row


def summary_request(**changes):
    request = {
        "snapshot_id": "snapshot-0001", "event_id": EVENT, "as_of": AS_OF, "language": "en",
        "incidents": [
            summary_incident(100, priority="critical", status="in_progress", assignee_id=uid(10)),
            summary_incident(101),
            summary_incident(102, category="security", priority="normal", status="resolved"),
        ],
        "staff": [{"id": uid(10), "event_id": EVENT, "status": "busy"},
                  {"id": uid(11), "event_id": EVENT, "status": "available"},
                  {"id": uid(12), "event_id": EVENT, "status": "off_duty"}],
        "crowd": [{"event_id": EVENT, "zone_id": ZONE_MAIN, "observed_at": stamp(0.5), "people_count": 950,
                   "capacity": 900, "source": "staff_observation"},
                  {"event_id": EVENT, "zone_id": ZONE_CAMP, "observed_at": stamp(30), "people_count": 100,
                   "capacity": 400, "source": "synthetic"}],
        "predictions": [{"event_id": EVENT, "zone_id": ZONE_MAIN, "kind": "risk", "method": "trend",
                         "observed_at": stamp(0.5), "issued_at": stamp(0.25), "target_at": stamp(-4.5),
                         "horizon_minutes": 5, "state": "ELEVATED_ATTENTION", "simulation": False}],
        "suggestions": [{"event_id": EVENT, "report_id": "report-7", "candidate_id": "incident-3",
                         "outcome": "POSSIBLE_DUPLICATE"}],
    }
    request.update(changes)
    return copy.deepcopy(request)


def simulate_request(**changes):
    request = {
        "simulation_id": "simulation-0001", "snapshot_id": "snapshot-0001", "event_id": EVENT,
        "baseline_kind": "fictional", "at": AS_OF,
        "zones": [{"zone_id": ZONE_MAIN, "capacity_people": 900, "occupancy_people": 700, "occupancy_at": AS_OF},
                  {"zone_id": ZONE_CAMP, "capacity_people": 400, "occupancy_people": None, "occupancy_at": None}],
        "incidents": [{"incident_id": "incident-1", "introduced_at": AS_OF, "zone_id": ZONE_MAIN,
                       "category": "medical", "priority": "urgent", "status": "reported"}],
        "staff": [{"staff_id": uid(10), "status": "available"}, {"staff_id": uid(11), "status": "available"},
                  {"staff_id": uid(12), "status": "busy"}],
        "scenario": {"scenario_id": "scenario-surge-and-loss", "actions": [
            {"type": "occupancy_surge", "at": AS_OF, "zone_id": ZONE_MAIN, "percent": 30},
            {"type": "set_staff_availability", "at": AS_OF, "staff_id": uid(10), "status": "offline_unknown"},
            {"type": "introduce_incident", "at": AS_OF, "incident_id": "hypothetical-1", "category": "crowd",
             "priority": "urgent", "zone_id": ZONE_MAIN}]},
    }
    request.update(changes)
    return copy.deepcopy(request)


def observations(count=16, *, start=15, step=1.0, base=600, per_minute=10, capacity=900, source="synthetic"):
    """One observation per `step` minutes, ending at AS_OF when count=start/step+1."""
    return [{"observed_at": stamp(start - i * step), "people_count": base + round(per_minute * i * step),
             "capacity": capacity, "source": source} for i in range(count)]


def crowd_request(**changes):
    request = {
        "snapshot_id": "snapshot-0001", "event_id": EVENT, "as_of": AS_OF,
        "zones": [{"zone_id": ZONE_MAIN, "observations": observations()},
                  {"zone_id": ZONE_CAMP, "observations": []}],
    }
    request.update(changes)
    return copy.deepcopy(request)
