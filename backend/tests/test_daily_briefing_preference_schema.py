from datetime import UTC, datetime, time, timedelta, timezone

import pytest
from pydantic import ValidationError

from backend.app.schemas.daily_briefing_preference import (
    DailyBriefingPreferenceCreateRequest,
    DailyBriefingPreferenceRead,
    DailyBriefingPreferenceUpdateRequest,
)


def test_create_preference_normalizes_values() -> None:
    request = DailyBriefingPreferenceCreateRequest(
        delivery_time=time(7, 30),
        timezone=" Asia/Kolkata ",
        schedule_type=" WEEKDAYS ",
        notification_channel=" PUSH ",
        selected_email_account_ids=[3, 1, 3],
    )

    assert request.delivery_time == time(7, 30)
    assert request.timezone == "Asia/Kolkata"
    assert request.schedule_type == "weekdays"
    assert request.notification_channel == "push"
    assert request.selected_email_account_ids == [3, 1]


def test_create_preference_requires_delivery_time() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingPreferenceCreateRequest()


def test_create_preference_rejects_aware_delivery_time() -> None:
    with pytest.raises(
        ValidationError,
        match="delivery_time must be timezone-naive",
    ):
        DailyBriefingPreferenceCreateRequest(
            delivery_time=time(
                7,
                0,
                tzinfo=timezone(timedelta(hours=5, minutes=30)),
            )
        )


def test_create_preference_rejects_seconds() -> None:
    with pytest.raises(
        ValidationError,
        match="delivery_time must use minute precision",
    ):
        DailyBriefingPreferenceCreateRequest(
            delivery_time=time(7, 0, 30),
        )


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("timezone", "Mars/Olympus"),
        ("timezone", "UTC"),
        ("schedule_type", "monthly"),
        ("notification_channel", "whatsapp"),
        ("selected_email_account_ids", [0]),
    ],
)
def test_create_preference_rejects_invalid_values(
    field_name: str,
    value,
) -> None:
    payload = {
        "delivery_time": time(7, 0),
        field_name: value,
    }

    with pytest.raises(ValidationError):
        DailyBriefingPreferenceCreateRequest(**payload)


def test_update_preference_rejects_empty_request() -> None:
    with pytest.raises(
        ValidationError,
        match="At least one preference field is required",
    ):
        DailyBriefingPreferenceUpdateRequest()


def test_update_preference_rejects_explicit_null() -> None:
    with pytest.raises(
        ValidationError,
        match="Preference fields cannot be null",
    ):
        DailyBriefingPreferenceUpdateRequest(delivery_time=None)


def test_update_preference_can_clear_selected_accounts() -> None:
    request = DailyBriefingPreferenceUpdateRequest(
        selected_email_account_ids=[]
    )

    assert request.selected_email_account_ids == []


def test_read_preference_exposes_safe_accounts_and_ist_timestamps() -> None:
    preference = DailyBriefingPreferenceRead(
        id=1,
        user_id=1,
        delivery_time=time(7, 0),
        timezone="Asia/Kolkata",
        schedule_type="daily",
        enabled=True,
        notification_channel="in_app",
        selected_email_accounts=[
            {
                "id": 2,
                "provider": "gmail",
                "email_address": "user@example.com",
                "display_name": "Work",
                "status": "active",
            }
        ],
        next_run_at=datetime(2026, 7, 20, 1, 30),
        created_at=datetime(2026, 7, 19, 12, 0, tzinfo=UTC),
        updated_at=datetime(2026, 7, 19, 12, 0, tzinfo=UTC),
    )

    assert preference.next_run_at.isoformat() == (
        "2026-07-20T07:00:00+05:30"
    )
    assert preference.created_at.utcoffset() == timedelta(
        hours=5,
        minutes=30,
    )
    assert preference.selected_email_accounts[0].email_address == (
        "user@example.com"
    )
