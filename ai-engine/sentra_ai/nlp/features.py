"""Text features for the classifiers, and the negation scope used by fusion.

Functions here are pickled by reference inside trained models, so the service
imports this module when it loads a model. scikit-learn is imported lazily, so
the rules-only service never needs it.
"""
import re
from dataclasses import dataclass

from sentra_ai.nlp.normalize import fold

FEATURES_VERSION = "features-2"
SCOPE_WIDTH = 4

# Matched on folded tokens. A cue opens a scope over the next SCOPE_WIDTH words.
NEGATION_CUES = frozenset({
    "nu", "fara", "niciun", "nicio", "nimeni", "nimic", "nici", "anulat", "anulata",
    "anulam", "anulati", "anulez", "anulare", "falsa", "no", "not", "never", "nobody",
    "nothing", "without", "cancel", "cancelled", "canceled", "cancelling", "false",
    "nevermind",
})
FRAME_CUES = frozenset({
    "exercitiu", "exercitiul", "simulare", "simularea", "drill", "daca", "if", "test",
    "testam", "testing", "ipotetic", "hypothetically", "imagine", "presupunem", "suppose",
    "caz", "case",
})
# Punctuation and contrast words close a scope: "nu e foc, dar cineva a lesinat".
SCOPE_END = frozenset({"dar", "insa", "but", "however", "though", "totusi", "although"})
# Function words stay in scope without using up its width.
_FUNCTION_WORDS = frozenset({
    "mai", "e", "este", "sunt", "de", "la", "a", "o", "un", "se", "s", "ne", "va", "pe", "cu",
    "ca", "sa", "in", "the", "an", "is", "are", "any", "more", "longer", "of", "to", "for",
    "at", "we", "it",
})
_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?|[.,;:!?]")


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int
    scope: str  # "", "neg" or "hyp"


def _cue(token: str) -> str:
    if token in NEGATION_CUES or token.endswith("n't"):
        return "neg"
    return "hyp" if token in FRAME_CUES else ""


def scoped_tokens(folded: str) -> list[Token]:
    """Tokens of already folded text, each with the scope it falls in."""
    tokens, scope, remaining = [], "", 0
    for match in _TOKEN.finditer(folded):
        word = match.group()
        if not word[0].isalnum() or word in SCOPE_END:
            remaining = 0
            if word[0].isalnum():
                tokens.append(Token(word, match.start(), match.end(), ""))
            continue
        cue = _cue(word)
        tokens.append(Token(word, match.start(), match.end(), scope if remaining else ""))
        if cue:
            scope, remaining = cue, SCOPE_WIDTH
        elif remaining and word not in _FUNCTION_WORDS:
            remaining -= 1
    return tokens


def scope_marked(text: str) -> str:
    """Folded text with words in a negation or drill/hypothetical scope prefixed:
    "nu mai e nevoie de medic" gives "nu neg_mai neg_e neg_nevoie neg_de neg_medic"."""
    return " ".join(f"{t.scope}_{t.text}" if t.scope else t.text
                    for t in scoped_tokens(fold(text)))


CUE_GROUPS = {
    "negation": NEGATION_CUES,
    "frame": FRAME_CUES,
    "resolved": frozenset({
        "rezolvat", "rezolvata", "revenit", "stins", "stinsa", "gasit", "gasita", "ok",
        "resolved", "sorted", "fine", "found", "extinguished", "cleared", "normal",
    }),
    "urgency": frozenset({
        "urgent", "repede", "imediat", "acum", "asap", "now", "quick", "quickly",
        "immediately", "hurry",
    }),
    "request": frozenset({
        "veniti", "vino", "trimiteti", "trimite", "aveti", "need", "send", "come", "please",
        "pls", "nevoie", "help", "ajutor",
    }),
}


def cue_counts(texts) -> list[list[float]]:
    rows = []
    for text in texts:
        words = [t.text for t in scoped_tokens(fold(text))]
        rows.append([float(sum(w in cues or (name == "negation" and w.endswith("n't"))
                               for w in words))
                     for name, cues in CUE_GROUPS.items()])
    return rows


def _cue_matrix(texts):
    import numpy
    from scipy import sparse

    return sparse.csr_matrix(numpy.log1p(numpy.asarray(cue_counts(texts), dtype=float)))


FEATURE_SETS = ("word_raw", "word", "char", "word_char", "word_char_neg", "word_char_neg_cues")
CUES_NAME = "cues"  # fixed counts: excluded from the vocabulary-coverage check


def build_features(kind: str):
    """A FeatureUnion for one of FEATURE_SETS. Fit it on training text only."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion
    from sklearn.preprocessing import FunctionTransformer

    if kind not in FEATURE_SETS:
        raise ValueError(f"unknown feature set {kind}")

    def word(preprocessor=None):
        return TfidfVectorizer(preprocessor=preprocessor, ngram_range=(1, 2),
                               sublinear_tf=True, token_pattern=r"(?u)\b\w+\b")

    parts = []
    if kind == "word_raw":
        parts.append(("word", word()))  # lowercased, diacritics kept
    elif kind in ("word", "word_char"):
        parts.append(("word", word(fold)))
    elif kind.startswith("word_char_neg"):
        parts.append(("word", word(scope_marked)))
    if "char" in kind:
        parts.append(("char", TfidfVectorizer(preprocessor=fold, analyzer="char_wb",
                                              ngram_range=(2, 5), min_df=2, sublinear_tf=True)))
    if kind.endswith("_cues"):
        parts.append((CUES_NAME, FunctionTransformer(_cue_matrix, accept_sparse=True)))
    return FeatureUnion(parts)


def known_features(union, texts) -> list[int]:
    """For each text, how many features of the union's own fitted vocabularies it
    contains. The fixed cue counts are not vocabulary and do not count."""
    counts = [0] * len(texts)
    for name, transformer in union.transformer_list:
        if name == CUES_NAME:
            continue
        for row, value in enumerate(transformer.transform(texts).getnnz(axis=1)):
            counts[row] += int(value)
    return counts
