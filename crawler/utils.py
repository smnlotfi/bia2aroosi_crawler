"""Shared helpers."""


def normalize_province_code(code: str | None) -> str | None:
    """Normalize province code to two digits, e.g. 7 -> 07."""
    if code is None:
        return None
    code = str(code).strip()
    if not code.isdigit():
        return code
    return code.zfill(2)
