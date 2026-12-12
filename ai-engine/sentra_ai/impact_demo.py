"""Impact briefings for the fictional festival: `python -m sentra_ai.impact_demo`.

The queries, responder profiles and extra scenarios below are fictional. The
six scenarios of simulation_demo are used unchanged.
"""
import sys
from datetime import timedelta

from sentra_ai.impact import (
    ImpactRequest, RejectedScenarioError, ResponderProfile, RouteQuery, analyze_impact,
)
from sentra_ai.impact_briefing import render_impact
from sentra_ai.simulation import (
    AdvanceClock, IntroduceIncident, Scenario, SetEdgeClosed, SetStaffAvailability,
)
from sentra_ai.simulation_demo import fictional_festival


def fictional_request(context) -> ImpactRequest:
    return ImpactRequest(
        context,
        routes=(RouteQuery("gate-to-stage", "gate", "stage"),
                RouteQuery("aid-to-stage", "aid", "stage")),
        responders=(ResponderProfile("demo-responder", ("medical_responder",), ("first_aid",)),
                    ResponderProfile("demo-steward", ("staff",), ())),
    )


def extra_scenarios(baseline) -> dict[str, Scenario]:
    minute = baseline.at + timedelta(minutes=1)
    scripts = {
        "stage-isolated": (SetEdgeClosed(minute, "gate-stage", True),
                           SetEdgeClosed(minute, "aid-stage", True)),
        "no-responder": (
            SetStaffAvailability(minute, "demo-responder", "off_duty"),
            IntroduceIncident(minute, "demo-medical", "medical", "urgent", "stage-yard")),
        "stale-after-clock": (AdvanceClock(baseline.at + timedelta(minutes=10)),),
        "invalid-action": (SetEdgeClosed(minute, "missing-edge", True),),
    }
    return {name: Scenario(baseline.context, name, actions) for name, actions in scripts.items()}


def main(arguments: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    language = "ro" if "ro" in arguments else "en"
    baseline, scenarios = fictional_festival()
    scenarios = {**scenarios, **extra_scenarios(baseline)}
    for name in [a for a in arguments if a != "ro"] or list(scenarios):
        print(f"=== {name} ===")
        try:
            analysis = analyze_impact(baseline, scenarios[name], fictional_request(baseline.context))
        except RejectedScenarioError as error:
            print(f"SIMULATION: no analysis, {error}")
            continue
        print(render_impact(analysis, language=language))


if __name__ == "__main__":
    main(sys.argv[1:])
