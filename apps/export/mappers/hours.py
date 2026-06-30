import re

from apps.core.text_utils import normalize_persian

PERSIAN_DAY_MAP = {
    "دوشنبه": 0,
    "سه شنبه": 1,
    "سه‌شنبه": 1,
    "چهارشنبه": 2,
    "پنج شنبه": 3,
    "پنج‌شنبه": 3,
    "جمعه": 4,
    "شنبه": 5,
    "یکشنبه": 6,
    "یک شنبه": 6,
}

_CLOSED_MARKERS = frozenset({"تعطیل", "بسته", "closed", "-"})

_TIME_RANGE_RE = re.compile(
    r"(\d{1,2}:\d{2})\s*[-–—]\s*(\d{1,2}:\d{2})"
)


def _normalize_day_key(day: str) -> str:
    return normalize_persian(day).replace(" ", "")


def _day_to_weekday(day: str) -> int | None:
    key = _normalize_day_key(day)
    for label, weekday in PERSIAN_DAY_MAP.items():
        if _normalize_day_key(label) == key:
            return weekday
    return None


def _to_time_str(value: str) -> str:
    parts = value.strip().split(":")
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 else 0
    return f"{hour:02d}:{minute:02d}:00"


def parse_working_hours(raw: dict) -> list[dict]:
    """
    Convert crawl working_hours dict to weeklyday + weeklyinterval records.

    Returns list of:
      {"weekday": 0-6, "is_enabled": bool, "intervals": [{"start": "09:00:00", "end": "21:00:00"}]}
    """
    if not raw:
        return []

    schedule: dict[int, dict] = {}
    for day_label, hours_text in raw.items():
        weekday = _day_to_weekday(str(day_label))
        if weekday is None:
            continue
        text = normalize_persian(str(hours_text or "")).strip().lower()
        if not text or text in _CLOSED_MARKERS:
            schedule[weekday] = {"weekday": weekday, "is_enabled": False, "intervals": []}
            continue
        intervals = []
        for match in _TIME_RANGE_RE.finditer(text):
            intervals.append(
                {
                    "start": _to_time_str(match.group(1)),
                    "end": _to_time_str(match.group(2)),
                }
            )
        schedule[weekday] = {
            "weekday": weekday,
            "is_enabled": bool(intervals),
            "intervals": intervals,
        }
    return list(schedule.values())
