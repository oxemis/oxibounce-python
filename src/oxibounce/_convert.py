"""Conversion of the values sent by the API into Python types.

Rules shared by every object of the library:

- JSON keys are matched without taking the case into account ("ID", "Id", "id");
- a missing, null or invalid value gives the default value: nothing fails on a partial answer.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any

_TRUE = frozenset({"yes", "true", "1", "y", "on"})
_FALSE = frozenset({"no", "false", "0", "n", "off", ""})

# "2026-11-29 10:00:00 CET", "2026-11-29T10:00:00+01:00", "2026-11-29 10:00"…
_INSTANT = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?\s*(.*)$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}")
_OFFSET = re.compile(r"^(?:UTC|GMT)?([+-])(\d{2}):?(\d{2})?$", re.IGNORECASE)

# Time zone abbreviations that the API may send (PHP format "T").
_ABBREVIATIONS: dict[str, tuple[int, str]] = {
    "Z": (0, "UTC"),
    "UT": (0, "UTC"),
    "UTC": (0, "UTC"),
    "GMT": (0, "UTC"),
    "WET": (0, "WET"),
    "WEST": (1, "WEST"),
    "BST": (1, "BST"),
    "CET": (1, "CET"),
    "CEST": (2, "CEST"),
    "EET": (2, "EET"),
    "EEST": (3, "EEST"),
}

_CET = timezone(timedelta(hours=1), "CET")
_CEST = timezone(timedelta(hours=2), "CEST")


def lower_keys(data: Mapping[str, Any]) -> dict[str, Any]:
    """The same mapping, with lower-case keys."""
    return {str(key).lower(): value for key, value in data.items()}


def pick(fields: Mapping[str, Any], *names: str) -> Any:
    """First non-null value among the given keys of a lower-cased mapping, or None."""
    for name in names:
        value = fields.get(name.lower())
        if value is not None:
            return value
    return None


def to_str(value: Any, default: str = "") -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return default


def to_upper(value: Any, default: str = "") -> str:
    return to_str(value, default).strip().upper()


def to_optional_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, int):
        return value
    try:
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str) and value.strip() != "":
            text = value.strip()
            try:
                return int(text)
            except ValueError:
                return int(float(text))
    except (ValueError, OverflowError):
        return None
    return None


def to_int(value: Any, default: int = 0) -> int:
    converted = to_optional_int(value)
    return default if converted is None else converted


def to_bool(value: Any, default: bool = False) -> bool:
    """Booleans may arrive as true/false, 1/0 or "Yes"/"No"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
    return default


def to_datetime(value: Any) -> datetime | None:
    """An instant such as "2026-11-29 10:00:00 CET", as an aware datetime.

    The time zone sent by the API is kept (CET, CEST, UTC, +01:00…). Without a time zone,
    the instant is read in Paris time, the time zone of the API. None when empty or invalid.
    """
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else _attach_paris(value)
    if not isinstance(value, str) or value.strip() == "":
        return None
    text = value.strip()

    match = _INSTANT.match(text)
    if match is None:
        if _DAY.fullmatch(text):
            try:
                return _attach_paris(datetime.combine(date.fromisoformat(text), time()))
            except ValueError:
                return None
        return None

    day, hour, minute, second, fraction, zone = match.groups()
    try:
        naive = datetime.combine(
            date.fromisoformat(day),
            time(
                int(hour),
                int(minute),
                int(second or 0),
                int((fraction or "0")[:6].ljust(6, "0")),
            ),
        )
    except ValueError:
        return None

    zone_info = _zone(zone.strip())
    if zone_info is None:
        return _attach_paris(naive)
    return naive.replace(tzinfo=zone_info)


def to_calendar_day(value: Any) -> date | None:
    """A calendar day such as "2026-12-31" (date in Paris time). None when empty or invalid."""
    if isinstance(value, datetime):
        return _paris_date(value)
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or value.strip() == "":
        return None
    text = value.strip()
    if _DAY.match(text):
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            pass
    instant = to_datetime(text)
    return None if instant is None else _paris_date(instant)


def _zone(text: str) -> tzinfo | None:
    if text == "":
        return None
    known = _ABBREVIATIONS.get(text.upper())
    if known is not None:
        hours, name = known
        return (
            timezone.utc if hours == 0 and name == "UTC" else timezone(timedelta(hours=hours), name)
        )
    match = _OFFSET.match(text)
    if match is not None:
        sign, offset_hours, offset_minutes = match.groups()
        delta = timedelta(hours=int(offset_hours), minutes=int(offset_minutes or 0))
        return timezone(-delta if sign == "-" else delta)
    return None


def _last_sunday(year: int, month: int) -> datetime:
    # March and October both have 31 days.
    last = datetime(year, month, 31)
    return last - timedelta(days=(last.weekday() - 6) % 7)


def _is_paris_summer_time(utc: datetime) -> bool:
    """European summer time: from the last Sunday of March to the last Sunday of October.

    Both changes happen at 01:00 UTC.
    """
    naive = utc.replace(tzinfo=None)
    start = _last_sunday(naive.year, 3).replace(hour=1)
    end = _last_sunday(naive.year, 10).replace(hour=1)
    return start <= naive < end


def _attach_paris(naive: datetime) -> datetime:
    """A Paris wall-clock time, with its CET / CEST offset."""
    utc_guess = naive - timedelta(hours=1)
    return naive.replace(tzinfo=_CEST if _is_paris_summer_time(utc_guess) else _CET)


def _paris_date(instant: datetime) -> date:
    if instant.tzinfo is None:
        return instant.date()
    utc = instant.astimezone(timezone.utc)
    return (utc + timedelta(hours=2 if _is_paris_summer_time(utc) else 1)).date()
