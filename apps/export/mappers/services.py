import re
from decimal import Decimal, InvalidOperation

from django.utils.text import slugify

from apps.core.text_utils import normalize_persian

CATEGORY_KEYWORDS: list[tuple[int, tuple[str, ...]]] = [
    (50001, ("مو", "کوتاهی", "رنگ", "هایلایت", "کراتین", "براشینگ", "اصلاح مو")),
    (50002, ("میکاپ", "گریم", "آرایش", "عروس")),
    (50003, ("ناخن", "مانیکور", "پدیکور", "کاشت")),
    (50004, ("ابرو", "مژه", "لیفت", "لمینت")),
]

_PRICE_RE = re.compile(r"[\d,٬۰-۹]+")


def guess_category_id(title: str) -> int:
    normalized = normalize_persian(title)
    for category_id, keywords in CATEGORY_KEYWORDS:
        if any(kw in normalized for kw in keywords):
            return category_id
    return 50001


def parse_price_rial(raw: str | None) -> str | None:
    if not raw:
        return None
    text = normalize_persian(str(raw))
    match = _PRICE_RE.search(text)
    if not match:
        return None
    digits = match.group(0).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    digits = digits.replace(",", "").replace("٬", "")
    try:
        amount = Decimal(digits)
    except InvalidOperation:
        return None
    if "تومان" in text or "toman" in text.lower():
        amount *= 10
    return f"{amount.quantize(Decimal('0.01'))}"


def make_service_slug(title: str, used: set[str]) -> str:
    base = slugify(title, allow_unicode=True) or slugify(normalize_persian(title))
    if not base:
        base = "service"
    slug = base[:100]
    candidate = slug
    counter = 2
    while candidate in used:
        suffix = f"-{counter}"
        candidate = f"{slug[: 100 - len(suffix)]}{suffix}"
        counter += 1
    used.add(candidate)
    return candidate


def map_services(raw_services: list, used_slugs: set[str]) -> list[dict]:
    mapped = []
    for item in raw_services or []:
        if isinstance(item, dict):
            title = (item.get("title") or item.get("name") or "").strip()
            price_raw = item.get("price")
        else:
            title = str(item).strip()
            price_raw = None
        if not title:
            continue
        mapped.append(
            {
                "name": title[:200],
                "slug": make_service_slug(title, used_slugs),
                "description": "",
                "price": parse_price_rial(price_raw),
                "duration_minutes": 60,
                "category_id": guess_category_id(title),
                "image_url": item.get("image_url") if isinstance(item, dict) else None,
            }
        )
    return mapped
