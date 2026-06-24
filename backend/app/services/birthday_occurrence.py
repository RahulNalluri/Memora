from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from backend.app.schemas.birthday import BirthdayLeapDayPolicy


class BirthdayOccurrenceServiceError(Exception):
    pass


class InvalidBirthdayDateError(BirthdayOccurrenceServiceError):
    pass


class InvalidBirthdayBirthYearError(
    BirthdayOccurrenceServiceError
):
    pass


class InvalidBirthdayLeapDayPolicyError(
    BirthdayOccurrenceServiceError
):
    pass


class BirthdayOccurrenceRangeError(
    BirthdayOccurrenceServiceError
):
    pass


@dataclass(frozen=True, slots=True)
class BirthdayOccurrence:
    as_of_date: date
    next_occurrence: date
    days_until: int
    turning_age: int | None


class BirthdayOccurrenceService:
    def calculate(
        self,
        *,
        birth_month: int,
        birth_day: int,
        as_of_date: date,
        birth_year: int | None = None,
        leap_day_policy: str = "february_28",
    ) -> BirthdayOccurrence:
        resolved_policy = self._normalize_policy(
            leap_day_policy
        )

        self._validate_birth_date(
            birth_month=birth_month,
            birth_day=birth_day,
            birth_year=birth_year,
        )
        self._validate_person_has_been_born(
            birth_month=birth_month,
            birth_day=birth_day,
            birth_year=birth_year,
            as_of_date=as_of_date,
        )

        next_occurrence = self.occurrence_for_year(
            birth_month=birth_month,
            birth_day=birth_day,
            year=as_of_date.year,
            leap_day_policy=resolved_policy,
        )

        if next_occurrence < as_of_date:
            if as_of_date.year >= 9999:
                raise BirthdayOccurrenceRangeError(
                    "Cannot calculate a birthday beyond year 9999."
                )

            next_occurrence = self.occurrence_for_year(
                birth_month=birth_month,
                birth_day=birth_day,
                year=as_of_date.year + 1,
                leap_day_policy=resolved_policy,
            )

        days_until = (
            next_occurrence - as_of_date
        ).days

        turning_age = (
            next_occurrence.year - birth_year
            if birth_year is not None
            else None
        )

        return BirthdayOccurrence(
            as_of_date=as_of_date,
            next_occurrence=next_occurrence,
            days_until=days_until,
            turning_age=turning_age,
        )

    def occurrence_for_year(
        self,
        *,
        birth_month: int,
        birth_day: int,
        year: int,
        leap_day_policy: str = "february_28",
    ) -> date:
        resolved_policy = self._normalize_policy(
            leap_day_policy
        )

        if year < 1 or year > 9999:
            raise BirthdayOccurrenceRangeError(
                f"Birthday occurrence year is out of range: {year}"
            )

        if (
            birth_month == 2
            and birth_day == 29
            and not calendar.isleap(year)
        ):
            if (
                resolved_policy
                == BirthdayLeapDayPolicy.FEBRUARY_28
            ):
                return date(year, 2, 28)

            return date(year, 3, 1)

        try:
            return date(
                year,
                birth_month,
                birth_day,
            )
        except ValueError as error:
            raise InvalidBirthdayDateError(
                "Birthday month and day do not form a valid date."
            ) from error

    def _validate_birth_date(
        self,
        *,
        birth_month: int,
        birth_day: int,
        birth_year: int | None,
    ) -> None:
        validation_year = (
            birth_year
            if birth_year is not None
            else 2000
        )

        if validation_year < 1 or validation_year > 9999:
            raise InvalidBirthdayBirthYearError(
                f"Birthday birth year is out of range: "
                f"{validation_year}"
            )

        try:
            date(
                validation_year,
                birth_month,
                birth_day,
            )
        except ValueError as error:
            raise InvalidBirthdayDateError(
                "Birthday month, day, and year do not form "
                "a valid date."
            ) from error

    def _validate_person_has_been_born(
        self,
        *,
        birth_month: int,
        birth_day: int,
        birth_year: int | None,
        as_of_date: date,
    ) -> None:
        if birth_year is None:
            return

        birth_date = date(
            birth_year,
            birth_month,
            birth_day,
        )

        if birth_date > as_of_date:
            raise InvalidBirthdayBirthYearError(
                "Birthday birth date cannot be in the future."
            )

    def _normalize_policy(
        self,
        value: str,
    ) -> BirthdayLeapDayPolicy:
        try:
            return BirthdayLeapDayPolicy(
                str(value).strip().lower()
            )
        except ValueError as error:
            raise InvalidBirthdayLeapDayPolicyError(
                f"Invalid birthday leap-day policy: {value}"
            ) from error