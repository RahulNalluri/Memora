from datetime import date

import pytest

from backend.app.services.birthday_occurrence import (
    BirthdayOccurrenceRangeError,
    BirthdayOccurrenceService,
    InvalidBirthdayBirthYearError,
    InvalidBirthdayDateError,
    InvalidBirthdayLeapDayPolicyError,
)


def test_calculates_upcoming_birthday_in_same_year() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=7,
        birth_day=10,
        birth_year=1990,
        as_of_date=date(2026, 6, 24),
    )

    assert result.as_of_date == date(2026, 6, 24)
    assert result.next_occurrence == date(2026, 7, 10)
    assert result.days_until == 16
    assert result.turning_age == 36


def test_birthday_today_has_zero_days_until() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=6,
        birth_day=24,
        birth_year=1990,
        as_of_date=date(2026, 6, 24),
    )

    assert result.next_occurrence == date(2026, 6, 24)
    assert result.days_until == 0
    assert result.turning_age == 36


def test_passed_birthday_rolls_to_next_year() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=7,
        birth_day=10,
        birth_year=1990,
        as_of_date=date(2026, 7, 11),
    )

    assert result.next_occurrence == date(2027, 7, 10)
    assert result.turning_age == 37


def test_year_boundary_birthday() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=1,
        birth_day=1,
        birth_year=2000,
        as_of_date=date(2026, 12, 31),
    )

    assert result.next_occurrence == date(2027, 1, 1)
    assert result.days_until == 1
    assert result.turning_age == 27


def test_unknown_birth_year_has_no_turning_age() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=7,
        birth_day=10,
        birth_year=None,
        as_of_date=date(2026, 6, 24),
    )

    assert result.next_occurrence == date(2026, 7, 10)
    assert result.turning_age is None


def test_february_29_uses_february_28_policy() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=2,
        birth_day=29,
        birth_year=2004,
        as_of_date=date(2026, 2, 27),
        leap_day_policy="february_28",
    )

    assert result.next_occurrence == date(2026, 2, 28)
    assert result.days_until == 1
    assert result.turning_age == 22


def test_february_29_uses_march_1_policy() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=2,
        birth_day=29,
        birth_year=2004,
        as_of_date=date(2026, 2, 27),
        leap_day_policy="march_1",
    )

    assert result.next_occurrence == date(2026, 3, 1)
    assert result.days_until == 2
    assert result.turning_age == 22


def test_february_29_uses_actual_date_in_leap_year() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=2,
        birth_day=29,
        birth_year=2004,
        as_of_date=date(2028, 2, 28),
        leap_day_policy="february_28",
    )

    assert result.next_occurrence == date(2028, 2, 29)
    assert result.days_until == 1
    assert result.turning_age == 24


def test_unknown_year_february_29_is_valid() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=2,
        birth_day=29,
        birth_year=None,
        as_of_date=date(2026, 2, 27),
    )

    assert result.next_occurrence == date(2026, 2, 28)
    assert result.turning_age is None


@pytest.mark.parametrize(
    ("month", "day"),
    [
        (2, 30),
        (4, 31),
        (13, 1),
    ],
)
def test_invalid_calendar_date_is_rejected(
    month: int,
    day: int,
) -> None:
    service = BirthdayOccurrenceService()

    with pytest.raises(
        InvalidBirthdayDateError,
        match="valid date",
    ):
        service.calculate(
            birth_month=month,
            birth_day=day,
            birth_year=None,
            as_of_date=date(2026, 6, 24),
        )


def test_february_29_with_non_leap_birth_year_is_rejected() -> None:
    service = BirthdayOccurrenceService()

    with pytest.raises(
        InvalidBirthdayDateError,
        match="valid date",
    ):
        service.calculate(
            birth_month=2,
            birth_day=29,
            birth_year=2001,
            as_of_date=date(2026, 6, 24),
        )


@pytest.mark.parametrize(
    ("birth_year", "month", "day"),
    [
        (2027, 1, 1),
        (2026, 7, 1),
    ],
)
def test_future_birth_date_is_rejected(
    birth_year: int,
    month: int,
    day: int,
) -> None:
    service = BirthdayOccurrenceService()

    with pytest.raises(
        InvalidBirthdayBirthYearError,
        match="cannot be in the future",
    ):
        service.calculate(
            birth_month=month,
            birth_day=day,
            birth_year=birth_year,
            as_of_date=date(2026, 6, 24),
        )


def test_invalid_leap_day_policy_is_rejected() -> None:
    service = BirthdayOccurrenceService()

    with pytest.raises(
        InvalidBirthdayLeapDayPolicyError,
        match="Invalid birthday leap-day policy",
    ):
        service.calculate(
            birth_month=2,
            birth_day=29,
            birth_year=2004,
            as_of_date=date(2026, 2, 27),
            leap_day_policy="skip",
        )


@pytest.mark.parametrize("year", [0, 10000])
def test_occurrence_year_out_of_range_is_rejected(
    year: int,
) -> None:
    service = BirthdayOccurrenceService()

    with pytest.raises(
        BirthdayOccurrenceRangeError,
        match="year is out of range",
    ):
        service.occurrence_for_year(
            birth_month=7,
            birth_day=10,
            year=year,
        )


def test_cannot_roll_birthday_beyond_year_9999() -> None:
    service = BirthdayOccurrenceService()

    with pytest.raises(
        BirthdayOccurrenceRangeError,
        match="beyond year 9999",
    ):
        service.calculate(
            birth_month=1,
            birth_day=1,
            birth_year=2000,
            as_of_date=date(9999, 12, 31),
        )


def test_policy_is_normalized() -> None:
    service = BirthdayOccurrenceService()

    result = service.calculate(
        birth_month=2,
        birth_day=29,
        birth_year=2004,
        as_of_date=date(2026, 2, 27),
        leap_day_policy=" MARCH_1 ",
    )

    assert result.next_occurrence == date(2026, 3, 1)