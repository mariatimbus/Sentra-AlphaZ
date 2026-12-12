"""Narrow context and explicit location cues for the active rules engine."""
import re
from dataclasses import dataclass

from sentra_ai.nlp.normalize import fold
from sentra_ai.nlp.rules import SIGNALS, SOS_SIGNAL, Signal, _signal


# Not preceded by a negation ("don't need a doctor", "nu mai avem nevoie de").
_REQUEST = r"(?<!n't )(?<!not )(?<!no )(?<!nu )(?<!nu mai )(?<!longer )(?<!need to )"
# Planning talk about staff is not an incident.
_NOT_ROUTINE = (r"(?!\s+(?:pass(?:es)?|badges?|briefing|check|code|shift|schedule|plan|tape|"
                r"fence|vests?)\b)(?![^.!?]*\b(?:schedule|shift|rota|tomorrow|next week|"
                r"maine|tura|saptamana viitoare|program(?:ul)?)\b)")

_EXTRA_SIGNALS = (
    _signal("medical", "critical", r"nu (?:mai )?are puls", r"no pulse", r"cardiac arrest",
            r"se sufoca", r"choking", r"can(?:not|'t) breathe", r"nu poate respira",
            r"fara puls", r"se ineaca", r"s-a inecat", r"drowning", r"drowned",
            r"electrocutat[a]?", r"electrocuted", r"electric shock"),
    _signal("medical", "urgent", r"(?:a|s-a) prabusit (?:o persoana|un om|cineva)",
            r"(?:someone|a (?:person|man|woman)) (?:has )?collapsed",
            r"(?:a )?pierdut cunostinta", r"passed out", r"s-a lovit", r"head injury",
            r"nu se (?:mai )?trezeste", r"won't wake up", r"heatstroke",
            r"(?:respira|respiratie) greu", r"shortness of breath", r"lesin", r"sangele"),
    _signal("security", "critical", r"cutitul", r"injunghiat[a]?", r"stabbed", r"stabbing"),
    _signal("security", "urgent", r"copil(?:ul)? (?:pierdut|disparut)", r"fetita fara parinti",
            r"lost (?:child|kid)", r"missing (?:child|kid)", r"nu (?:isi|i-si) gaseste parintii",
            r"se lovesc", r"s-au luat la bataie", r"being followed", r"trying to break in"),
    _signal("fire_safety", "critical", r"miros (?:puternic )?de gaz", r"smell(?:s)? (?:of )?gas",
            r"on fire", r"focul", r"incendiul"),
    _signal("fire_safety", "urgent", r"fumega", r"fum dens", r"afumare", r"smoke coming",
            r"fumul"),
    _signal("crowd", "critical", r"oamenii sunt striviti", r"people (?:are )?being crushed"),
    _signal("crowd", "urgent", r"lumea (?:se impinge|se inghesuie)", r"oamenii se imping",
            r"crowd (?:is )?(?:surging|pushing)", r"people (?:are )?pushing",
            r"(?:capacitatea|limita de capacitate) .{0,35}(?:depasita|depasit)",
            r"over capacity", r"iesirea (?:este |e )?blocata", r"blocked exit"),
    _signal("infrastructure", "urgent", r"no electricity", r"lost power",
            r"s-a luat curentul", r"curentul a picat", r"generatorul (?:s-a oprit|a cedat)",
            r"generator (?:has )?(?:failed|stopped)", r"apa curge din teava",
            r"gardul (?:s-a prabusit|a fost daramat)", r"fence (?:has )?collapsed"),
    # M3.10-B1: injury and breathing wording.
    _signal("medical", "critical", r"can(?:'t| ?not|t) get (?:any )?air", r"cant breathe",
            r"struggling to breathe", r"nu (?:mai )?pot (?:sa )?respir[a]?",
            r"nu (?:mai )?poate sa respire",
            r"nu (?:mai )?(?:are|am) aer(?!\s+(?:conditionat|proaspat))",
            r"anaphylaxis", r"anaphylactic", r"soc anafilactic"),
    _signal("medical", "urgent",
            r"(?:(?<=is )|(?<=are )|(?<=got )|(?<=been )|(?<=badly )|(?<=he's )|(?<=she's ))hurt",
            r"lots of blood", r"(?:losing|loses|lost) (?:a lot of )?blood", r"blood everywhere",
            r"covered in blood", r"coughing (?:up )?blood"),
    # A request for responders: an incident, with no category or severity inferred.
    _signal(None, "urgent",
            *(_REQUEST + who for who in (
                r"(?:need|send|call|get) (?:(?:a|the|some|more) )?"
                r"(?:medics|paramedics|doctor|security|police|firefighters|fire (?:brigade|"
                r"department|team|crew|marshal))" + _NOT_ROUTINE,
                r"(?:avem nevoie de|trimite(?:ti)?|chemati|sunati(?: la)?|trebuie) "
                r"(?:(?:un|o|pe) )?(?:doctor(?:ul)?|pompierii?|politia|politie|jandarmii|"
                r"paza|securitatea)" + _NOT_ROUTINE,
            )),
            r"(?:medics|paramedics|doctor|police|firefighters|fire (?:team|crew|department|brigade|marshal)) "
            r"(?:needed|now|asap|urgently)" + _NOT_ROUTINE),
    _signal("crowd", "urgent", r"(?:fire exit (?:is )?blocked|blocked fire exit)"),
    _signal("infrastructure", "urgent",
            r"fire (?:lane|assembly point) (?:is )?blocked",
            r"blocked fire (?:lane|assembly point)"),
    _signal("fire_safety", "urgent", r"fire safety hazard",
            r"fire extinguisher (?:is )?broken", r"broken fire extinguisher"),
    # A response crew reported short of people: no category or severity inferred.
    _signal(None, "normal",
            r"fire (?:team|crew)(?:-ul)?(?: de serviciu)? (?:(?:is|e|este) )?(?:incomplete?|"
            r"understaffed|short-staffed|(?:one|two|three|[0-9]+) short|"
            r"missing (?:one|two|three|[0-9]+))"),
    _signal("logistics", "normal", r"(?:am ramas|suntem) fara (?:apa|truse medicale|bandaje)",
            r"out of (?:drinking water|bandages|medical supplies|first aid kits)",
            r"mai trebuie (?:apa|bandaje|truse medicale)"),
    _signal("other", "urgent", r"(?:vine|se apropie) o (?:furtuna|vijelie)",
            r"severe storm", r"lightning (?:nearby|strike)", r"descarcari electrice",
            r"caine agresiv", r"aggressive dog", r"roi de albine", r"swarm of bees"),
    _signal(None, "urgent", r"(?:trimite(?:ti)?|chemati) (?:pe )?cineva (?:acum|repede|urgent)",
            r"send (?:someone|help) (?:now|asap)", r"something is (?:very )?wrong",
            r"ceva nu e in regula", r"veniti (?:repede|urgent)", r"come (?:quickly|asap)"),
)

# Recognize formatted distress signals before clause parsing.
_SOS = re.compile(r"\bs[.\s-]+o[.\s-]+s\b")
_SAUCE = re.compile(
    r"\bsos (?:(?:de|pentru) (?:rosii|usturoi|iaurt|soia|branza|burger(?:i|ii)?|"
    r"cartofi(?:i)?|paste|pizza|shaorma|kebab|salata|nachos)|picant|iute|dulce|barbecue)\b"
)
_CLAUSES = re.compile(r"[.!?;\n]+|\b(?:dar|insa|totusi|but|however|yet)\b")
_INACTIVE_CLAUSE = re.compile(
    r"^(?:daca|if|suppose|what if|in caz ca|in case (?:of|there is)|"
    r"simulare(?: de)?|exercitiu(?: de)?|drill(?: scenario)?|"
    r"(?:este|e|doar) (?:doar )?(?:un )?exercitiu|"
    r"(?:this is|it's) (?:just )?a drill|"
    r"for (?:the |a )?drill|pentru (?:un )?exercitiu)\b"
)
_CONDITIONAL = re.compile(r"^(?:daca|if|suppose|what if|in caz ca|in case (?:of|there is))\b")
_CONTACT_INTRO = re.compile(
    r"^(?:daca (?:ma auziti|(?:nu )?veniti(?: repede)?)|"
    r"if (?:someone can hear me|you can(?: hear me)?)|"
    # Help not arriving is a contingency; a present-tense report may follow it.
    r"daca nu (?:vine|ajunge) (?:nimeni|ambulanta|medicul)(?: repede)?|"
    r"if (?:nobody|no one|help|the ambulance) (?:comes|arrives)|"
    r"if you (?:don't|do not) come(?: now| quickly)?)\s*,\s*"
)
_CURRENT_REPORT = re.compile(
    r"^(?:please come,\s*)?(?:(?:moare,\s*)?nu (?:mai )?respira|(?:e|este) foc|"
    r"(?:he|she|someone|(?:a|the) (?:man|woman|person|girl|boy)) is "
    r"(?:not breathing|bleeding|choking|unconscious)|"
    r"(?:omul|un om|cineva|el|ea|fata|baiatul|copilul|femeia|barbatul|o persoana) "
    r"(?:sangereaza|(?:nu (?:mai )?respira)|se sufoca|e inconstienta?|are convulsii))\b"
)
_MISSING_AID = _signal(
    None, "normal",
    r"nu (?:avem|(?:e|este|exista) (?:niciun|nici un|nicio|nici o)) (?:medic|doctor|ambulanta)",
    r"(?:we have|there is) no (?:medic|doctor|paramedic|ambulance)",
)
_FIRST_AID_SITE = re.compile(r"^ (?:tent|station|point|post)\b")
_NEGATED_PREFIX = re.compile(
    r"(?:\bnu (?:mai )?(?:e|este|avem|exista|era|a fost)(?: (?:nevoie de|niciun|nicio|nici o|"
    r"nici un|un|o))?|\b(?:no|not a|not an|no longer need|don'?t need|do not need|"
    r"there (?:is|was) no|no one (?:is|was|got|has been)|nobody (?:is|was|got|has been)|"
    r"don'?t (?:send|call)(?: (?:an?|the))?|do not (?:send|call)(?: (?:an?|the))?|false alarm (?:for|about)))\s+$"
)
_INACTIVE_SUFFIX = re.compile(
    r"^\s+(?:(?:team|crew)\s+)?(?:(?:a fost|e|este|was|is)\s+)?(?:fals[a]?|false alarm|drill|"
    r"anulat[a]?|cancelled|canceled|rezolvat[a]?|resolved|stins|put out|"
    r"(?:has been|was) (?:extinguished|put out)|"
    r"(?:s-a|has been)\s+(?:oprit|stins|terminat|rezolvat|ended|resolved|put out)|"
    # "over" ends something only when it does not point to a place ("over there").
    r"(?:is )?over(?=\s*(?:$|[)\"'-]|(?:now|already|thanks|thank you)\b|and (?:everyone|everything)\b))|"
    r"(?:is )?no longer needed|nu mai e nevoie)\b"
)
_ACTUAL = re.compile(r"\b(?:(?:real|actual) (?:emergency|incident|(?:fall )?injury)|"
                     r"emergency right now|urgenta reala|incident real|acum e real|"
                     r"nu e exercitiu|not a drill)\b")
_URGENCY = re.compile(r"\b(?:urgent|urgenta|urgently|asap|imediat|immediately|repede|quickly|"
                      r"right now|de urgenta|fara intarziere)\b")
# Some patterns describe a hazard by explicitly stating what is absent.
_ABSENCE_HAZARD = re.compile(r"^(?:no (?:power|electricity|pulse)|not breathing|nu .*|"
                              r"fara (?:apa|curent|puls))$")

_LOCATION = re.compile(
    r"\b(?:(?P<zone>(?i:zona|zone))\s+(?P<zid>[A-Z][0-9]{0,2}|[0-9]{1,3})|"
    r"(?P<gate>(?i:poarta|gate))\s+(?P<gid>[A-Z][0-9]{0,2}|[0-9]{1,3})|"
    r"(?i:(?P<main>scena principal[ăa]|main stage)|(?P<small>scena mic[ăa]|second stage)|"
    r"(?P<north>intrarea (?:de )?nord|north entrance)|"
    r"(?P<south>intrarea (?:de )?sud|south entrance)|"
    r"(?P<food>food court)|(?P<vip>cortul vip|vip tent)|"
    r"(?P<info>punctul de informare|info(?:rmation)? point)))(?![\w-])"
)
_CONTINUED_LOCATION = re.compile(r"\s*(?:/|&|\b(?i:and|or|[sșş]i|sau)\b)\s*"
                                 r"(?:[A-Z][0-9]{0,2}|[0-9]{1,3})(?![\w-])")


def _location(text: str) -> str | None:
    mentions = {}
    for match in _LOCATION.finditer(text):
        if match["zone"] or match["gate"]:
            key = ("zone", match["zid"]) if match["zone"] else ("gate", match["gid"])
            if _CONTINUED_LOCATION.match(text, match.end()):
                return None
        else:
            key = match.lastgroup
        mentions.setdefault(key, match[0])
    return next(iter(mentions.values())) if len(mentions) == 1 else None


@dataclass
class Evidence:
    signals: list[Signal]
    location: str | None
    sos: bool = False
    culinary: bool = False
    urgent: bool = False
    context_filtered: bool = False


def assess(text: str) -> Evidence:
    """Keep ambiguous evidence active and filter narrowly scoped counterexamples."""
    evidence = Evidence([], _location(text))
    # Preserve newlines for clause scope and only normalize apostrophes for matching.
    folded = "\n".join(fold(line) for line in text.splitlines()).replace("’", "'")
    # Protect spelled-out distress even next to an unrelated culinary phrase.
    spelled_sos = bool(_SOS.search(folded))
    folded, sauce_count = _SAUCE.subn(" sauce ", folded)
    evidence.culinary = bool(sauce_count)
    evidence.sos = spelled_sos or bool(SOS_SIGNAL.pattern.search(folded))
    folded = _SOS.sub(" ", folded)
    if evidence.sos:
        evidence.signals.append(SOS_SIGNAL)

    for part in _CLAUSES.split(folded):
        clause = part.strip(" ,:-")
        # A request to hear or come can introduce a separate, factual report.
        # Only unwrap recognized reports after these narrow contact preambles.
        intro = _CONTACT_INTRO.match(clause)
        if intro and _CURRENT_REPORT.match(clause[intro.end():]):
            clause = clause[intro.end():]
        # A comma ends a cancellation or drill statement. In a conditional,
        # the comma often introduces the hypothetical response.
        pieces = [clause] if _CONDITIONAL.match(clause) else clause.split(",")
        for piece in pieces:
            piece = piece.strip()
            inactive = bool(_INACTIVE_CLAUSE.match(piece) and not _ACTUAL.search(piece))
            if not inactive:
                evidence.urgent |= bool(_URGENCY.search(piece))
            active = []
            missing_aid = bool(_MISSING_AID.pattern.search(piece))
            for signal in (*SIGNALS, *_EXTRA_SIGNALS, _MISSING_AID):
                if signal is SOS_SIGNAL:
                    continue
                for match in signal.pattern.finditer(piece):
                    if (missing_aid and match[0] == "first aid"
                            and _FIRST_AID_SITE.match(piece[match.end():])):
                        continue
                    if inactive or _INACTIVE_SUFFIX.match(piece[match.end():]) or (
                        not _ABSENCE_HAZARD.fullmatch(match[0])
                        and _NEGATED_PREFIX.search(piece[:match.start()])
                    ):
                        evidence.context_filtered = True
                        continue
                    active.append((signal, match.start(), match.end()))
            for signal, start, end in active:
                # "Aggressive" alone is security evidence. "Aggressive dog"
                # describes a more specific hazard and supplies its category.
                contained = any(
                    other.category and other.category != signal.category
                    and left <= start and end <= right and (left, right) != (start, end)
                    for other, left, right in active
                )
                if not contained and signal not in evidence.signals:
                    evidence.signals.append(signal)
    return evidence
