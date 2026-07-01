from apps.crawling.services.matching import normalize_phone

__all__ = ["normalize_phone", "collect_phones", "assign_user_login_phone"]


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


def assign_user_login_phone(primary: str, user_pk: int, claimed: set[str]) -> str:
    """Unique phone for accounts.User.login; crawled contact numbers stay on SupplierPhone."""
    if primary and primary not in claimed:
        claimed.add(primary)
        return primary

    synthetic = f"+9891{(9000000 + user_pk) % 100000000:08d}"
    while synthetic in claimed:
        user_pk += 1
        synthetic = f"+9891{(9000000 + user_pk) % 100000000:08d}"
    claimed.add(synthetic)
    return synthetic
