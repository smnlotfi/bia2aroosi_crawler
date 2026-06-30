import re

_ARABIC_TO_PERSIAN = str.maketrans({
    "ي": "ی",
    "ك": "ک",
    "ة": "ه",
    "ۀ": "ه",
})
_DIGITS_FA = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def normalize_persian(text: str) -> str:
    """Normalize Persian/Arabic variants and whitespace for fuzzy matching."""
    text = text.translate(_ARABIC_TO_PERSIAN).translate(_DIGITS_FA)
    text = text.replace("\u200c", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip().lower()


def normalize_text(s: str) -> str:
    return normalize_persian(s) if s else ""
