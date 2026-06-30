import re

from django.utils.text import slugify

_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def make_supplier_slug(display_name: str, city_slug: str, salon_id: str, used: set[str]) -> str:
    base = slugify(display_name, allow_unicode=True)
    if not base:
        base = slugify(display_name)
    if not base:
        base = f"{city_slug}-{salon_id[:8]}" if city_slug else f"supplier-{salon_id[:8]}"
    base = _SLUG_RE.sub("", base.lower())[:60].strip("-") or f"supplier-{salon_id[:8]}"
    candidate = base
    counter = 2
    while candidate in used:
        suffix = f"-{counter}"
        candidate = f"{base[: 80 - len(suffix)]}{suffix}"
        counter += 1
    used.add(candidate)
    return candidate
