import json

from selectolax.parser import HTMLParser


def _parse_json_script(text: str) -> dict | list | None:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def parse_local_business(tree: HTMLParser) -> dict:
    for script in tree.css('script[type="application/ld+json"]'):
        data = _parse_json_script(script.text() or "")
        if not data:
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if item.get("@type") in ("LocalBusiness", "BeautySalon", "HairSalon"):
                return item
    return {}


def parse_item_list(tree: HTMLParser) -> list[dict]:
    """Extract salon entries from schema.org ItemList JSON-LD (used by nobatan)."""
    results = []
    for script in tree.css('script[type="application/ld+json"]'):
        data = _parse_json_script(script.text() or "")
        if not data:
            continue
        items = data if isinstance(data, list) else [data]
        for block in items:
            if block.get("@type") != "ItemList":
                continue
            for entry in block.get("itemListElement", []):
                item = entry.get("item", entry)
                if isinstance(item, dict):
                    results.append(item)
    return results
