from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum
from typing import Any, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class BirthdayStatus(StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class BirthdayLeapDayPolicy(StrEnum):
    FEBRUARY_28 = "february_28"
    MARCH_1 = "march_1"


class BirthdayAction(StrEnum):
    ARCHIVE = "archive"
    RESTORE = "restore"


class BirthdayBase(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    name: str = Field(min_length=1, max_length=255)
    birth_month: int = Field(ge=1, le=12)
    birth_day: int = Field(ge=1, le=31)
    birth_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
    )

    relationship: str | None = Field(
        default=None,
        max_length=100,
    )
    email: str | None = Field(
        default=None,
        max_length=320,
    )
    phone: str | None = Field(
        default=None,
        max_length=50,
    )
    notes: str | None = Field(
        default=None,
        max_length=2000,
    )

    timezone: str = Field(
        default="UTC",
        min_length=1,
        max_length=100,
    )
    reminder_days_before: list[int] = Field(
        default_factory=lambda: [7, 1, 0],
        max_length=20,
    )
    reminder_time: time = time(9, 0)
    leap_day_policy: BirthdayLeapDayPolicy = (
        BirthdayLeapDayPolicy.FEBRUARY_28
    )

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        name = " ".join(value.split())

        if not name:
            raise ValueError("Birthday name cannot be empty.")

        return name

    @field_validator(
        "relationship",
        "notes",
    )
    @classmethod
    def normalize_optional_text(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    @field_validator("email")
    @classmethod
    def normalize_email(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        email = value.strip().lower()

        if not email:
            return None

        local_part, separator, domain = email.partition("@")

        if (
            not separator
            or not local_part
            or not domain
            or "." not in domain
            or " " in email
        ):
            raise ValueError("Birthday email is invalid.")

        return email

    @field_validator("phone")
    @classmethod
    def normalize_phone(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        phone = value.strip()

        if not phone:
            return None

        allowed_characters = set(
            "0123456789+()- ."
        )

        if any(
            character not in allowed_characters
            for character in phone
        ):
            raise ValueError(
                "Birthday phone contains unsupported characters."
            )

        digit_count = sum(
            character.isdigit()
            for character in phone
        )

        if digit_count < 7:
            raise ValueError(
                "Birthday phone must contain at least seven digits."
            )

        return phone

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        timezone_name = value.strip()

        if not timezone_name:
            raise ValueError(
                "Birthday timezone cannot be empty."
            )

        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown birthday timezone: {timezone_name}"
            ) from error

        return timezone_name

    @field_validator("reminder_days_before", mode="before")
    @classmethod
    def normalize_reminder_days(
        cls,
        values: list[int],
    ) -> list[int]:
        invalid_values = [
            value
            for value in values
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 0
                or value > 365
            )
        ]

        if invalid_values:
            raise ValueError(
                "Birthday reminder days must be integers "
                "between 0 and 365."
            )

        return sorted(
            set(values),
            reverse=True,
        )

    @field_validator("reminder_time")
    @classmethod
    def validate_reminder_time(
        cls,
        value: time,
    ) -> time:
        if value.tzinfo is not None:
            raise ValueError(
                "Birthday reminder_time must not include "
                "a timezone offset."
            )

        return value

    @field_validator(
        "leap_day_policy",
        mode="before",
    )
    @classmethod
    def normalize_leap_day_policy(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_birthday_date(self) -> Self:
        validation_year = (
            self.birth_year
            if self.birth_year is not None
            else 2000
        )

        try:
            date(
                validation_year,
                self.birth_month,
                self.birth_day,
            )
        except ValueError as error:
            raise ValueError(
                "Birthday month and day do not form a valid date."
            ) from error

        return self


class BirthdayCreateRequest(BirthdayBase):
    source_message_id: int | None = Field(
        default=None,
        gt=0,
    )
    source_memory_id: int | None = Field(
        default=None,
        gt=0,
    )
    birthday_metadata: dict[str, Any] | None = None


class BirthdayRead(BirthdayBase):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    status: BirthdayStatus

    source_message_id: int | None = None
    source_memory_id: int | None = None
    birthday_metadata: dict[str, Any] | None = None

    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_archive_state(self) -> Self:
        status = BirthdayStatus(self.status)

        if (
            status == BirthdayStatus.ACTIVE
            and self.archived_at is not None
        ):
            raise ValueError(
                "Active birthdays cannot define archived_at."
            )

        if (
            status == BirthdayStatus.ARCHIVED
            and self.archived_at is None
        ):
            raise ValueError(
                "Archived birthdays require archived_at."
            )

        return self


class BirthdayUpcomingRead(BirthdayRead):
    as_of_date: date
    next_occurrence: date
    days_until: int = Field(
        ge=0,
        le=366,
    )
    turning_age: int | None = Field(
        default=None,
        ge=0,
    )

    @model_validator(mode="after")
    def validate_upcoming_birthday(self) -> Self:
        if self.next_occurrence < self.as_of_date:
            raise ValueError(
                "Birthday next_occurrence cannot be earlier "
                "than as_of_date."
            )

        expected_days_until = (
            self.next_occurrence - self.as_of_date
        ).days

        if self.days_until != expected_days_until:
            raise ValueError(
                "Birthday days_until does not match as_of_date "
                "and next_occurrence."
            )

        if self.turning_age is not None:
            if self.birth_year is None:
                raise ValueError(
                    "turning_age requires birth_year."
                )

            expected_age = (
                self.next_occurrence.year - self.birth_year
            )

            if self.turning_age != expected_age:
                raise ValueError(
                    "Birthday turning_age does not match birth_year "
                    "and next_occurrence."
                )

        return self


class BirthdayListQuery(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    status: BirthdayStatus | None = None
    relationship: str | None = Field(
        default=None,
        max_length=100,
    )
    include_archived: bool = False
    upcoming_days: int = Field(
        default=365,
        ge=0,
        le=366,
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=100,
    )

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value

    @field_validator("relationship")
    @classmethod
    def normalize_relationship(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        relationship = value.strip()
        return relationship or None

class BirthdayEditRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
    )
    birth_month: int | None = Field(
        default=None,
        ge=1,
        le=12,
    )
    birth_day: int | None = Field(
        default=None,
        ge=1,
        le=31,
    )
    birth_year: int | None = Field(
        default=None,
        ge=1,
        le=9999,
    )

    relationship: str | None = Field(
        default=None,
        max_length=100,
    )
    email: str | None = Field(
        default=None,
        max_length=320,
    )
    phone: str | None = Field(
        default=None,
        max_length=50,
    )
    notes: str | None = Field(
        default=None,
        max_length=2000,
    )

    timezone: str | None = Field(
        default=None,
        max_length=100,
    )
    reminder_days_before: list[int] | None = Field(
        default=None,
        max_length=20,
    )
    reminder_time: time | None = None
    leap_day_policy: BirthdayLeapDayPolicy | None = None
    birthday_metadata: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def normalize_name(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            raise ValueError(
                "Birthday name cannot be null."
            )

        name = " ".join(value.split())

        if not name:
            raise ValueError(
                "Birthday name cannot be empty."
            )

        return name

    @field_validator(
        "relationship",
        "notes",
    )
    @classmethod
    def normalize_optional_text(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        normalized = value.strip()
        return normalized or None

    @field_validator("email")
    @classmethod
    def normalize_email(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        email = value.strip().lower()

        if not email:
            return None

        local_part, separator, domain = email.partition("@")

        if (
            not separator
            or not local_part
            or not domain
            or "." not in domain
            or " " in email
        ):
            raise ValueError(
                "Birthday email is invalid."
            )

        return email

    @field_validator("phone")
    @classmethod
    def normalize_phone(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        phone = value.strip()

        if not phone:
            return None

        allowed_characters = set(
            "0123456789+()- ."
        )

        if any(
            character not in allowed_characters
            for character in phone
        ):
            raise ValueError(
                "Birthday phone contains unsupported characters."
            )

        digit_count = sum(
            character.isdigit()
            for character in phone
        )

        if digit_count < 7:
            raise ValueError(
                "Birthday phone must contain at least seven digits."
            )

        return phone

    @field_validator("timezone")
    @classmethod
    def validate_timezone(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            raise ValueError(
                "Birthday timezone cannot be null."
            )

        timezone_name = value.strip()

        if not timezone_name:
            raise ValueError(
                "Birthday timezone cannot be empty."
            )

        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                f"Unknown birthday timezone: {timezone_name}"
            ) from error

        return timezone_name

    @field_validator(
        "reminder_days_before",
        mode="before",
    )
    @classmethod
    def normalize_reminder_days(
        cls,
        values: list[int] | None,
    ) -> list[int] | None:
        if values is None:
            raise ValueError(
                "Birthday reminder_days_before cannot be null."
            )

        invalid_values = [
            value
            for value in values
            if (
                not isinstance(value, int)
                or isinstance(value, bool)
                or value < 0
                or value > 365
            )
        ]

        if invalid_values:
            raise ValueError(
                "Birthday reminder days must be integers "
                "between 0 and 365."
            )

        return sorted(
            set(values),
            reverse=True,
        )

    @field_validator("reminder_time")
    @classmethod
    def validate_reminder_time(
        cls,
        value: time | None,
    ) -> time | None:
        if value is None:
            raise ValueError(
                "Birthday reminder_time cannot be null."
            )

        if value.tzinfo is not None:
            raise ValueError(
                "Birthday reminder_time must not include "
                "a timezone offset."
            )

        return value

    @field_validator(
        "leap_day_policy",
        mode="before",
    )
    @classmethod
    def normalize_leap_day_policy(cls, value):
        if value is None:
            raise ValueError(
                "Birthday leap_day_policy cannot be null."
            )

        if isinstance(value, str):
            return value.strip().lower()

        return value

    @model_validator(mode="after")
    def validate_edit_request(self) -> Self:
        if not self.model_fields_set:
            raise ValueError(
                "Birthday edit requires at least one field."
            )

        if (
            self.birth_month is not None
            and self.birth_day is not None
        ):
            validation_year = (
                self.birth_year
                if self.birth_year is not None
                else 2000
            )

            try:
                date(
                    validation_year,
                    self.birth_month,
                    self.birth_day,
                )
            except ValueError as error:
                raise ValueError(
                    "Birthday month and day do not form "
                    "a valid date."
                ) from error

        return self


class BirthdayUpdateRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        use_enum_values=True,
    )

    action: BirthdayAction

    @field_validator("action", mode="before")
    @classmethod
    def normalize_action(cls, value):
        if isinstance(value, str):
            return value.strip().lower()

        return value