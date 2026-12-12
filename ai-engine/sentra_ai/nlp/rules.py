"""Deterministic Romanian, English and mixed-language analysis for /analyze."""
import re
import uuid
from dataclasses import dataclass

from sentra_ai.dispatch.policy import Policy
from sentra_ai.nlp.normalize import fold
from sentra_ai.schemas import AiAnalysis, Message

MODEL_VERSION = "rules-0.3"
_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "sentra-ai/analysis")
LEVEL = {"low": 0, "normal": 1, "urgent": 2, "critical": 3}


@dataclass(frozen=True)
class Signal:
    category: str | None  # None: asks for help without saying what kind
    priority: str
    pattern: re.Pattern


def _signal(category: str | None, priority: str, *terms: str) -> Signal:
    # Terms are regular expressions matched against folded (diacritic-free) text.
    return Signal(category, priority, re.compile(rf"\b(?:{'|'.join(terms)})\b"))


SOS_SIGNAL = _signal(None, "critical", r"sos")

SIGNALS = (
    _signal("medical", "critical",
            r"inconstienta?", r"nu (?:mai )?respira", r"infarct", r"atac de cord",
            r"unconscious", r"not breathing", r"heart attack", r"overdose", r"supradoza"),
    _signal("medical", "urgent",
            r"medic", r"medici", r"medicala?", r"ambulanta", r"paramedic", r"prim ajutor",
            r"lesinat[a]?", r"sange", r"sangereaza", r"sangerare", r"ranit[a]?", r"raniti",
            r"fractura", r"convulsii", r"epilepsie", r"reactie alergica",
            r"ambulance", r"first aid", r"fainted", r"bleeding", r"injured", r"injury",
            r"seizure", r"allergic reaction"),
    _signal("security", "critical",
            r"cutit", r"arma", r"pistol", r"knife", r"gun", r"weapon"),
    _signal("security", "urgent",
            r"bataie", r"se bat", r"agresiune", r"agresiva?", r"agresor", r"furt", r"furat[a]?",
            r"hotul", r"hartuire", r"amenintare", r"amenintat[a]?",
            r"fight", r"fighting", r"assault", r"theft", r"stolen", r"harassment",
            r"threat", r"threatening", r"aggressive"),
    _signal("fire_safety", "critical",
            r"incendiu", r"foc", r"flacari", r"explozie", r"scurgere de gaz",
            # Fire-related nouns alone provide no evidence of an active fire.
            # rule_context separately matches hazards and responder requests.
            r"fire(?!\s+(?:exits?|teams?|crews?|extinguishers?|marshals?|lanes?|drills?|"
            r"departments?|brigades?|stations?|safety|assembly)\b)", r"flames", r"explosion", r"gas leak"),
    _signal("fire_safety", "urgent",
            r"fum", r"arde", r"scantei", r"smoke", r"burning", r"sparks"),
    _signal("crowd", "critical",
            r"busculada", r"stampede", r"crowd crush", r"crushed", r"strivit[a]?", r"striviti"),
    _signal("crowd", "urgent",
            r"imbulzeala", r"inghesuiala", r"aglomeratie", r"overcrowd(?:ed|ing)"),
    _signal("infrastructure", "urgent",
            r"pana de curent", r"fara curent", r"power outage", r"no power",
            r"inundatie", r"flooding", r"scena instabila", r"unstable stage"),
    _signal("infrastructure", "normal",
            r"gard(?:ul)? (?:a )?cazut", r"broken fence", r"fence (?:is )?down",
            r"teava sparta", r"water leak", r"cablu(?:ri)? (?:rupt|expus)[e]?",
            r"exposed cable"),
    _signal("logistics", "normal",
            r"fara apa", r"nu mai avem apa", r"nevoie de apa", r"provizii",
            r"out of water", r"need water", r"supplies", r"running low"),
    SOS_SIGNAL,
    _signal(None, "urgent",
            r"ajutor", r"ajutati", r"urgenta", r"urgent", r"accident", r"pericol",
            r"prabusit[a]?",
            # An offer of help is not a request for it.
            r"(?<!can i )(?<!can we )(?<!may i )(?<!may we )help", r"emergency", r"danger", r"collapsed"),
)

# Verbatim zone mentions only. The identifier must be an uppercase letter or a
# number, so that Romanian "zona a fost ..." is not read as zone A.
_ZONE = re.compile(r"\b(?i:zona|zone)\s+(?:[A-Z][0-9]{0,2}|[0-9]{1,3})(?![\w-])")


def extract_zone(text: str) -> str | None:
    """Return the single zone mentioned, or None if there is none or more than one."""
    mentions = {fold(match.group()).split()[-1]: match.group() for match in _ZONE.finditer(text)}
    return next(iter(mentions.values())) if len(mentions) == 1 else None


def match_signals(folded: str) -> list[Signal]:
    return [signal for signal in SIGNALS if signal.pattern.search(folded)]


def highest_priority(reporter: str, signals: list[Signal]) -> str:
    return max([reporter, *(signal.priority for signal in signals)], key=LEVEL.__getitem__)


def build_analysis(
    message: Message,
    policy: Policy,
    created_at: str,
    *,
    model_version: str,
    is_incident: bool,
    category: str | None,
    priority: str,
    notes: list[str],
    location: str | None,
) -> AiAnalysis:
    """Assemble the contract response shared by the rules and the model."""
    missing = []
    if is_incident:
        if category is None:
            missing.append("category")
        if location is None:
            missing.append("location")

    # Same message content and analysis version give the same analysis id.
    identity = "\x1f".join(
        [message.event_id.lower(), message.id.lower(), model_version,
         message.priority, message.body]
    )
    return AiAnalysis(
        id=str(uuid.uuid5(_ID_NAMESPACE, identity)),
        event_id=message.event_id,
        source_message_id=message.id,
        is_incident=is_incident,
        category=category,
        priority_suggestion=priority,
        reported_location=location,
        recommended_department=policy.departments.get(category) if category else None,
        missing_fields=missing,
        explanation=" ".join(notes),
        confidence=None,
        requires_human_review=True,
        model_version=model_version,
        created_at=created_at,
    )


def analyze_message(message: Message, policy: Policy, created_at: str) -> AiAnalysis:
    from sentra_ai.nlp.rule_context import assess

    evidence = assess(message.body)
    matched = evidence.signals
    categories = sorted({signal.category for signal in matched if signal.category})
    reporter_flagged = message.priority in ("critical", "urgent")
    is_incident = bool(matched) or reporter_flagged
    priority = highest_priority(message.priority, matched)
    if is_incident and evidence.urgent and LEVEL[priority] < LEVEL["urgent"]:
        priority = "urgent"
    category = categories[0] if len(categories) == 1 else None

    notes = []
    if matched:
        found = ", ".join(categories) or "general help request"
        notes.append(f"RULE_MATCH: active incident wording ({found}).")
    if reporter_flagged:
        notes.append(f"REPORTER_PRIORITY: sender marked the message {message.priority}.")
    if evidence.context_filtered:
        notes.append("CONTEXT: explicit cancellation, negation, drill or hypothetical wording.")
    if evidence.culinary:
        notes.append("CULINARY_CONTEXT: a direct reference to sauce was ignored.")
    if evidence.sos:
        notes.append("SOS: possible distress signal kept for immediate review.")
    if not is_incident:
        notes.append(
            "NO_RULE_MATCH: no active incident signal found; this is not evidence that "
            "the situation is safe."
        )
    elif len(categories) > 1:
        notes.append("CATEGORY_CONFLICT: several categories match, so none is suggested.")
    elif category is None:
        notes.append("CATEGORY_UNDETERMINED: the text does not state the kind of incident.")
    if priority != message.priority:
        reason = "explicit urgency or incident wording" if evidence.urgent else "incident wording"
        notes.append(f"PRIORITY_RAISED: {reason} suggests {priority}.")
    notes.append("RULES_ONLY: advisory result; verify the original report.")

    return build_analysis(
        message, policy, created_at, model_version=MODEL_VERSION, is_incident=is_incident,
        category=category, priority=priority, notes=notes, location=evidence.location,
    )
