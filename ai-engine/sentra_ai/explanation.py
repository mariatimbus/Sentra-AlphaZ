"""Optional fact selection for fictional Digital Twin crowd briefings."""
import json
import logging
from dataclasses import dataclass
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal, Protocol
from uuid import uuid4

from sentra_ai.impact import ImpactAnalysis, Provenance, ZoneImpact, ZoneState
from sentra_ai.impact_briefing import quote_identifier, render_impact
from sentra_ai.simulation import MAX_PEOPLE

MAX_FACTS = 8
MAX_SELECTED = 3
MAX_SOURCE_ID_CHARS = 96
MAX_REQUEST_BYTES = 4096
MAX_RESPONSE_BYTES = 512
PROVIDER_DEADLINE_S = 0.250
MAX_IN_FLIGHT = 2
FAILURES_BEFORE_COOLDOWN = 3
COOLDOWN_S = 5.0
LOG_INTERVAL_S = 5.0
_LOG = logging.getLogger(__name__)


class ExplanationProvider(Protocol):
    def propose(self, request: bytes) -> bytes | None:
        """Trusted adapter only. Enforce transport deadlines and bounded response reads."""
        ...


class DisabledProvider:
    def propose(self, request: bytes) -> None:
        return None


Status = Literal["disabled", "insufficient_evidence", "unavailable", "timeout",
                 "provider_error", "invalid_proposal", "capacity_exhausted", "cooldown", "accepted"]
_Outcome = tuple[Status, tuple[str, ...]]


class _ProviderAttempts:
    """One process-wide admission limit and cooldown. No queue or shutdown join."""

    def __init__(self):
        self.lock = Lock()
        self.active = 0
        self.failures = 0
        self.cooldown_until = 0.0
        self.log_after = 0.0

    def _record(self, status: Status, now: float) -> None:
        # Called under the lock, once per attempt. Existing cooldowns are never extended.
        if now < self.cooldown_until:
            return
        if status == "accepted":
            self.failures = 0
        else:
            self.failures += 1
            if self.failures == FAILURES_BEFORE_COOLDOWN:
                self.failures = 0
                self.cooldown_until = now + COOLDOWN_S

    def run(self, propose, deadline: float) -> _Outcome:
        with self.lock:
            now = monotonic()
            if now >= deadline:
                return "timeout", ()
            if now < self.cooldown_until:
                return "cooldown", ()
            if self.active >= MAX_IN_FLIGHT:
                return "capacity_exhausted", ()
            self.active += 1

        finished = Event()
        outcome: _Outcome | None = None

        def finish(result: _Outcome, now: float) -> None:
            nonlocal outcome
            if outcome is None:
                outcome = ("timeout", ()) if now >= deadline else result
                self._record(outcome[0], now)

        def work() -> None:
            result: _Outcome = ("timeout", ())
            try:
                if monotonic() < deadline:
                    result = propose()
            except TimeoutError:
                result = "timeout", ()
            except BaseException:
                # Never let the thread's exception hook print provider details.
                result = "provider_error", ()
            finally:
                with self.lock:
                    finish(result, monotonic())
                    self.active -= 1
                finished.set()

        try:
            Thread(target=work, daemon=True, name="sentra-explanation").start()
        except RuntimeError:
            with self.lock:
                self.active -= 1
                finish(("provider_error", ()), monotonic())
        else:
            finished.wait(max(0.0, deadline - monotonic()))
        with self.lock:
            finish(("timeout", ()), monotonic())
            return outcome

    def log_fallback(self, status: Status) -> None:
        with self.lock:
            now = monotonic()
            if now < self.log_after:
                return
            self.log_after = now + LOG_INTERVAL_S
        _LOG.info("Optional explanation fallback: %s", status)


_ATTEMPTS = _ProviderAttempts()


@dataclass(frozen=True)
class Explanation:
    briefing: str
    provenance: Provenance
    status: Status
    mandatory_warnings: tuple[str, ...] = ()
    highlights: tuple[str, ...] = ()
    selected_zone_ids: tuple[str, ...] = ()


_TEXT = {
    "en": {
        "line": "SIMULATION ONLY · {zone}: baseline {before}; scenario {after}.",
        "side": "{people} people, capacity {capacity} ({quality}, {basis})",
        "known": "recent within simulation",
        "stale": "historical",
        "undated": "undated",
        "no_count": "count unavailable",
        "baseline": "fictional baseline",
        "scripted": "scripted value",
        "missing": "unavailable",
        "imported": "imported baseline observation",
        "warning": "SIMULATION ONLY · OVER CAPACITY · {zone}: {people} people, capacity "
                   "{capacity} ({basis}; scenario snapshot).",
    },
    "ro": {
        "line": "DOAR SIMULARE · {zone}: bază {before}; scenariu {after}.",
        "side": "{people} persoane, capacitate {capacity} ({quality}, {basis})",
        "known": "recent în simulare",
        "stale": "istoric",
        "undated": "fără dată",
        "no_count": "număr indisponibil",
        "baseline": "bază fictivă",
        "scripted": "valoare scriptată",
        "missing": "indisponibil",
        "imported": "observație din baza importată",
        "warning": "DOAR SIMULARE · PESTE CAPACITATE · {zone}: {people} persoane, capacitate "
                   "{capacity} ({basis}; instantaneul scenariului).",
    },
}


def _count_fields(state: ZoneState) -> dict:
    return {"people": state.people, "capacity": state.capacity, "quality": state.quality,
            "basis": state.basis}


def _supported(state: ZoneState) -> bool:
    if state.basis not in ("baseline", "scripted"):
        return False
    if state.capacity is not None and (
        type(state.capacity) is not int or not 1 <= state.capacity <= MAX_PEOPLE
    ):
        return False
    if state.people is None:
        return state.quality == "no_count"
    return (type(state.people) is int and 0 <= state.people <= MAX_PEOPLE
            and state.quality in ("known", "stale", "undated"))


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate proposal field")
        result[key] = value
    return result


def _selection(response: bytes, scope: str, facts: dict[str, ZoneImpact]) -> tuple[str, ...]:
    if type(response) is not bytes or len(response) > MAX_RESPONSE_BYTES:
        raise ValueError("expected bounded JSON bytes")
    proposal = json.loads(response.decode("utf-8"), object_pairs_hook=_object)
    if type(proposal) is not dict or set(proposal) != {"scope", "fact_ids"}:
        raise ValueError("unsupported proposal fields")
    ids = proposal["fact_ids"]
    if proposal["scope"] != scope or type(ids) is not list or not 1 <= len(ids) <= MAX_SELECTED:
        raise ValueError("invalid scope or selection size")
    if any(type(fact_id) is not str or fact_id not in facts for fact_id in ids):
        raise ValueError("unknown fact identifier")
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate fact identifier")
    return tuple(ids)


def _highlight(zone: ZoneImpact, language: str) -> str:
    text = _TEXT[language]

    def side(state):
        return text["side"].format(
            people=text["missing"] if state.people is None else state.people,
            capacity=text["missing"] if state.capacity is None else state.capacity,
            quality=text[state.quality], basis=text[state.basis])

    return text["line"].format(zone=quote_identifier(zone.zone_id), before=side(zone.before),
                               after=side(zone.after))


def _warnings(analysis: ImpactAnalysis, language: str) -> tuple[str, ...]:
    text = _TEXT[language]
    context = analysis.provenance.context
    warnings = []
    for zone in sorted(analysis.zones, key=lambda row: row.zone_id):
        state = zone.after
        if (zone.context != context or not _supported(state) or state.quality != "known"
                or state.current is None or state.people is None or state.capacity is None
                or state.people <= state.capacity
                or state.current.over_capacity_by != state.people - state.capacity):
            continue
        basis = "imported" if state.basis == "baseline" and context.baseline_kind == "imported" else state.basis
        warnings.append(text["warning"].format(zone=quote_identifier(zone.zone_id),
                                               people=state.people, capacity=state.capacity,
                                               basis=text[basis]))
    return tuple(warnings)


def explain_crowd(
    analysis: ImpactAnalysis, *, language: Literal["en", "ro"] = "en",
    provider: ExplanationProvider | None = None,
) -> Explanation:
    """Keep the original briefing and optionally attach sourced crowd highlights."""
    if not isinstance(analysis, ImpactAnalysis):
        raise TypeError("expected a Digital Twin ImpactAnalysis")
    briefing = render_impact(analysis, language=language)
    provenance = analysis.provenance
    warnings = _warnings(analysis, language)

    def fallback(status: Status) -> Explanation:
        return Explanation(briefing, provenance, status, mandatory_warnings=warnings)

    if provider is None or isinstance(provider, DisabledProvider):
        return fallback("disabled")
    deadline = monotonic() + PROVIDER_DEADLINE_S
    context = provenance.context
    if (context.provenance != "simulation" or context.baseline_kind != "fictional"
            or not 1 <= len(analysis.zones) <= MAX_FACTS):
        return fallback("insufficient_evidence")
    seen = set()
    facts = {}
    for zone in analysis.zones:
        if (zone.context != context or len(zone.zone_id) > MAX_SOURCE_ID_CHARS or zone.zone_id in seen
                or not (_supported(zone.before) and _supported(zone.after))):
            return fallback("insufficient_evidence")
        seen.add(zone.zone_id)
        if zone.before.people is not None or zone.after.people is not None:
            facts[f"f{len(facts) + 1}"] = zone
    if not facts:
        return fallback("insufficient_evidence")

    scope = uuid4().hex  # Fresh opaque binding, independent of source identifiers.
    request = json.dumps({
        "scope": scope, "kind": "fictional_simulation_crowd",
        "facts": [{"id": fact_id, "before": _count_fields(zone.before),
                   "after": _count_fields(zone.after)} for fact_id, zone in facts.items()],
    }, separators=(",", ":")).encode("utf-8")
    if len(request) > MAX_REQUEST_BYTES:
        return fallback("insufficient_evidence")
    def propose() -> _Outcome:
        response = provider.propose(request)
        if response is None:
            return "unavailable", ()
        try:
            return "accepted", _selection(response, scope, facts)
        except (ValueError, RecursionError):
            return "invalid_proposal", ()

    status, selection = _ATTEMPTS.run(propose, deadline)
    if status != "accepted":
        _ATTEMPTS.log_fallback(status)
        return fallback(status)

    selected = tuple(facts[fact_id] for fact_id in selection)
    return Explanation(briefing, provenance, "accepted", mandatory_warnings=warnings,
                       highlights=tuple(_highlight(zone, language) for zone in selected),
                       selected_zone_ids=tuple(zone.zone_id for zone in selected))
