from datetime import date, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import (
    Birthday,
    Conversation,
    Memory,
    Message,
    User,
)
from backend.app.services.birthday import (
    BirthdayNotFoundError,
    BirthdayService,
    BirthdaySourceNotFoundError,
    DuplicateBirthdayError,
    InvalidBirthdayDataError,
    InvalidBirthdayStatusError,
)

from backend.app.schemas.birthday import BirthdayEditRequest


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    testing_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = testing_session()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def create_birthday(
    db_session: Session,
    **overrides,
) -> Birthday:
    values = {
        "name": "Rahul Nalluri",
        "birth_month": 7,
        "birth_day": 10,
        "birth_year": 1990,
        "relationship": "Friend",
        "timezone": "Asia/Kolkata",
        "reminder_days_before": [7, 1, 0],
        "reminder_time": time(9, 0),
        "user_id": 1,
    }
    values.update(overrides)

    return BirthdayService(
        db=db_session
    ).create_birthday(**values)


def create_source_records(
    db_session: Session,
) -> tuple[Message, Memory]:
    conversation = Conversation(
        user_id=1,
        title="Birthday",
    )
    db_session.add(conversation)
    db_session.flush()

    message = Message(
        user_id=1,
        conversation_id=conversation.id,
        role="user",
        content="Rahul's birthday is July 10.",
    )
    db_session.add(message)
    db_session.flush()

    memory = Memory(
        user_id=1,
        source_message_id=message.id,
        raw_input="Rahul's birthday is July 10.",
        summary="Rahul's birthday is July 10.",
        intent="create_birthday",
        memory_type="birthday",
        importance_score=8,
        confidence_score=0.95,
        should_store=True,
        is_active=True,
    )
    db_session.add(memory)
    db_session.commit()
    db_session.refresh(message)
    db_session.refresh(memory)

    return message, memory


def test_create_birthday_normalizes_and_saves_data(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    birthday = service.create_birthday(
        name="  Rahul   Nalluri ",
        birth_month=7,
        birth_day=10,
        birth_year=1990,
        relationship=" Friend ",
        email=" TEST@EXAMPLE.COM ",
        phone=" +91 98765 43210 ",
        notes=" Close friend ",
        timezone="Asia/Kolkata",
        reminder_days_before=[0, 7, 1, 7],
        reminder_time=time(9, 0),
        birthday_metadata={"source": "manual"},
        user_id=1,
    )

    assert birthday.id is not None
    assert birthday.name == "Rahul Nalluri"
    assert birthday.normalized_name == "rahul nalluri"
    assert birthday.relationship == "Friend"
    assert birthday.email == "test@example.com"
    assert birthday.phone == "+91 98765 43210"
    assert birthday.notes == "Close friend"
    assert birthday.status == "active"
    assert birthday.reminder_days_before == [7, 1, 0]
    assert birthday.birthday_metadata == {
        "source": "manual"
    }


def test_create_birthday_links_valid_sources(
    db_session: Session,
) -> None:
    message, memory = create_source_records(db_session)
    service = BirthdayService(db=db_session)

    birthday = service.create_birthday(
        name="Rahul",
        birth_month=7,
        birth_day=10,
        source_message_id=message.id,
        source_memory_id=memory.id,
        user_id=1,
    )

    assert birthday.source_message_id == message.id
    assert birthday.source_memory_id == memory.id


def test_create_birthday_rejects_missing_source_message(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    with pytest.raises(
        BirthdaySourceNotFoundError,
        match="Source message not found",
    ):
        service.create_birthday(
            name="Rahul",
            birth_month=7,
            birth_day=10,
            source_message_id=999,
            user_id=1,
        )


def test_create_birthday_rejects_missing_source_memory(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    with pytest.raises(
        BirthdaySourceNotFoundError,
        match="Source memory not found",
    ):
        service.create_birthday(
            name="Rahul",
            birth_month=7,
            birth_day=10,
            source_memory_id=999,
            user_id=1,
        )


def test_create_birthday_rejects_inactive_source_memory(
    db_session: Session,
) -> None:
    _, memory = create_source_records(db_session)
    memory.is_active = False
    db_session.commit()

    service = BirthdayService(db=db_session)

    with pytest.raises(
        BirthdaySourceNotFoundError,
        match="Source memory not found",
    ):
        service.create_birthday(
            name="Rahul",
            birth_month=7,
            birth_day=10,
            source_memory_id=memory.id,
            user_id=1,
        )


def test_create_birthday_rejects_duplicate(
    db_session: Session,
) -> None:
    create_birthday(db_session)
    service = BirthdayService(db=db_session)

    with pytest.raises(
        DuplicateBirthdayError,
        match="same name and date",
    ):
        service.create_birthday(
            name=" RAHUL   NALLURI ",
            birth_month=7,
            birth_day=10,
            birth_year=None,
            user_id=1,
        )


def test_duplicate_protection_is_scoped_by_user(
    db_session: Session,
) -> None:
    create_birthday(db_session)

    second_user = User(
        id=2,
        email="second@memora.local",
        display_name="Second User",
        role="user",
    )
    db_session.add(second_user)
    db_session.commit()

    second = create_birthday(
        db_session,
        user_id=2,
    )

    assert second.user_id == 2


def test_create_birthday_rejects_future_birth_date(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    with pytest.raises(
        InvalidBirthdayDataError,
        match="cannot be in the future",
    ):
        service.create_birthday(
            name="Future Person",
            birth_month=1,
            birth_day=1,
            birth_year=9999,
            user_id=1,
        )


def test_get_birthday_is_scoped_by_user(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayService(db=db_session)

    assert service.get_birthday(
        birthday_id=birthday.id,
        user_id=1,
    ) is not None

    assert service.get_birthday(
        birthday_id=birthday.id,
        user_id=2,
    ) is None


def test_list_birthdays_excludes_archived_by_default(
    db_session: Session,
) -> None:
    active = create_birthday(
        db_session,
        name="Active",
        birth_day=10,
    )
    archived = create_birthday(
        db_session,
        name="Archived",
        birth_day=11,
    )

    service = BirthdayService(db=db_session)
    service.archive_birthday(
        birthday_id=archived.id,
        user_id=1,
    )

    birthdays = service.list_birthdays(user_id=1)

    assert [item.id for item in birthdays] == [
        active.id
    ]


def test_list_birthdays_can_include_archived(
    db_session: Session,
) -> None:
    active = create_birthday(
        db_session,
        name="Active",
        birth_day=10,
    )
    archived = create_birthday(
        db_session,
        name="Archived",
        birth_day=11,
    )

    service = BirthdayService(db=db_session)
    service.archive_birthday(
        birthday_id=archived.id,
        user_id=1,
    )

    birthdays = service.list_birthdays(
        include_archived=True,
        user_id=1,
    )

    assert {item.id for item in birthdays} == {
        active.id,
        archived.id,
    }


def test_list_birthdays_filters_relationship_case_insensitively(
    db_session: Session,
) -> None:
    family = create_birthday(
        db_session,
        name="Family Member",
        birth_day=10,
        relationship="Family",
    )
    create_birthday(
        db_session,
        name="Work Friend",
        birth_day=11,
        relationship="Colleague",
    )

    service = BirthdayService(db=db_session)
    birthdays = service.list_birthdays(
        relationship=" family ",
        user_id=1,
    )

    assert [item.id for item in birthdays] == [
        family.id
    ]


def test_list_birthdays_rejects_invalid_status(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    with pytest.raises(
        InvalidBirthdayStatusError,
        match="Invalid birthday status",
    ):
        service.list_birthdays(
            status="deleted",
            user_id=1,
        )


def test_upcoming_birthdays_are_filtered_and_sorted(
    db_session: Session,
) -> None:
    today = create_birthday(
        db_session,
        name="Today",
        birth_month=6,
        birth_day=24,
        birth_year=1990,
    )
    tomorrow = create_birthday(
        db_session,
        name="Tomorrow",
        birth_month=6,
        birth_day=25,
        birth_year=None,
    )
    create_birthday(
        db_session,
        name="Far Away",
        birth_month=12,
        birth_day=31,
        birth_year=1990,
    )

    service = BirthdayService(db=db_session)
    upcoming = service.list_upcoming_birthdays(
        as_of_date=date(2026, 6, 24),
        upcoming_days=30,
        user_id=1,
    )

    assert [item.id for item in upcoming] == [
        today.id,
        tomorrow.id,
    ]
    assert upcoming[0].days_until == 0
    assert upcoming[0].turning_age == 36
    assert upcoming[1].days_until == 1
    assert upcoming[1].turning_age is None


def test_upcoming_birthdays_respect_leap_day_policy(
    db_session: Session,
) -> None:
    leap = create_birthday(
        db_session,
        name="Leap Person",
        birth_month=2,
        birth_day=29,
        birth_year=2004,
        leap_day_policy="march_1",
    )

    service = BirthdayService(db=db_session)
    upcoming = service.list_upcoming_birthdays(
        as_of_date=date(2026, 2, 27),
        upcoming_days=5,
        user_id=1,
    )

    assert len(upcoming) == 1
    assert upcoming[0].id == leap.id
    assert upcoming[0].next_occurrence == date(
        2026,
        3,
        1,
    )
    assert upcoming[0].days_until == 2
    assert upcoming[0].turning_age == 22


def test_archive_and_restore_birthday(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayService(db=db_session)

    archived = service.archive_birthday(
        birthday_id=birthday.id,
        user_id=1,
    )

    assert archived.status == "archived"
    assert archived.archived_at is not None

    restored = service.restore_birthday(
        birthday_id=birthday.id,
        user_id=1,
    )

    assert restored.status == "active"
    assert restored.archived_at is None


def test_archive_and_restore_are_idempotent(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayService(db=db_session)

    first_archive = service.archive_birthday(
        birthday_id=birthday.id,
        user_id=1,
    )
    archived_at = first_archive.archived_at

    second_archive = service.archive_birthday(
        birthday_id=birthday.id,
        user_id=1,
    )

    assert second_archive.archived_at == archived_at

    first_restore = service.restore_birthday(
        birthday_id=birthday.id,
        user_id=1,
    )
    second_restore = service.restore_birthday(
        birthday_id=birthday.id,
        user_id=1,
    )

    assert first_restore.status == "active"
    assert second_restore.status == "active"


def test_archive_missing_birthday_raises_error(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    with pytest.raises(
        BirthdayNotFoundError,
        match="Birthday not found",
    ):
        service.archive_birthday(
            birthday_id=999,
            user_id=1,
        )
        
def test_update_birthday_changes_editable_fields(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        email="old@example.com",
        reminder_days_before=[7, 1, 0],
    )
    service = BirthdayService(db=db_session)

    updated = service.update_birthday(
        birthday_id=birthday.id,
        request=BirthdayEditRequest(
            name="Rahul Kumar",
            relationship="Family",
            email="new@example.com",
            reminder_days_before=[30, 7, 0],
            reminder_time=time(8, 30),
            timezone="UTC",
        ),
        user_id=1,
    )

    assert updated.name == "Rahul Kumar"
    assert updated.normalized_name == "rahul kumar"
    assert updated.relationship == "Family"
    assert updated.email == "new@example.com"
    assert updated.reminder_days_before == [30, 7, 0]
    assert updated.reminder_time == time(8, 30)
    assert updated.timezone == "UTC"


def test_update_birthday_can_clear_optional_fields(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        email="old@example.com",
        phone="+91 98765 43210",
        notes="Old note",
        relationship="Friend",
    )
    service = BirthdayService(db=db_session)

    updated = service.update_birthday(
        birthday_id=birthday.id,
        request=BirthdayEditRequest(
            birth_year=None,
            email=None,
            phone=None,
            notes=None,
            relationship=None,
            birthday_metadata=None,
        ),
        user_id=1,
    )

    assert updated.birth_year is None
    assert updated.email is None
    assert updated.phone is None
    assert updated.notes is None
    assert updated.relationship is None
    assert updated.birthday_metadata is None


def test_update_birthday_revalidates_merged_date(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        birth_month=1,
        birth_day=31,
    )
    service = BirthdayService(db=db_session)

    with pytest.raises(
        InvalidBirthdayDataError,
        match="valid date",
    ):
        service.update_birthday(
            birthday_id=birthday.id,
            request=BirthdayEditRequest(
                birth_month=4,
            ),
            user_id=1,
        )


def test_update_birthday_rejects_duplicate(
    db_session: Session,
) -> None:
    create_birthday(
        db_session,
        name="Rahul",
        birth_month=7,
        birth_day=10,
    )
    second = create_birthday(
        db_session,
        name="Anita",
        birth_month=8,
        birth_day=15,
    )
    service = BirthdayService(db=db_session)

    with pytest.raises(
        DuplicateBirthdayError,
        match="same name and date",
    ):
        service.update_birthday(
            birthday_id=second.id,
            request=BirthdayEditRequest(
                name="RAHUL",
                birth_month=7,
                birth_day=10,
            ),
            user_id=1,
        )


def test_update_birthday_rejects_future_birth_date(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    service = BirthdayService(db=db_session)

    with pytest.raises(
        InvalidBirthdayDataError,
        match="cannot be in the future",
    ):
        service.update_birthday(
            birthday_id=birthday.id,
            request=BirthdayEditRequest(
                birth_year=9999,
            ),
            user_id=1,
        )


def test_update_birthday_preserves_sources(
    db_session: Session,
) -> None:
    message, memory = create_source_records(db_session)
    birthday = BirthdayService(
        db=db_session
    ).create_birthday(
        name="Rahul",
        birth_month=7,
        birth_day=10,
        source_message_id=message.id,
        source_memory_id=memory.id,
        user_id=1,
    )

    updated = BirthdayService(
        db=db_session
    ).update_birthday(
        birthday_id=birthday.id,
        request=BirthdayEditRequest(
            relationship="Family",
        ),
        user_id=1,
    )

    assert updated.source_message_id == message.id
    assert updated.source_memory_id == memory.id


def test_update_missing_birthday_raises_error(
    db_session: Session,
) -> None:
    service = BirthdayService(db=db_session)

    with pytest.raises(
        BirthdayNotFoundError,
        match="Birthday not found",
    ):
        service.update_birthday(
            birthday_id=999,
            request=BirthdayEditRequest(
                relationship="Friend",
            ),
            user_id=1,
        )