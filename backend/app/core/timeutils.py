"""
IST time helpers. All timestamps are stored as TIMESTAMPTZ and returned as
ISO 8601 with a +05:30 offset (e.g. 2026-10-25T14:30:00+05:30).

A fixed +05:30 offset is used instead of ZoneInfo("Asia/Kolkata"): India has no
daylight saving time, and Windows has no built-in tz database (ZoneInfo would
need the extra `tzdata` package).
"""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from pydantic import PlainSerializer

IST = timezone(timedelta(hours=5, minutes=30), name="IST")


def now_ist() -> datetime:
    return datetime.now(IST)


def to_ist(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:  # treat naive values as UTC (Postgres TIMESTAMPTZ never returns naive)
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


# Use in response models: serialises any datetime as an IST ISO 8601 string.
ISTDatetime = Annotated[
    datetime,
    PlainSerializer(lambda d: to_ist(d).isoformat(), return_type=str, when_used="json"),
]
