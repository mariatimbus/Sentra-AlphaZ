"""Deterministic text evidence in Romanian, English and mixed messages.

Everything is computed from one message at a time with fixed tables, so a score
never depends on which other candidates are compared. This is lexical matching
with a small synonym list, not semantic understanding.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass

from sentra_ai.dedup import state
from sentra_ai.nlp.normalize import fold

# --- places ------------------------------------------------------------------

# Zone letters are read from the original text, so "zona a fost" is not zone A.
_ZONE = re.compile(r"\b(?i:zona|zone)\s+([A-Z][0-9]{0,2}|[0-9]{1,3})(?![\w-])")
_NUMBERED = (  # matched on folded text
    ("gate", r"(?:poarta|gate)"),
    ("parking", r"(?:parcarea|parking(?: lot)?|car park)"),
    ("tent", r"(?:cortul|cort|tent)"),
)
_NAMED = {
    "main_stage": r"scena (?:principala|mare)|main stage",
    "second_stage": r"scena (?:mica|secundara|a doua)|second stage|small stage",
    "food_court": r"food ?court(?:ul)?",
    "north_entrance": r"intrarea (?:de )?nord|north (?:entrance|gate)",
    "south_entrance": r"intrarea (?:de )?sud|south (?:entrance|gate)",
    "vip": r"(?:cortul|zona) vip|vip (?:tent|area)|(?:la|in) vip",
    "info_point": r"info ?point|punctul de informare|information (?:point|desk)",
    "medical_tent": r"cortul medical|medical tent|first aid tent|cortul de prim ajutor",
    "camping": r"camping(?:ul)?|tabara|campsite",
    "toilets": r"toalete(?:le)?|wc(?:-urile)?|toilets?",
    "bar": r"bar(?:ul)?",
    "lake": r"lac(?:ul)?|lake",
    "bridge": r"pod(?:ul)?|(?:foot)?bridge",
    "merch": r"merch",
    "backstage": r"backstage",
}
_NAMED_RE = {name: re.compile(rf"\b(?:{pattern})\b") for name, pattern in _NAMED.items()}
_NUMBERED_RE = {kind: re.compile(rf"\b{pattern}\s+(\d{{1,3}})\b") for kind, pattern in _NUMBERED}


def places(text: str) -> frozenset[str]:
    """Canonical places a message names, e.g. {"zone:A", "gate:2", "food_court"}."""
    found = {f"zone:{m.group(1)}" for m in _ZONE.finditer(text)}
    folded = fold(text)
    for kind, pattern in _NUMBERED_RE.items():
        found |= {f"{kind}:{m.group(1)}" for m in pattern.finditer(folded)}
    found |= {name for name, pattern in _NAMED_RE.items() if pattern.search(folded)}
    return frozenset(found)


def place_relation(left: frozenset[str], right: frozenset[str]) -> str:
    """"match", "conflict" or "unknown". Different numbers of the same kind, or
    two different named places, conflict. Unlike kinds say nothing: gate 2 may
    be inside zone A."""
    if not left or not right:
        return "unknown"

    def kinds(values):
        out: dict[str, set] = {}
        for value in values:
            kind, _, number = value.partition(":")
            out.setdefault(kind if number else "named", set()).add(number or kind)
        return out

    a, b = kinds(left), kinds(right)
    shared = set(a) & set(b)
    if any(kind != "named" and not a[kind] & b[kind] for kind in shared):
        return "conflict"
    if left & right:
        return "match"
    return "conflict" if "named" in shared else "unknown"


# --- what happened -----------------------------------------------------------

# concept -> (domain, pattern over folded text)
_CONCEPTS = {
    "faint": ("medical", r"lesin\w*|fainted|fainting|passed out|collapsed|inconstient\w*|"
                         r"unconscious|a picat din picioare"),
    "breathing": ("medical", r"respir\w*|breath\w*|se sufoca|astm\w*|asthma|choking|"
                             r"inecat\w*"),
    "cardiac": ("medical", r"infarct|heart attack|chest pain|durere(?:a)? (?:in|de) piept|"
                           r"puls|pulse|cardiac\w*|inima"),
    "bleeding": ("medical", r"sange\w*|bleed\w*|taiat\w*|taietura|cut"),
    "injury": ("medical", r"ranit\w*|injur\w*|fractur\w*|rupt\w*|broke|broken|entorsa|"
                          r"sprain\w*|a cazut|fell|lovit\w*|hurt"),
    "seizure": ("medical", r"convulsi\w*|seizure|epilep\w*"),
    "allergy": ("medical", r"alergi\w*|allerg\w*|epipen|intepat\w*|sting|stung"),
    "heat": ("medical", r"insolat\w*|heat ?stroke|deshidrat\w*|dehydrat\w*"),
    "intoxication": ("medical", r"beat|beata|drunk|supradoz\w*|overdose"),
    "fire": ("fire", r"foc(?:ul)?|incendi\w*|flacar\w*|fire|flames?|arde|burning|fum(?:ul)?|"
                     r"smoke"),
    "gas": ("fire", r"gaz(?:ul)?|gas"),
    "fight": ("security", r"bataie|se bat|fight\w*|brawl|incaierare|se iau la pumni"),
    "theft": ("security", r"furt\w*|furat\w*|hot(?:ul)?|theft|stole\w*|stolen|pickpocket"),
    "weapon": ("security", r"cutit\w*|knife|arma|gun|pistol|weapon"),
    "harassment": ("security", r"hartui\w*|harass\w*|pipai\w*|grop\w*"),
    "lost_child": ("security", r"(?:copil\w*|fetita|baietel\w*) (?:pierdut\w*|disparut\w*|"
                               r"ratacit\w*|singur\w*)|(?:lost|missing) (?:little )?"
                               r"(?:child|kid|girl|boy)|isi cauta (?:mama|copilul|fetita)"),
    "package": ("security", r"(?:rucsac|geanta|pachet|bagaj) (?:abandonat\w*|lasat\w*|"
                            r"suspect\w*)|(?:unattended|abandoned|suspicious) "
                            r"(?:bag|backpack|package)"),
    "crush": ("crowd", r"busculada|imbulzeala|inghesuiala|stampede|crush\w*|strivit\w*|"
                       r"overcrowd\w*|prea multa lume"),
    "power": ("infrastructure", r"curent(?:ul)?|power|electricity|blackout|generator\w*"),
    "water": ("infrastructure", r"apa|water"),
    "flood": ("infrastructure", r"inunda\w*|flood\w*|teava|pipe|leak\w*"),
    "fence": ("infrastructure", r"gard(?:ul)?|fence|barier\w*|barrier"),
    "storm": ("other", r"furtuna|storm|fulger\w*|lightning|vant(?:ul)?|wind"),
    "animal": ("other", r"caine|cainele|dog|sarpe|snake|viesp\w*|wasps?"),
}
_CONCEPT_RE = {name: re.compile(rf"\b(?:{pattern})\b")
               for name, (_, pattern) in _CONCEPTS.items()}
DOMAINS = {name: domain for name, (domain, _) in _CONCEPTS.items()}

_SYNONYMS = (  # applied to folded text before word similarity
    (r"persoana|om|barbat|tip|domn(?:ul)?|man|guy|person|someone|somebody|cineva", "person"),
    (r"femeie|doamna|woman|lady", "woman"),
    (r"fata|tipa|girl", "girl"),
    (r"baiat(?:ul)?|boy", "boy"),
    (r"copil(?:ul)?|child|kid", "child"),
    (r"langa|near|next to|by the", "near"),
    (r"in fata|in front of", "front"),
    (r"ajutor|help", "help"),
    (r"repede|urgent|quick(?:ly)?|asap", "urgent"),
)
_SYNONYM_RE = [(re.compile(rf"\b(?:{pattern})\b"), word) for pattern, word in _SYNONYMS]
_STOPWORDS = frozenset(
    "a o un una the an la pe in din de si and at to of is are was e este sunt am has have "
    "there avem va rog please se s l i it".split())


def concepts(folded: str) -> frozenset[str]:
    return frozenset(name for name, pattern in _CONCEPT_RE.items() if pattern.search(folded))


_NEGATORS = r"(?:nu(?: mai)?|no(?: longer)?|not(?: a| an)?|fara|without|isn't|doesn't)"


# For these, saying it is absent is the incident itself ("no water", "no power").
_ABSENCE_IS_THE_PROBLEM = frozenset({"power", "water"})


def negated_concepts(folded: str) -> frozenset[str]:
    """Concepts that follow a negator within two words, e.g. "nu mai e foc"."""
    return frozenset(
        name for name, pattern in _CONCEPT_RE.items()
        if name not in _ABSENCE_IS_THE_PROBLEM and any(re.search(rf"\b{_NEGATORS}\s+(?:\w+\s+){{0,2}}$", folded[: m.start()])
               for m in pattern.finditer(folded)))


_ANOTHER = re.compile(
    r"\b(?:another|a second|second (?:person|one|case)|one more|additional|"
    r"more (?:people|victims|casualties)|new (?:victim|casualty|person)|"
    r"inca (?:un|o|unul|una|doi|doua|trei)|alt (?:om|caz|baiat|barbat|tip|copil)|"
    r"alti|alte|alta (?:persoana|fata|femeie|victima)|a doua (?:persoana|fata|victima)|"
    r"(?:o|un) (?:nou|noua) (?:victima|caz|ranit))\b")

# --- who and how many ----------------------------------------------------------

_NUMBERS = {"unu": 1, "un": 1, "una": 1, "o": 1, "one": 1, "doi": 2, "doua": 2, "two": 2,
            "trei": 3, "three": 3, "patru": 4, "four": 4, "cinci": 5, "five": 5, "a": 1}
_PEOPLE = (r"(?:persoane|persoana|oameni|om|baieti|baiat|fete|fata|tipi|tip|copii|copil|"
           r"barbat|femeie|people|persons?|guys?|man|men|woman|women|girls?|boys?|kids?|"
           r"child|children|casualt(?:y|ies)|raniti|ranit)")
_COUNT = re.compile(rf"\b(\d{{1,3}}|{'|'.join(_NUMBERS)})\s+{_PEOPLE}\b")
_GENDER = {
    "male": r"barbat\w*|baiat\w*|domn(?:ul)?|tip(?:ul)?|man|boy|guy|male|his|he",
    "female": r"femei\w*|doamna|tipa|o fata|fata (?:de|cu|care|e|nu|are)|tanara|woman|girl|"
              r"lady|female|her|she",
}
_AGE = {
    "child": r"copil\w*|fetita|baietel\w*|bebe\w*|child|children|kid|baby|toddler",
    "teen": r"adolescent\w*|teen\w*",
    "elderly": r"batran\w*|in varsta|elderly|old (?:man|woman|lady)",
}
_CLOTHES = r"(?:tricou\w*|rochi\w*|sapca|geaca|bluza|hanorac|t-?shirt|shirt|dress|cap|jacket|hoodie)"
_COLOURS = {
    "red": r"rosu|rosie|red", "blue": r"albastr\w+|blue", "green": r"verde|green",
    "yellow": r"galben\w*|yellow", "black": r"negru|neagra|black", "white": r"alb|alba|white",
}


def _groups(folded: str, table: dict[str, str]) -> frozenset[str]:
    return frozenset(name for name, pattern in table.items()
                     if re.search(rf"\b(?:{pattern})\b", folded))


@dataclass(frozen=True)
class TextEvidence:
    folded: str
    tokens: tuple[str, ...]
    places: frozenset[str]
    concepts: frozenset[str]
    negated: frozenset[str]
    changes: frozenset[str]
    another: bool
    counts: frozenset[int]
    genders: frozenset[str]
    ages: frozenset[str]
    colours: frozenset[str]


def analyse(text: str) -> TextEvidence:
    folded = fold(text).replace("’", "'")
    canonical = folded
    for pattern, word in _SYNONYM_RE:
        canonical = pattern.sub(word, canonical)
    for name, pattern in _CONCEPT_RE.items():
        canonical = pattern.sub(f"c_{name}", canonical)
    tokens = tuple(t for t in re.findall(r"[a-z0-9_]+", canonical) if t not in _STOPWORDS)
    colours = frozenset(
        name for name, pattern in _COLOURS.items()
        if re.search(rf"\b{_CLOTHES} (?:\w+ ){{0,1}}(?:{pattern})\b|"
                     rf"\b(?:{pattern}) {_CLOTHES}\b|\bin (?:{pattern})\b", folded))
    counts = frozenset(
        int(m.group(1)) if m.group(1).isdigit() else _NUMBERS[m.group(1)]
        for m in _COUNT.finditer(folded))
    changes, cleaned = state.read(folded)
    return TextEvidence(
        folded, tokens, places(text), concepts(folded), negated_concepts(cleaned),
        changes,
        bool(_ANOTHER.search(folded)), counts, _groups(folded, _GENDER),
        _groups(folded, _AGE), colours)


# --- similarity ----------------------------------------------------------------

def _cosine(left: Counter, right: Counter) -> float:
    if not left or not right:
        return 0.0
    dot = sum(v * right[k] for k, v in left.items())
    return dot / math.sqrt(sum(v * v for v in left.values())
                           * sum(v * v for v in right.values()))


def normalized_text(folded: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", folded))


def similarity(left: TextEvidence, right: TextEvidence) -> float:
    """Mean of word cosine (synonyms folded) and character 3-gram cosine."""
    def grams(evidence):
        text = f" {normalized_text(evidence.folded)} "
        return Counter(text[i : i + 3] for i in range(len(text) - 2))

    words = _cosine(Counter(left.tokens), Counter(right.tokens))
    return min(1.0, (words + _cosine(grams(left), grams(right))) / 2)
