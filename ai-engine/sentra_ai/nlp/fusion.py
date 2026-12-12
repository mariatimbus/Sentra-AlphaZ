"""Documented policy that combines classifier output with keyword evidence.

`decide` is pure, so the same code runs at request time, during threshold
selection and during evaluation. The module does not import scikit-learn.

Keywords never change a model score. They decide which thresholds apply and
whether a category is allowed at all.
"""
import re
from dataclasses import asdict, dataclass

from sentra_ai.dispatch.policy import Policy
from sentra_ai.nlp.features import scoped_tokens
from sentra_ai.nlp.normalize import fold
from sentra_ai.nlp.rules import (
    SOS_SIGNAL, Signal, build_analysis, extract_zone, highest_priority, match_signals,
)
from sentra_ai.schemas import AiAnalysis, Message

FUSION_VERSION = "fusion-2"
UNCERTAIN_CEILING = 0.65
NONE_CLASS = "none"  # "no category" output of the 8-class or two-stage category models
_FLAGGED = ("critical", "urgent")

# "sos" is also the Romanian word for sauce. Only a direct culinary
# construction counts; capitalization is never used.
_FOOD = (
    r"(?:rosii|usturoi|iaurt|maioneza|mustar|ketchup|branza|ciuperci|soia|burgeri?|burgerii"
    r"|cartofi|cartofii|paste|pizza|shaorma|kebab|friptura|salata|hot ?dog|gratar|nachos)"
)
_CULINARY_SOS = re.compile(
    rf"\bsos (?:de|pentru) {_FOOD}\b|\bsos (?:picant|iute|dulce|barbecue|tzatziki)\b"
)


def _strong(*terms: str) -> re.Pattern:
    return re.compile(rf"\b(?:{'|'.join(terms)})\b")


# Phrases that name the incident itself. Everything else is weak evidence.
STRONG_EVIDENCE = {
    "medical": _strong(
        r"lesinat[a]?", r"inconstienta?", r"nu (?:mai )?respira", r"sangereaza", r"sangerare",
        r"infarct", r"atac de cord", r"convulsii", r"epilepsie", r"reactie alergica",
        r"fractura", r"supradoza", r"fainted", r"unconscious", r"not breathing", r"bleeding",
        r"heart attack", r"seizure", r"allergic reaction", r"overdose"),
    "security": _strong(
        r"bataie", r"se bat", r"agresiune", r"furt", r"furat[a]?", r"hartuire", r"amenintare",
        r"amenintat[a]?", r"assault", r"fight", r"fighting", r"theft", r"stolen",
        r"harassment"),
    "fire_safety": _strong(
        r"incendiu", r"flacari", r"explozie", r"scurgere de gaz", r"gas leak", r"flames",
        r"explosion"),
    "crowd": _strong(
        r"busculada", r"imbulzeala", r"inghesuiala", r"stampede", r"crowd crush",
        r"overcrowd(?:ed|ing)"),
    "infrastructure": _strong(
        r"pana de curent", r"fara curent", r"power outage", r"no power", r"inundatie",
        r"flooding", r"scena instabila", r"unstable stage", r"gard(?:ul)? (?:a )?cazut",
        r"broken fence", r"fence (?:is )?down", r"teava sparta", r"water leak"),
    "logistics": _strong(
        r"fara apa", r"nu mai avem apa", r"nevoie de apa", r"out of water", r"need water"),
}


@dataclass(frozen=True)
class Thresholds:
    t_low: float  # at or above: incident
    t_override: float  # strictly below: the model may overrule weak keywords
    category_score: float
    category_margin: float
    # Used only with FusionOptions.weak_conflict, when a weak keyword names
    # another category than the model: both must be at least the plain ones.
    conflict_score: float = 1.0
    conflict_margin: float = 1.0


@dataclass(frozen=True)
class FusionOptions:
    """Policy switches measured by ablation. All off is the M3.2-A policy."""
    weak_conflict: bool = False  # F1: a weak keyword of another category need not veto
    negation_scope: bool = False  # F2: weak keywords in a negation/drill scope are ignored
    multi_category_null: bool = False  # F4: two categories above threshold give none

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Prediction:
    # None: the intent model knows no feature of the text.
    incident: float | None
    # Empty: the category model knows no feature of the text. May contain NONE_CLASS.
    categories: dict[str, float]


@dataclass(frozen=True)
class Decision:
    is_incident: bool
    category: str | None
    priority: str
    notes: list[str]


def _negated(signal: Signal, folded: str, starts: dict[int, str]) -> bool:
    """True if every match of the signal starts inside a negation or drill scope."""
    matches = list(signal.pattern.finditer(folded))
    return bool(matches) and all(starts.get(m.start(), "") for m in matches)


def keyword_evidence(
    body: str, priority: str, options: FusionOptions = FusionOptions()
) -> tuple[list[Signal], bool]:
    """Keyword signals, with `sos` removed only when it is clearly about sauce and,
    with negation_scope, weak signals removed when they are negated. Critical
    signals, including any non-culinary `sos`, are never removed by negation."""
    folded = fold(body)
    signals = match_signals(folded)
    culinary = (
        signals == [SOS_SIGNAL]
        and priority not in _FLAGGED
        and len(re.findall(r"\bsos\b", folded)) == len(_CULINARY_SOS.findall(folded))
    )
    if culinary:
        return [], True
    if options.negation_scope:
        starts = {token.start: token.scope for token in scoped_tokens(folded)}
        signals = [s for s in signals
                   if s.priority == "critical" or not _negated(s, folded, starts)]
    return signals, False


def weak_only(signals: list[Signal]) -> bool:
    return bool(signals) and all(signal.priority != "critical" for signal in signals)


def ranked_categories(prediction: Prediction) -> list[tuple[str, float]]:
    return sorted(prediction.categories.items(), key=lambda item: (-item[1], item[0]))


def model_category(prediction: Prediction, thresholds: Thresholds,
                   score: float | None = None, margin: float | None = None) -> str | None:
    """The model's category if it is confident enough; NONE_CLASS never counts."""
    ranked = ranked_categories(prediction)
    if not ranked or ranked[0][0] == NONE_CLASS:
        return None
    (best, top), runner_up = ranked[0], ranked[1][1] if len(ranked) > 1 else 0.0
    score = thresholds.category_score if score is None else score
    margin = thresholds.category_margin if margin is None else margin
    return best if top >= score and top - runner_up >= margin else None


def _several_model_categories(prediction: Prediction, thresholds: Thresholds) -> bool:
    real = [value for name, value in ranked_categories(prediction) if name != NONE_CLASS]
    return len(real) >= 2 and real[1] >= thresholds.category_score


def choose_category(
    body: str, signals: list[Signal], prediction: Prediction, thresholds: Thresholds,
    options: FusionOptions,
) -> tuple[str | None, str]:
    keyword_categories = {signal.category for signal in signals if signal.category}
    if len(keyword_categories) >= 2:
        return None, "CATEGORY_CONFLICT: keywords point to several categories."
    if options.multi_category_null and _several_model_categories(prediction, thresholds):
        return None, "CATEGORY_CONFLICT: the model sees several categories."
    folded = fold(body)
    strong = {c for c in keyword_categories
              if c in STRONG_EVIDENCE and STRONG_EVIDENCE[c].search(folded)}
    suggested = model_category(prediction, thresholds)
    if suggested and keyword_categories <= {suggested}:
        return suggested, f"MODEL_CATEGORY: {suggested}."
    if suggested:
        # One keyword category that differs from the model's.
        if (options.weak_conflict and not strong
                and model_category(prediction, thresholds, thresholds.conflict_score,
                                   thresholds.conflict_margin)):
            return suggested, (f"MODEL_CATEGORY: {suggested}; a weaker keyword suggested "
                               f"{next(iter(keyword_categories))}.")
        return None, "CATEGORY_CONFLICT: model and keywords disagree."
    if strong and strong == keyword_categories:
        category = next(iter(strong))
        return category, f"RULE_CATEGORY: explicit wording for {category}."
    return None, "CATEGORY_UNDETERMINED: not enough evidence for a category."


def decide(
    body: str, priority: str, prediction: Prediction, thresholds: Thresholds,
    options: FusionOptions = FusionOptions(),
) -> Decision:
    signals, culinary = keyword_evidence(body, priority, options)
    score = prediction.incident
    model_says = score is None or score >= thresholds.t_low
    notes = []
    if culinary:
        notes.append("CULINARY_SOS: 'sos' refers to food here.")
    if options.negation_scope and len(signals) < len(keyword_evidence(body, priority)[0]):
        notes.append("NEGATED_KEYWORD: a keyword in a negation or drill context was not "
                     "counted.")

    # Incident decision, in the documented order.
    if priority in _FLAGGED:
        is_incident = True
        notes.append(f"REPORTER_PRIORITY: sender marked the message {priority}.")
    elif any(signal.priority == "critical" for signal in signals):
        is_incident = True
        if not model_says:
            notes.append("RULE_OVERRIDE: a critical keyword outweighs the model.")
    elif model_says:
        is_incident = True
    elif signals:
        is_incident = score >= thresholds.t_override
        notes.append(
            "WEAK_KEYWORD_KEPT: the model disagrees but not strongly enough to dismiss."
            if is_incident else
            "MODEL_OVERRIDES_KEYWORD: the model reads the context as no incident."
        )
    else:
        is_incident = False

    if score is None:
        notes.append("MODEL_UNCERTAIN: the text has no feature known to the model.")
    elif is_incident and thresholds.t_low <= score < UNCERTAIN_CEILING:
        notes.append("MODEL_UNCERTAIN: weak model support for an incident; please verify.")
    notes.append(
        "MODEL_INTENT: incident." if model_says else "MODEL_INTENT: no incident."
    )

    category = None
    if is_incident:
        category, note = choose_category(body, signals, prediction, thresholds, options)
        notes.append(note)
    else:
        notes.append("NO_INCIDENT: this is not evidence that the situation is safe.")

    # A dismissed message keeps the sender's priority.
    suggested_priority = highest_priority(priority, signals) if is_incident else priority
    if suggested_priority != priority:
        notes.append(f"PRIORITY_RAISED: keywords suggest {suggested_priority}.")
    notes.append("MODEL_ASSISTED: trained on synthetic data; verify before acting.")
    return Decision(is_incident, category, suggested_priority, notes)


def analyze_with_model(
    message: Message,
    prediction: Prediction,
    thresholds: Thresholds,
    policy: Policy,
    created_at: str,
    model_version: str,
    options: FusionOptions = FusionOptions(),
) -> AiAnalysis:
    decision = decide(message.body, message.priority, prediction, thresholds, options)
    return build_analysis(
        message, policy, created_at, model_version=model_version,
        is_incident=decision.is_incident, category=decision.category,
        priority=decision.priority, notes=decision.notes, location=extract_zone(message.body),
    )
