"""Plain-text English and Romanian briefing of a simulation impact analysis.

Every value comes from the analysis. Identifiers are quoted when they could
break a line. This is not the live operational summary and cannot feed it.
"""
import json
import re
from unicodedata import category

from sentra_ai.impact import ImpactAnalysis

_PLAIN = re.compile(r"[\w.-]+")


def quote_identifier(value: str) -> str:
    """Keep printable Unicode and escape controls, formatting and line separators."""
    return "".join(json.dumps(char)[1:-1] if category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
                   else char for char in json.dumps(value, ensure_ascii=False))

_TEXT = {
    "en": {
        "banner": "SIMULATION: hypothetical what-if. Nothing below has happened at the real festival.",
        "context": "Simulation {simulation}, source event {event}, {kind} baseline, scenario {scenario}.",
        "source": "Imported from source snapshot {ref}.",
        "revisions": "Baseline revision {baseline}, scenario result revision {final}.",
        "clock": "Virtual time: baseline {start}, scenario end {end} ({elapsed} s later).",
        "actions": "Scripted actions ({count}):",
        "no_actions": "No scripted actions.",
        "compare": "Differences compare the two snapshots and are not attributed to a single action.",
        "AdvanceClock": "advance the virtual clock",
        "SetEdgeClosed": "set closure of edge {subject}: {before} -> {after}",
        "SetCongestion": "set congestion penalty of edge {subject}: {before} -> {after} {unit}",
        "AdjustOccupancy": "set occupancy of zone {subject}: {before} -> {after} people",
        "SetOccupancy": "set occupancy of zone {subject}: {before} -> {after} people",
        "IntroduceIncident": "introduce incident {subject} ({category}, {priority}), zone {zone}",
        "SetStaffAvailability": "set availability of {subject}: {before} -> {after}",
        "routes": "Routes (costs are graph costs, not time or distance):",
        "no_routes": "No route queries supplied.",
        "route": "{query} ({origin} to {destination}): baseline {before}; scenario {after}; {result}",
        "open_route": "{path}, cost {cost} {unit}",
        "no_route": "no open route",
        "no_graph": "unavailable (no graph)",
        "difference": "difference {value} {unit} ({percent})",
        "no_percent": "percentage not defined",
        "crowd": "Crowd evidence:",
        "zone": "{zone}: people {before} -> {after}, capacity {capacity}, occupancy {share_before} -> "
                "{share_after}, over capacity by {over_before} -> {over_after}, remaining {room_before} "
                "-> {room_after}{density}; data {quality_before} "
                "(age {age_before}, {basis_before}) -> {quality_after} (age {age_after}, {basis_after}); "
                "{change}, {exceedance}{caveat}.",
        "current_exceedance": "current capacity state {value}",
        "last_known": "; by last known counts, not current: occupancy {share_before} -> {share_after}, "
                      "over capacity by {over_before} -> {over_after}, remaining {room_before} -> "
                      "{room_after}{density}, {exceedance}",
        "density": "; density per m2 {before} -> {after}",
        "below": "Counts of stale data are last known values. A count below capacity does not establish safety.",
        "forecasting": "Forecasting and risk (experimental, model trained on synthetic data):",
        "unavailable_for": "{side} unavailable for {zones}: {reason}.",
        "forecast": "{side} {zone}: {method}; {points}; experimental risk signal {risk}; history of "
                    "{count} points, declared source {source}, {origin} data.",
        "point": "+{horizon} min from the count, {count} people at {target}{interval}",
        "interval": " (empirical range {low} to {high})",
        "sides": ("Baseline", "Scenario"),
        "staff": "Staff availability:",
        "staff_change": "{staff}: {before} -> {after}.",
        "staff_same": "No availability changes.",
        "dispatch": "Hypothetical dispatch (no assignment is made):",
        "no_incidents": "No simulated incidents.",
        "incident": "{incident} ({category}, {priority}), {change} incident:",
        "side": "  {side}: {text}",
        "absent": "not in this snapshot",
        "closed": "incident closed, no candidates",
        "no_policy": "no approved eligibility policy for this category",
        "none": "no eligible responder",
        "candidates": "candidates {items}",
        "identifier_order": "listed by identifier (usable positions missing; not a ranking by suitability)",
        "geometric_distance": "ordered by straight-line distance (not route cost or travel time)",
        "no_workload": "workload unavailable",
        "undetermined": "eligibility undetermined for {items} (no role or qualification evidence)",
        "excluded": "excluded {items}",
        "changes": "  Eligibility {eligibility}; ranking {ranking}.",
        "gained": "  Became eligible: {items}.",
        "lost": "  Became ineligible: {items}.",
        "shared": "{staff} is a candidate for {items}. This does not mean all of them can be served at once.",
        "footer": "Advisory scripted simulation, not a prediction of real outcomes. Human review is required.",
        "unavailable": "unavailable",
        "seconds": "{value} s",
        "words": {},
    },
    "ro": {
        "banner": "SIMULARE: scenariu ipotetic. Nimic de mai jos nu s-a întâmplat la festivalul real.",
        "context": "Simularea {simulation}, eveniment sursă {event}, bază {kind}, scenariul {scenario}.",
        "source": "Importat din instantaneul sursă {ref}.",
        "revisions": "Revizia bazei {baseline}, revizia rezultatului {final}.",
        "clock": "Timp virtual: bază {start}, final de scenariu {end} (după {elapsed} s).",
        "actions": "Acțiuni scriptate ({count}):",
        "no_actions": "Nicio acțiune scriptată.",
        "compare": "Diferențele compară cele două instantanee și nu sunt atribuite unei singure acțiuni.",
        "AdvanceClock": "avansează ceasul virtual",
        "SetEdgeClosed": "setează închiderea muchiei {subject}: {before} -> {after}",
        "SetCongestion": "setează penalizarea de congestie a muchiei {subject}: {before} -> {after} {unit}",
        "AdjustOccupancy": "setează ocuparea zonei {subject}: {before} -> {after} persoane",
        "SetOccupancy": "setează ocuparea zonei {subject}: {before} -> {after} persoane",
        "IntroduceIncident": "introduce incidentul {subject} ({category}, {priority}), zona {zone}",
        "SetStaffAvailability": "setează disponibilitatea pentru {subject}: {before} -> {after}",
        "routes": "Rute (costurile sunt costuri din graf, nu timp sau distanță):",
        "no_routes": "Nu au fost cerute rute.",
        "route": "{query} ({origin} spre {destination}): bază {before}; scenariu {after}; {result}",
        "open_route": "{path}, cost {cost} {unit}",
        "no_route": "nicio rută deschisă",
        "no_graph": "indisponibil (fără graf)",
        "difference": "diferență {value} {unit} ({percent})",
        "no_percent": "procent nedefinit",
        "crowd": "Date despre aglomerație:",
        "zone": "{zone}: persoane {before} -> {after}, capacitate {capacity}, ocupare {share_before} -> "
                "{share_after}, peste capacitate cu {over_before} -> {over_after}, locuri rămase {room_before} "
                "-> {room_after}{density}; date {quality_before} "
                "(vechime {age_before}, {basis_before}) -> {quality_after} (vechime {age_after}, {basis_after}); "
                "{change}, {exceedance}{caveat}.",
        "current_exceedance": "starea curentă a capacității: {value}",
        "last_known": "; după ultimele numere cunoscute, nu cele curente: ocupare {share_before} -> "
                      "{share_after}, peste capacitate cu {over_before} -> {over_after}, locuri rămase "
                      "{room_before} -> {room_after}{density}, {exceedance}",
        "density": "; densitate pe m2 {before} -> {after}",
        "below": "La date vechi, numerele sunt ultimele cunoscute. Un număr sub capacitate nu dovedește siguranța.",
        "forecasting": "Prognoză și risc (experimental, model antrenat pe date sintetice):",
        "unavailable_for": "{side}, indisponibil pentru {zones}: {reason}.",
        "forecast": "{side} {zone}: {method}; {points}; semnal de risc experimental {risk}; istoric "
                    "de {count} puncte, sursă declarată {source}, date de tip: {origin}.",
        "point": "+{horizon} min de la numărătoare, {count} persoane la {target}{interval}",
        "interval": " (interval empiric {low} - {high})",
        "sides": ("Bază", "Scenariu"),
        "staff": "Disponibilitatea personalului:",
        "staff_change": "{staff}: {before} -> {after}.",
        "staff_same": "Nicio schimbare de disponibilitate.",
        "dispatch": "Dispecerizare ipotetică (nu se face nicio alocare):",
        "no_incidents": "Niciun incident simulat.",
        "incident": "{incident} ({category}, {priority}), incident {change}:",
        "side": "  {side}: {text}",
        "absent": "nu există în acest instantaneu",
        "closed": "incident închis, fără candidați",
        "no_policy": "nu există o politică de eligibilitate aprobată pentru categorie",
        "none": "niciun responder eligibil",
        "candidates": "candidați {items}",
        "identifier_order": "listați după identificator (lipsesc poziții utilizabile; nu este o ierarhie)",
        "geometric_distance": "ordonați după distanța în linie dreaptă (nu cost de rută sau timp de deplasare)",
        "no_workload": "încărcare indisponibilă",
        "undetermined": "eligibilitate nedeterminată pentru {items} (lipsesc rolurile sau calificările)",
        "excluded": "excluși {items}",
        "changes": "  Eligibilitate: {eligibility}; ordine: {ranking}.",
        "gained": "  Au devenit eligibili: {items}.",
        "lost": "  Nu mai sunt eligibili: {items}.",
        "shared": "{staff} este candidat pentru {items}. Aceasta nu înseamnă că toate pot fi deservite simultan.",
        "footer": "Simulare scriptată consultativă, nu o predicție a realității. Necesită verificare umană.",
        "unavailable": "indisponibil",
        "seconds": "{value} s",
        "words": {
            "fictional": "fictivă", "imported": "importată",
            "unchanged": "neschimbat", "changed": "schimbat", "introduced": "nou introdus",
            "removed": "eliminat", "unavailable": "indisponibil", "not_comparable": "necomparabil",
            "reachable": "accesibil", "unreachable": "inaccesibil",
            "newly_unreachable": "devenit inaccesibil", "newly_reachable": "devenit accesibil",
            "newly_over": "depășire nouă", "no_longer_over": "depășire încheiată",
            "still_over": "depășire menținută", "not_over": "fără depășire",
            "known": "recente", "stale": "vechi", "undated": "fără oră", "no_count": "fără număr",
            "baseline": "din bază", "scripted": "scriptat",
            "no_history": "lipsește istoricul de observații",
            "unbound_history": "istoricul nu are proveniență",
            "provenance_mismatch": "proveniența istoricului nu corespunde bazei",
            "unsupported_source": "sursa istoricului nu este acceptată",
            "invalid_history": "istoric invalid",
            "forecast_unavailable": "ținte de prognoză indisponibile",
            "linear_regression": "prognoză Linear Regression",
            "linear_trend": "proiecție pe trend liniar",
            "persistence_fallback": "fallback de persistență (ultimul număr menținut, nu o prognoză de model)",
            "synthetic": "sintetică", "staff_observation": "observație de personal",
            "access_counter": "contor de acces", "authorized_sensor": "senzor autorizat",
            "imported_baseline": "din baza importată",
            "scripted_state": "numărul este scriptat, nu observat",
            "open": "deschisă", "closed": "închisă",
            "medical": "medical", "security": "securitate", "fire_safety": "incendiu",
            "crowd": "aglomerație", "infrastructure": "infrastructură", "logistics": "logistică",
            "other": "altele", "critical": "critic", "urgent": "urgent", "normal": "normal",
            "low": "scăzut", "available": "disponibil", "busy": "ocupat",
            "offline_unknown": "deconectat", "off_duty": "în afara turei",
            "PREDICTED_EXCEEDANCE": "depășire prognozată", "ELEVATED_ATTENTION": "atenție sporită",
            "NO_SIGNAL": "niciun semnal (nu confirmă siguranța)", "UNKNOWN": "necunoscut (date insuficiente)",
            "INCIDENT_CLOSED": "incident închis", "EVENT_MISMATCH": "alt eveniment",
            "NOT_AVAILABLE": "indisponibil", "ROLE_MISSING": "rol lipsă",
            "OBSERVED_OVER_CAPACITY": "ultimul număr depășește capacitatea",
            "QUALIFICATION_MISSING": "calificare lipsă",
        },
    },
}
_ENGLISH = {
    "not_comparable": "not comparable", "newly_unreachable": "newly unreachable",
    "newly_reachable": "newly reachable", "newly_over": "newly over capacity",
    "no_longer_over": "no longer over capacity", "still_over": "still over capacity",
    "not_over": "not over capacity", "introduced": "newly introduced", "undated": "undated",
    "no_count": "missing", "baseline": "from baseline", "scripted": "scripted",
    "no_history": "no observation history", "scripted_state": "the count is scripted, not observed",
    "unbound_history": "the history has no provenance",
    "provenance_mismatch": "the history provenance does not match this baseline",
    "unsupported_source": "the history source is not supported", "invalid_history": "invalid history",
    "forecast_unavailable": "forecast targets unavailable",
    "linear_regression": "Linear Regression forecast", "linear_trend": "linear trend projection",
    "persistence_fallback": "persistence fallback (last count held, not a model forecast)",
    "staff_observation": "staff observation", "access_counter": "access counter",
    "authorized_sensor": "authorized sensor", "imported_baseline": "from imported baseline",
    "stale": "stale", "offline_unknown": "offline or unknown", "off_duty": "off duty",
    "PREDICTED_EXCEEDANCE": "predicted exceedance", "ELEVATED_ATTENTION": "elevated attention",
    "NO_SIGNAL": "no signal (not an assurance of safety)", "UNKNOWN": "unknown (insufficient evidence)",
    "INCIDENT_CLOSED": "incident closed", "EVENT_MISMATCH": "other event",
    "NOT_AVAILABLE": "not available", "ROLE_MISSING": "role missing",
    "OBSERVED_OVER_CAPACITY": "latest count over capacity",
    "QUALIFICATION_MISSING": "qualification missing",
}
_TEXT["en"]["words"] = _ENGLISH


def render_impact(analysis: ImpactAnalysis, *, language: str = "en") -> str:
    if language not in _TEXT:
        raise ValueError(f"unsupported briefing language: {language}")
    text = _TEXT[language]
    na = text["unavailable"]

    def word(value):
        return na if value is None else text["words"].get(value, value)

    def name(value):
        if value is None:
            return na
        return value if _PLAIN.fullmatch(value) else quote_identifier(value)

    def names(values):
        return ", ".join(map(name, values))

    def number(value, suffix=""):
        return na if value is None else f"{round(value, 2):.10g}{suffix}"

    def age(value):
        return na if value is None else text["seconds"].format(value=number(value))

    source = analysis.provenance
    context = source.context
    elapsed = (source.final_at - source.baseline_at).total_seconds()
    lines = [
        text["banner"],
        text["context"].format(
            simulation=name(context.simulation_id), event=context.source_event_id,
            kind=word(context.baseline_kind), scenario=name(source.scenario_id)),
        text["clock"].format(start=source.baseline_at.isoformat(), end=source.final_at.isoformat(),
                             elapsed=number(elapsed)),
        text["revisions"].format(baseline=source.baseline_revision[:12],
                                 final=source.final_revision[:12]),
    ]

    if context.source_snapshot_ref is not None:
        lines.insert(2, text["source"].format(ref=name(context.source_snapshot_ref)))

    # Scripted actions: inputs of the scenario, not observations.
    unit = "" if analysis.cost_unit is None else name(analysis.cost_unit)
    if not analysis.actions:
        lines.append(text["no_actions"])
    else:
        lines.append(text["actions"].format(count=len(analysis.actions)))
    for action in analysis.actions:
        before, after, values = action.before, action.after, {"subject": name(action.subject_id)}
        if action.kind == "SetEdgeClosed":
            values.update(before=word("closed" if before.closed else "open"),
                          after=word("closed" if after.closed else "open"))
        elif action.kind == "SetCongestion":
            values.update(before=number(before.congestion), after=number(after.congestion), unit=unit)
        elif action.kind in ("AdjustOccupancy", "SetOccupancy"):
            values.update(before=number(before.occupancy_people), after=number(after.occupancy_people))
        elif action.kind == "IntroduceIncident":
            values.update(category=word(after.category), priority=word(after.priority),
                          zone=name(after.zone_id))
        elif action.kind == "SetStaffAvailability":
            values.update(before=word(before.status), after=word(after.status))
        line = text[action.kind].format(**values).rstrip()
        lines.append(f"- {action.at.isoformat()}: {line}")
    if analysis.actions:
        lines.append(text["compare"])

    lines.append(text["routes"] if analysis.routes else text["no_routes"])
    for item in analysis.routes:
        def side(route, cost_unit=item.cost_unit):
            if route.status == "unavailable":
                return text["no_graph"]
            if route.status == "unreachable":
                return text["no_route"]
            return text["open_route"].format(
                path=" > ".join(map(name, route.path)), cost=number(route.total_cost),
                unit=name(cost_unit))

        outcome = word(item.availability)
        if item.availability == "reachable":
            outcome += f", {word(item.change)}"
        if item.cost_difference is not None:
            percent = (text["no_percent"] if item.cost_difference_percent is None
                       else number(item.cost_difference_percent, "%"))
            outcome += ", " + text["difference"].format(
                value=number(item.cost_difference), unit=name(item.cost_unit), percent=percent)
        lines.append("- " + text["route"].format(
            query=name(item.query.query_id), origin=name(item.query.origin),
            destination=name(item.query.destination), before=side(item.before),
            after=side(item.after), result=outcome + "."))

    lines.append(text["crowd"])

    def basis(state):
        imported = state.basis == "baseline" and context.baseline_kind == "imported"
        return word("imported_baseline" if imported else state.basis)

    def capacity_values(before, after):
        def get(side, attribute):
            return None if side is None else getattr(side, attribute)

        densities = [get(side, "density_per_m2") for side in (before, after)]
        return {
            "share_before": number(get(before, "occupancy_percent"), "%"),
            "share_after": number(get(after, "occupancy_percent"), "%"),
            "over_before": number(get(before, "over_capacity_by")),
            "over_after": number(get(after, "over_capacity_by")),
            "room_before": number(get(before, "remaining_capacity")),
            "room_after": number(get(after, "remaining_capacity")),
            "density": "" if densities == [None, None] else text["density"].format(
                before=number(densities[0]), after=number(densities[1])),
        }

    for item in analysis.zones:
        before, after = item.before, item.after
        exceedance, caveat = word(item.exceedance), ""
        if item.exceedance == "unavailable":
            exceedance = text["current_exceedance"].format(value=exceedance)
        if {"stale", "undated"} & {before.quality, after.quality}:
            caveat = text["last_known"].format(
                exceedance=word(item.last_known_exceedance),
                **capacity_values(before.last_known, after.last_known))
        lines.append("- " + text["zone"].format(
            zone=name(item.zone_id), before=number(before.people), after=number(after.people),
            capacity=number(before.capacity),
            quality_before=word(before.quality), age_before=age(before.age_seconds),
            basis_before=basis(before), quality_after=word(after.quality),
            age_after=age(after.age_seconds), basis_after=basis(after),
            change=word(item.change), exceedance=exceedance, caveat=caveat,
            **capacity_values(before.current, after.current)))
    lines.append(text["below"])

    lines.append(text["forecasting"])
    for label, attribute in zip(text["sides"], ("before", "after"), strict=True):
        missing = {}
        for item in analysis.forecasts:
            side = getattr(item, attribute)
            if side.status != "forecast":
                missing.setdefault(side.reason, []).append(item.zone_id)
                continue
            points = "; ".join(text["point"].format(
                horizon=p.horizon_minutes, count=number(p.estimated_count),
                target=p.target_at.isoformat(),
                interval="" if p.interval_low is None else text["interval"].format(
                    low=p.interval_low, high=p.interval_high)) for p in side.forecast.horizons)
            lines.append("- " + text["forecast"].format(
                side=label, zone=name(item.zone_id), method=word(side.kind), points=points,
                risk=word(side.risk.state), count=side.history_points,
                source=word(side.history.source), origin=word(side.history.context.baseline_kind)))
        for reason, zones in missing.items():
            lines.append("- " + text["unavailable_for"].format(
                side=label, zones=names(zones), reason=word(reason)))

    lines.append(text["staff"])
    changed = [item for item in analysis.staff if item.change != "unchanged"]
    lines.extend("- " + text["staff_change"].format(
        staff=name(item.staff_id), before=word(item.before), after=word(item.after))
        for item in changed)
    if not changed:
        lines.append(text["staff_same"])

    def describe(side):
        if side is None:
            return text["absent"]
        if side.status != "evaluated":
            return text[side.status]
        parts = []
        if side.ranking:
            parts.append(text["candidates"].format(
                items=", ".join(f"{c.rank}) {name(c.staff_id)}" for c in side.ranking)))
            parts.append(text[side.ranking_basis])
            parts.append(text["no_workload"])
        elif not side.undetermined:
            parts.append(text["none"])
        if side.undetermined:
            parts.append(text["undetermined"].format(items=names(side.undetermined)))
        if side.excluded:
            parts.append(text["excluded"].format(items=", ".join(
                f"{name(staff)} ({', '.join(word(r.split(':')[0]) for r in reasons)})"
                for staff, reasons in side.excluded)))
        return "; ".join(parts)

    lines.append(text["dispatch"] if analysis.dispatch else text["no_incidents"])
    for item in analysis.dispatch:
        lines.append("- " + text["incident"].format(
            incident=name(item.incident_id), category=word(item.category),
            priority=word(item.priority), change=word(item.incident_change)))
        for label, side in zip(text["sides"], (item.before, item.after), strict=True):
            lines.append(text["side"].format(side=label, text=describe(side)))
        lines.append(text["changes"].format(
            eligibility=word(item.eligibility_change), ranking=word(item.ranking_change)))
        for key, members in (("gained", item.became_eligible), ("lost", item.became_ineligible)):
            if members:
                lines.append(text[key].format(items=names(members)))
    lines.extend(text["shared"].format(staff=name(item.staff_id), items=names(item.incident_ids))
                 for item in analysis.shared_responders)
    lines.append(text["footer"])
    return "\n".join(lines)
