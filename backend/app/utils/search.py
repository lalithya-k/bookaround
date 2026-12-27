"""Search-only normalization. Never use this to store conversation text."""
import re
import unicodedata


def normalize_search(value: str | None) -> str:
    # Keep internal punctuation (C++, O'Reilly, ISBN hyphens), letters and marks.
    # Sentence stops commonly added by speech recognition are query boundaries.
    text = unicodedata.normalize("NFC", value or "").strip()
    text = re.sub(r"[.!?。！？।॥…]+$", "", text).strip()
    # Use the same lowercase operation as PostgreSQL catalogue matching.
    return " ".join(text.lower().split())


def escape_like(value: str) -> str:
    """A reader's percent/underscore is literal, never a SQL wildcard."""
    return value.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
