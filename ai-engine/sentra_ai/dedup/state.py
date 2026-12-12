"""What a message says about how an incident is going. A small, explicit list of
Romanian and English phrases; anything else is simply not recognised.

States: resolved, recovered, escalated, cancelled; "ongoing" for a negated end
or recovery ("not over", "nu s-a terminat"); "unconfirmed" for a question or a
condition. A state never shows that two reports are about the same incident.
"""
import re

_EXPANSIONS = (
    # Auxiliaries only: "can't breathe" is a symptom, not a negation of breathing.
    (re.compile(r"\b(is|are|was|were|has|have|had|do|does|did)n't\b"), r"\1 not"),
    (re.compile(r"\bit's\b"), "it is"),
    (re.compile(r"\b(he|she)'s\b"), r"\1 is"), (re.compile(r"\bn-a\b"), "nu a"),
    (re.compile(r"\bn-au\b"), "nu au"), (re.compile(r"\bnu-i\b"), "nu e"),
)

_PHRASES = {
    "resolved": (
        r"(?:is|are)(?: (?:not|now|yet|finally|still|all))* over"
        r"(?! (?:capacity|the|there|here|to|\d))",
        # A question: "is the fight at gate 8 over?", "fight at gate 8 over?"
        r"over(?! (?:capacity|there|here|\d))(?=[^?]*\?)",
        r"ended", r"resolved", r"rezolvat\w*", r"(?:s-a|s-au) (?:terminat|incheiat)",
        r"(?:e|este|sunt) (?:terminat|incheiat)\w*", r"under control", r"sub control",
        r"fine now", r"e (?:ok|bine) acum", r"(?:power|water) is back",
        r"a revenit (?:curentul|apa)", r"put out", r"extinguished", r"stins\w*",
        r"(?:s-a|s-au) oprit", r"(?:has|have)(?: (?:not|now|yet|already))* stopped(?! breathing)",
    ),
    "recovered": (
        r"recovered", r"(?:si-a|si-au) revenit", r"isi revine", r"improv(?:ed|ing)",
        r"(?:feels|feeling|is)(?: (?:not|much|now))* better(?! to)", r"better now",
        r"(?:se simte|e|este) mai bine(?! sa)", r"breathing again", r"conscious again",
        r"respira din nou",
    ),
    "escalated": (
        r"agrava\w*", r"agraveaza", r"worse(?:n\w*)?", r"deteriora\w*", r"escalat\w*",
        r"se intinde", r"s-a (?:extins|intins)", r"se extinde", r"spreading", r"has spread",
        r"(?:se simte|e|este) mai rau", r"mai grav", r"acum nu mai", r"now not",
        r"stopped breathing", r"a incetat",
    ),
    "cancelled": (
        r"anula\w*", r"cancel\w*", r"false alarm", r"alarma falsa", r"fals alarma",
        r"nu mai (?:e |este )?nevoie", r"no longer (?:needed|need)", r"stand down",
    ),
}
_PATTERNS = [(name, re.compile(rf"\b(?:{phrase})")) for name, phrases in _PHRASES.items()
             for phrase in phrases]

# "s-a terminat apa" is a shortage and "concertul s-a terminat" is not an incident.
_RAN_OUT_OR_SHOW = re.compile(
    r"\b(?:apa|water|gheata|ice|motorina|benzina|combustibil\w*|stocul|mancarea|berea|"
    r"paharele|pansamentele|manusile|oxigenul|hartia|bratarile|bateria|sosul|concert\w*|"
    r"show\w*|setul|tura|shift|programul|spectacolul)\b")
# "generatorul s-a oprit" or "s-au stins luminile" report a failure, not an end.
_EQUIPMENT = re.compile(
    r"\b(?:generator\w*|curent\w*|lumin\w*|becuri\w*|muzica|boxe\w*|ecran\w*|pompa|power|"
    r"lights?|music|screens?|speakers?|pumps?|ventilator\w*)\b")
# A named incident in the clause means the stop is about it, not the equipment.
_INCIDENT_NOUN = re.compile(
    r"\b(?:bataia|bataie|fight|foc\w*|fire|incendiu\w*|criza|seizure|busculada|sangerarea|"
    r"bleeding|furtuna|storm|ploaia|rain)\b")
# "He is over at gate 8" says where someone is; "the fight is over at gate 8" ends it.
_PLACE_FOLLOWS = re.compile(r"\s+(?:at|by|near|in|on|behind|next|with|from)\b")
_PERSON = re.compile(
    r"\b(?:he|she|they|someone|somebody|man|woman|guy|girl|boy|person|victim|child|kid)\b")
_ENDABLE = re.compile(
    r"\b(?:it|everything|situation|incident|fight|brawl|scuffle|fire|seizure|crush|stampede|"
    r"storm|rain|attack|emergency|bataia|foc\w*)\b")
_NEGATOR = re.compile(r"\b(?:not|nu|never)\b")
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_CONDITION = re.compile(r"^\s*(?:daca|if)\b")


def expand(folded: str) -> str:
    for pattern, replacement in _EXPANSIONS:
        folded = pattern.sub(replacement, folded)
    return folded


def _neighbours(clause: str, start: int, end: int, size: int = 2) -> str:
    """The marker with a couple of words on each side."""
    before = _WORD.findall(clause[:start])[-size:]
    after = _WORD.findall(clause[end:])[:size]
    return " ".join([*before, clause[start:end], *after])


def read(folded: str) -> tuple[frozenset[str], str]:
    """(states, text with negated state phrases removed). The cleaned text is
    what negation of incident signs is read from, so "nu e stins focul" does not
    mean there is no fire."""
    states, cleaned = set(), []
    for sentence in re.findall(r"[^.!?]*[.!?]*", expand(folded)):
        unsure = sentence.rstrip().endswith("?") or bool(_CONDITION.match(sentence))
        for clause in re.findall(r"[^,;:]*[,;:]*", sentence):
            removals = []
            for name, pattern in _PATTERNS:
                for match in pattern.finditer(clause):
                    phrase = match.group()
                    near = _neighbours(clause, match.start(), match.end())
                    if re.search(r"terminat|incheiat|ended", phrase) and \
                            _RAN_OUT_OR_SHOW.search(near):
                        continue
                    if re.search(r"stins|oprit|stopped$", phrase) \
                            and _EQUIPMENT.search(clause) and not _INCIDENT_NOUN.search(clause):
                        continue
                    if not unsure and phrase.endswith("over") \
                            and _PLACE_FOLLOWS.match(clause, match.end()):
                        subject = clause[: match.start()]
                        if _PERSON.search(subject):
                            continue  # a location, not a state
                        if not _ENDABLE.search(subject):
                            states.add("unconfirmed")
                            continue
                    preceding = list(_WORD.finditer(clause[: match.start()]))[-4:]
                    negator = next((w for w in preceding if _NEGATOR.fullmatch(w.group())), None)
                    inside = name in ("resolved", "recovered") and _NEGATOR.search(phrase)
                    if unsure:
                        states.add("unconfirmed")
                    elif negator or inside:
                        # A negated worsening says nothing; a negated end means it goes on.
                        if name != "escalated":
                            states.add("ongoing")
                        removals.append((negator.start() if negator else match.start(),
                                         match.end()))
                    else:
                        states.add(name)
            for start, end in sorted(removals, reverse=True):
                clause = clause[:start] + " " + clause[end:]
            cleaned.append(clause)
    return frozenset(states), "".join(cleaned)
