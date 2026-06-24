from datetime import UTC, date, datetime, time

import pytest
from pydantic import ValidationError

from backend.app.schemas.birthday import (
    BirthdayCreateRequest,
    BirthdayListQuery,
    BirthdayRead,
    BirthdayUpcomingRead,
    BirthdayUpdateRequest,
)

from backend.app.schemas.birthday import (
    BirthdayCreateRequest,
    BirthdayEditRequest,
    BirthdayListQuery,
    BirthdayRead,
    BirthdayUpcomingRead,
    BirthdayUpdateRequest,
)


def valid_create_data() -> dict:
    return {
        "name": "  Rahul   Nalluri  ",
        "birth_month": 7,
        "birth_day": 10,
        "birth_year": 1990,
        "relationship": "  Friend  ",
        "email": " TEST@EXAMPLE.COM ",
        "phone": " +91 98765 43210 ",
        "notes": "  Close friend  ",
        "timezone": "Asia/Kolkata",
        "reminder_days_before": [0, 7, 1, 7],
        "reminder_time": time(9, 0),
        "leap_day_policy": "february_28",
    }


def valid_read_data() -> dict:
    return {
        **valid_create_data(),
        "name": "Rahul Nalluri",
        "relationship": "Friend",
        "email": "test@example.com",
        "phone": "+91 98765 43210",
        "notes": "Close friend",
        "reminder_days_before": [7, 1, 0],
        "id": 1,
        "user_id": 1,
        "status": "active",
        "source_message_id": None,
        "source_memory_id": None,
        "birthday_metadata": {},
        "created_at": datetime(2026, 6, 24, 10, 0),
        "updated_at": datetime(2026, 6, 24, 10, 0),
        "archived_at": None,
    }


def test_create_birthday_accepts_and_normalizes_data() -> None:
    request = BirthdayCreateRequest(**valid_create_data())

    assert request.name == "Rahul Nalluri"
    assert request.relationship == "Friend"
    assert request.email == "test@example.com"
    assert request.phone == "+91 98765 43210"
    assert request.notes == "Close friend"
    assert request.reminder_days_before == [7, 1, 0]


def test_create_birthday_accepts_unknown_year_and_february_29() -> None:
    data = valid_create_data()
    data.update(
        {
            "birth_month": 2,
            "birth_day": 29,
            "birth_year": None,
        }
    )

    request = BirthdayCreateRequest(**data)

    assert request.birth_year is None
    assert request.birth_day == 29


def test_create_birthday_rejects_invalid_calendar_date() -> None:
    data = valid_create_data()
    data.update(
        {
            "birth_month": 4,
            "birth_day": 31,
        }
    )

    with pytest.raises(
        ValidationError,
        match="do not form a valid date",
    ):
        BirthdayCreateRequest(**data)


def test_create_birthday_rejects_february_29_in_non_leap_year() -> None:
    data = valid_create_data()
    data.update(
        {
            "birth_month": 2,
            "birth_day": 29,
            "birth_year": 2025,
        }
    )

    with pytest.raises(
        ValidationError,
        match="do not form a valid date",
    ):
        BirthdayCreateRequest(**data)


def test_create_birthday_normalizes_leap_day_policy() -> None:
    data = valid_create_data()
    data["leap_day_policy"] = "MARCH_1"

    request = BirthdayCreateRequest(**data)

    assert request.leap_day_policy == "march_1"


def test_create_birthday_rejects_invalid_timezone() -> None:
    data = valid_create_data()
    data["timezone"] = "Invalid/Timezone"

    with pytest.raises(
        ValidationError,
        match="Unknown birthday timezone",
    ):
        BirthdayCreateRequest(**data)


def test_create_birthday_rejects_timezone_aware_reminder_time() -> None:
    data = valid_create_data()
    data["reminder_time"] = time(9, 0, tzinfo=UTC)

    with pytest.raises(
        ValidationError,
        match="must not include a timezone offset",
    ):
        BirthdayCreateRequest(**data)


@pytest.mark.parametrize(
    "reminder_days",
    [
        [-1],
        [366],
        [True],
    ],
)
def test_create_birthday_rejects_invalid_reminder_days(
    reminder_days,
) -> None:
    data = valid_create_data()
    data["reminder_days_before"] = reminder_days

    with pytest.raises(
        ValidationError,
        match="between 0 and 365",
    ):
        BirthdayCreateRequest(**data)


def test_create_birthday_rejects_invalid_email() -> None:
    data = valid_create_data()
    data["email"] = "not-an-email"

    with pytest.raises(
        ValidationError,
        match="email is invalid",
    ):
        BirthdayCreateRequest(**data)


def test_create_birthday_rejects_invalid_phone() -> None:
    data = valid_create_data()
    data["phone"] = "call-me"

    with pytest.raises(
        ValidationError,
        match="unsupported characters",
    ):
        BirthdayCreateRequest(**data)


def test_active_birthday_rejects_archived_timestamp() -> None:
    data = valid_read_data()
    data["archived_at"] = datetime(2026, 6, 24, 10, 0)

    with pytest.raises(
        ValidationError,
        match="Active birthdays cannot define archived_at",
    ):
        BirthdayRead(**data)


def test_archived_birthday_requires_archived_timestamp() -> None:
    data = valid_read_data()
    data["status"] = "archived"

    with pytest.raises(
        ValidationError,
        match="Archived birthdays require archived_at",
    ):
        BirthdayRead(**data)


def test_archived_birthday_accepts_valid_state() -> None:
    data = valid_read_data()
    data.update(
        {
            "status": "archived",
            "archived_at": datetime(2026, 6, 24, 10, 0),
        }
    )

    birthday = BirthdayRead(**data)

    assert birthday.status == "archived"
    assert birthday.archived_at is not None


def test_upcoming_birthday_accepts_valid_calculation() -> None:
    data = valid_read_data()
    data.update(
        {
            "as_of_date": date(2026, 6, 24),
            "next_occurrence": date(2026, 7, 10),
            "days_until": 16,
            "turning_age": 36,
        }
    )

    birthday = BirthdayUpcomingRead(**data)

    assert birthday.days_until == 16
    assert birthday.turning_age == 36


def test_upcoming_birthday_rejects_past_occurrence() -> None:
    data = valid_read_data()
    data.update(
        {
            "as_of_date": date(2026, 6, 24),
            "next_occurrence": date(2026, 6, 23),
            "days_until": 0,
            "turning_age": 36,
        }
    )

    with pytest.raises(
        ValidationError,
        match="cannot be earlier than as_of_date",
    ):
        BirthdayUpcomingRead(**data)


def test_upcoming_birthday_rejects_wrong_days_until() -> None:
    data = valid_read_data()
    data.update(
        {
            "as_of_date": date(2026, 6, 24),
            "next_occurrence": date(2026, 7, 10),
            "days_until": 15,
            "turning_age": 36,
        }
    )

    with pytest.raises(
        ValidationError,
        match="days_until does not match",
    ):
        BirthdayUpcomingRead(**data)


def test_upcoming_birthday_rejects_age_without_year() -> None:
    data = valid_read_data()
    data.update(
        {
            "birth_year": None,
            "as_of_date": date(2026, 6, 24),
            "next_occurrence": date(2026, 7, 10),
            "days_until": 16,
            "turning_age": 36,
        }
    )

    with pytest.raises(
        ValidationError,
        match="turning_age requires birth_year",
    ):
        BirthdayUpcomingRead(**data)


def test_upcoming_birthday_rejects_wrong_turning_age() -> None:
    data = valid_read_data()
    data.update(
        {
            "as_of_date": date(2026, 6, 24),
            "next_occurrence": date(2026, 7, 10),
            "days_until": 16,
            "turning_age": 35,
        }
    )

    with pytest.raises(
        ValidationError,
        match="turning_age does not match",
    ):
        BirthdayUpcomingRead(**data)


def test_birthday_list_query_normalizes_filters() -> None:
    query = BirthdayListQuery(
        status="ACTIVE",
        relationship="  Family  ",
        include_archived=True,
        upcoming_days=30,
        limit=25,
    )

    assert query.status == "active"
    assert query.relationship == "Family"
    assert query.upcoming_days == 30
    assert query.limit == 25


def test_birthday_update_request_normalizes_action() -> None:
    request = BirthdayUpdateRequest(action="ARCHIVE")

    assert request.action == "archive"


def test_birthday_update_request_rejects_invalid_action() -> None:
    with pytest.raises(ValidationError):
        BirthdayUpdateRequest(action="delete")
        
        

def test_birthday_edit_requires_at_least_one_field() -> None:
    with pytest.raises(
        ValidationError,
        match="requires at least one field",
    ):
        BirthdayEditRequest()


def test_birthday_edit_normalizes_partial_fields() -> None:
    request = BirthdayEditRequest(
        name="  Rahul   Kumar ",
        email=" NEW@EXAMPLE.COM ",
        reminder_days_before=[0, 7, 1, 7],
    )

    assert request.name == "Rahul Kumar"
    assert request.email == "new@example.com"
    assert request.reminder_days_before == [7, 1, 0]


def test_birthday_edit_allows_clearing_optional_fields() -> None:
    request = BirthdayEditRequest(
        birth_year=None,
        relationship=None,
        email=None,
        phone=None,
        notes=None,
        birthday_metadata=None,
    )

    assert "birth_year" in request.model_fields_set
    assert "relationship" in request.model_fields_set
    assert request.birth_year is None
    assert request.email is None


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("name", None),
        ("timezone", None),
        ("reminder_days_before", None),
        ("reminder_time", None),
        ("leap_day_policy", None),
    ],
)
def test_birthday_edit_rejects_null_required_fields(
    field_name: str,
    value,
) -> None:
    with pytest.raises(ValidationError):
        BirthdayEditRequest(
            **{field_name: value}
        )


def test_birthday_edit_rejects_invalid_complete_date() -> None:
    with pytest.raises(
        ValidationError,
        match="do not form a valid date",
    ):
        BirthdayEditRequest(
            birth_month=4,
            birth_day=31,
        )