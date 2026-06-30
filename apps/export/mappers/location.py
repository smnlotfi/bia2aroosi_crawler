import json
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from apps.core.text_utils import normalize_text

_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "iran_locations.json"


@lru_cache(maxsize=1)
def _load_locations() -> dict:
    with _DATA_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def resolve_location(
    city_text: str,
    city_slug: str = "",
) -> tuple[str, str]:
    """Return (province_code, city_code) from crawl city slug or fuzzy city name."""
    data = _load_locations()
    slug_map = data.get("city_slugs", {})
    if city_slug and city_slug in slug_map:
        entry = slug_map[city_slug]
        return entry["province_code"], entry["city_code"]

    if city_text:
        normalized = normalize_text(city_text)
        best_score, best = 0.0, ("", "")
        for city in data.get("cities", []):
            score = fuzz.token_sort_ratio(normalized, normalize_text(city["name"])) / 100
            if score > best_score:
                best_score = score
                best = (city["province_code"], city["code"])
        if best_score >= 0.75:
            return best

    if city_slug and city_slug in slug_map:
        entry = slug_map[city_slug]
        return entry["province_code"], entry["city_code"]

    return "", ""
