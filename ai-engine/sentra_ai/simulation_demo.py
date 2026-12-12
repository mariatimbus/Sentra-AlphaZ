"""Small fictional festival and its reproducible demonstration scenarios."""
from datetime import datetime, timedelta, timezone

from sentra_ai.routing import Edge, Graph, Node
from sentra_ai.simulation import (
    AdjustOccupancy, AdvanceClock, IntroduceIncident, Scenario, SetCongestion, SetEdgeClosed,
    SetStaffAvailability, SimIncident, SimStaff, SimZone, SimulationContext, SimulationSnapshot,
)


def fictional_festival() -> tuple[SimulationSnapshot, dict[str, Scenario]]:
    context = SimulationContext(
        "fictional-festival-demo", "00000000-0000-0000-0000-000000000380", "fictional")
    start = datetime(2032, 6, 1, 18, tzinfo=timezone.utc)
    minute = start + timedelta(minutes=1)
    baseline = SimulationSnapshot(
        context, start,
        graph=Graph(
            (Node("gate", (0, 0)), Node("stage", (1, 0)), Node("aid", (0, 1))),
            (Edge("gate-stage", "gate", "stage", 2, bidirectional=True),
             Edge("gate-aid", "gate", "aid", 2, bidirectional=True),
             Edge("aid-stage", "aid", "stage", 3, bidirectional=True)),
        ),
        graph_cost_unit="fictional-cost-unit",
        zones=(
            SimZone(context, "entrance", "gate", 100, 35, start),
            SimZone(context, "stage-yard", "stage", 300, 240, start),
            SimZone(context, "first-aid", "aid", 30, 5, start),
        ),
        incidents=(SimIncident(context, "demo-logistics", start, "entrance", "logistics",
                               "normal", "reported"),),
        staff=(SimStaff(context, "demo-responder", "available"),
               SimStaff(context, "demo-steward", "available")),
    )
    close_access = SetEdgeClosed(minute, "gate-stage", True)
    increase_crowd = AdjustOccupancy(minute, "stage-yard", 90)
    medical = IntroduceIncident(minute, "demo-medical", "medical", "urgent", "stage-yard")
    reduce_staff = SetStaffAvailability(minute, "demo-responder", "busy")
    scripts = {
        "baseline": (),
        "access-closure": (close_access,),
        "increased-occupancy": (increase_crowd,),
        "medical-incident": (medical,),
        "reduced-availability": (reduce_staff,),
        "combined": (close_access, increase_crowd, medical, reduce_staff,
                     SetCongestion(minute, "aid-stage", 1.5, "fictional-cost-unit"),
                     AdvanceClock(start + timedelta(minutes=5))),
    }
    return baseline, {name: Scenario(context, name, actions) for name, actions in scripts.items()}
