import json
import re

from selectolax.parser import HTMLParser

from apps.core.text_utils import normalize_persian

_TEL_HREF_RE = re.compile(r"^tel:(.+)$", re.IGNORECASE)
_MOBILE_RE = re.compile(r"(?:0|\+98)?9\d{9}")


def _digits_only(text: str) -> str:
    return normalize_persian(text).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))


def _normalize_mobile_candidate(raw: str) -> str:
    digits = re.sub(r"\D", "", _digits_only(raw))
    if digits.startswith("98") and len(digits) >= 12:
        digits = "0" + digits[2:]
    if digits.startswith("9") and len(digits) == 10:
        digits = "0" + digits
    if re.fullmatch(r"09\d{9}", digits):
        return digits
    return ""


def _telephone_from_ld_data(data) -> str:
    if isinstance(data, dict):
        tel = data.get("telephone")
        if isinstance(tel, str) and tel.strip():
            return _normalize_mobile_candidate(tel) or tel.strip()
        if isinstance(tel, list):
            for item in tel:
                if isinstance(item, str) and item.strip():
                    normalized = _normalize_mobile_candidate(item)
                    return normalized or item.strip()
        for value in data.values():
            found = _telephone_from_ld_data(value)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _telephone_from_ld_data(item)
            if found:
                return found
    return ""


def _telephone_from_ld_scripts(tree: HTMLParser) -> str:
    for script in tree.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.text() or "")
        except (json.JSONDecodeError, TypeError):
            continue
        found = _telephone_from_ld_data(data)
        if found:
            return found
    return ""


def _telephone_from_tel_links(tree: HTMLParser) -> str:
    for link in tree.css('a[href^="tel:"]'):
        href = (link.attributes.get("href") or "").strip()
        match = _TEL_HREF_RE.match(href)
        if not match:
            continue
        normalized = _normalize_mobile_candidate(match.group(1))
        if normalized:
            return normalized
    return ""


def _telephone_from_page_text(tree: HTMLParser) -> str:
    for selector in (
        ".salon-phone",
        ".phone-number-item",
        "[class*='phone']",
        "[class*='tel']",
    ):
        for el in tree.css(selector):
            text = el.text(strip=True)
            if not text:
                continue
            match = _MOBILE_RE.search(_digits_only(text))
            if match:
                normalized = _normalize_mobile_candidate(match.group(0))
                if normalized:
                    return normalized
    return ""


def extract_phone(tree: HTMLParser, ld: dict | None = None) -> str:
    """Best-effort Iranian mobile extraction from a profile page."""
    if ld:
        found = _telephone_from_ld_data(ld)
        if found:
            normalized = _normalize_mobile_candidate(found)
            return normalized or found

    for extractor in (
        _telephone_from_tel_links,
        _telephone_from_ld_scripts,
        _telephone_from_page_text,
    ):
        found = extractor(tree)
        if found:
            return found
    return ""
