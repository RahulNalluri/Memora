from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.daily_briefing import (
    DailyBriefingCreateRequest,
    DailyBriefingListQuery,
    DailyBriefingRead,
    DailyBriefingSection,
    DailyBriefingSourceItem,
)


def test_source_item_strips_text_and_accepts_email_url() -> None:
    item = DailyBriefingSourceItem(
        source_type="emails",
        source_external_id="mail-123",
        title="  Important mail ",
        summary="  Reply needed ",
        priority="high",
        url=" https://mail.google.com/mail/u/0/#inbox/mail-123 ",
        metadata={"sender": "test@example.com"},
    )

    assert item.source_type == "emails"
    assert item.title == "Important mail"
    assert item.summary == "Reply needed"
    assert item.priority == "high"
    assert item.url == "https://mail.google.com/mail/u/0/#inbox/mail-123"


def test_source_item_rejects_empty_title() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingSourceItem(
            source_type="tasks",
            source_id=1,
            title=" ",
        )


def test_source_item_rejects_invalid_type() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingSourceItem(
            source_type="unknown",
            source_id=1,
            title="Something",
        )


def test_section_accepts_items() -> None:
    section = DailyBriefingSection(
        section_type="birthdays",
        title=" Birthdays ",
        items=[
            DailyBriefingSourceItem(
                source_type="birthdays",
                source_id=1,
                title="Rahul birthday",
            )
        ],
        summary=" One birthday today ",
    )

    assert section.section_type == "birthdays"
    assert section.title == "Birthdays"
    assert section.summary == "One birthday today"
    assert len(section.items) == 1


def test_create_request_normalizes_source_counts() -> None:
    request = DailyBriefingCreateRequest(
        briefing_date=date(2026, 6, 25),
        title=" Morning Briefing ",
        status="generated",
        source_counts={
            " Tasks ": 2,
            "birthdays": 1,
        },
    )

    assert request.title == "Morning Briefing"
    assert request.status == "generated"
    assert request.source_counts == {
        "tasks": 2,
        "birthdays": 1,
    }


def test_create_request_rejects_negative_source_count() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingCreateRequest(
            briefing_date=date(2026, 6, 25),
            source_counts={"tasks": -1},
        )


def test_read_accepts_briefing_data() -> None:
    briefing = DailyBriefingRead(
        id=1,
        user_id=1,
        briefing_date=date(2026, 6, 25),
        title="Daily Briefing",
        status="generated",
        sections=[],
        generated_text="You have two tasks today.",
        source_counts={"tasks": 2},
        created_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
        updated_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
        generated_at=datetime(2026, 6, 25, 1, 1, tzinfo=UTC),
    )

    assert briefing.status == "generated"
    assert briefing.generated_text == "You have two tasks today."


def test_list_query_defaults_and_filters() -> None:
    query = DailyBriefingListQuery(status="generated")

    assert query.status == "generated"
    assert query.limit == 30


def test_list_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingListQuery(limit=101)
        
        
        
def test_source_item_requires_source_identity() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingSourceItem(
            source_type="tasks",
            title="Missing source",
        )


def test_read_rejects_generated_without_generated_at() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingRead(
            id=1,
            user_id=1,
            briefing_date=date(2026, 6, 25),
            title="Daily Briefing",
            status="generated",
            sections=[],
            generated_text="Briefing ready.",
            source_counts={},
            created_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
            updated_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
        )


def test_read_rejects_failed_without_error_message() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingRead(
            id=1,
            user_id=1,
            briefing_date=date(2026, 6, 25),
            title="Daily Briefing",
            status="failed",
            sections=[],
            source_counts={},
            created_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
            updated_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
        )


def test_read_rejects_archived_without_archived_at() -> None:
    with pytest.raises(ValidationError):
        DailyBriefingRead(
            id=1,
            user_id=1,
            briefing_date=date(2026, 6, 25),
            title="Daily Briefing",
            status="archived",
            sections=[],
            source_counts={},
            created_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
            updated_at=datetime(2026, 6, 25, 1, 0, tzinfo=UTC),
        )