from __future__ import annotations

from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo

INDIA_TIMEZONE = ZoneInfo("Asia/Kolkata")


def utc_now() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


def utc_now_naive() -> datetime:
    """Return UTC without tzinfo for the current SQLite storage contract."""
    return utc_now().replace(tzinfo=None)


def to_utc(
    value: datetime,
    *,
    naive_timezone: tzinfo = UTC,
) -> datetime:
    """Normalize a datetime to aware UTC.

    Existing database rows are UTC-naive, so naive values are interpreted as
    UTC unless a different source timezone is supplied explicitly.
    """
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=naive_timezone)
    return value.astimezone(UTC)


def to_utc_naive(
    value: datetime,
    *,
    naive_timezone: tzinfo = UTC,
) -> datetime:
    """Normalize a datetime to UTC and remove tzinfo for database storage."""
    return to_utc(value, naive_timezone=naive_timezone).replace(tzinfo=None)


def to_india_time(
    value: datetime,
    *,
    naive_timezone: tzinfo = UTC,
) -> datetime:
    """Convert a stored UTC value to timezone-aware Asia/Kolkata time."""
    return to_utc(value, naive_timezone=naive_timezone).astimezone(
        INDIA_TIMEZONE
    )


def is_timezone_aware(value: datetime) -> bool:
    return value.tzinfo is not None and value.utcoffset() is not None
