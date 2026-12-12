"""Text normalisation shared by the rules (and later the classifiers)."""
import unicodedata


def fold(text: str) -> str:
    """Lowercase and strip diacritics, so 'Leșinat' and 'lesinat' match."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(stripped.casefold().split())
