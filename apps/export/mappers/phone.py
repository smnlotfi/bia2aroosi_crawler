from apps.crawling.services.matching import normalize_phone

__all__ = ["normalize_phone", "collect_phones"]


def collect_phones(*raw_values: str, max_phones: int = 5) -> list[str]:
    seen: set[str] = set()
    phones: list[str] = []
    for raw in raw_values:
        if not raw:
            continue
        for part in raw.replace("/", ",").split(","):
            e164 = normalize_phone(part.strip())
            if e164 and e164 not in seen:
                seen.add(e164)
                phones.append(e164)
                if len(phones) >= max_phones:
                    return phones
    return phones
