from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from backend.app.core.datetime import (
    INDIA_TIMEZONE,
    is_timezone_aware,
    to_india_time,
    to_utc,
    to_utc_naive,
    utc_now,
    utc_now_naive,
)


def test_utc_now_is_timezone_aware() -> None:
    value = utc_now()

    assert is_timezone_aware(value)
    assert value.utcoffset().total_seconds() == 0


def test_utc_now_naive_matches_database_contract() -> None:
    value = utc_now_naive()

    assert value.tzinfo is None


def test_to_utc_interprets_legacy_naive_value_as_utc() -> None:
    value = to_utc(datetime(2026, 7, 18, 12, 0))

    assert value == datetime(2026, 7, 18, 12, 0, tzinfo=UTC)


def test_to_utc_converts_local_time_without_changing_instant() -> None:
    india_time = datetime(
        2026,
        7,
        18,
        23,
        0,
        tzinfo=ZoneInfo("Asia/Kolkata"),
    )

    assert to_utc(india_time) == datetime(
        2026,
        7,
        18,
        17,
        30,
        tzinfo=UTC,
    )
    assert to_utc_naive(india_time) == datetime(2026, 7, 18, 17, 30)


def test_to_india_time_converts_stored_utc_value_for_display() -> None:
    stored_value = datetime(2026, 7, 18, 17, 30)

    assert to_india_time(stored_value) == datetime(
        2026,
        7,
        18,
        23,
        0,
        tzinfo=INDIA_TIMEZONE,
    )
