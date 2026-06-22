from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Conversation, Memory, Message, User
from backend.app.services.habit import (
    HabitEndedError,
    HabitNotFoundError,
    HabitService,
    HabitSourceNotFoundError,
    InvalidHabitDataError,
    InvalidHabitFrequencyError,
    InvalidHabitScheduleModeError,
    InvalidHabitStateTransitionError,
    InvalidHabitStatusError,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = TestingSessionLocal()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def test_create_daily_habit(db_session: Session) -> None:
    service = HabitService(db=db_session)

    habit = service.create_habit(
        title="  Drink water  ",
        description="  Drink eight glasses every day.  ",
        target_count=8,
        start_date=date(2026, 6, 22),
        timezone="Asia/Kolkata",
        reminder_times=[time(18, 0), time(9, 0)],
    )

    assert habit.id is not None
    assert habit.title == "Drink water"
    assert habit.description == "Drink eight glasses every day."
    assert habit.status == "active"
    assert habit.frequency == "daily"
    assert habit.schedule_mode == "fixed"
    assert habit.target_count == 8
    assert habit.start_date == date(2026, 6, 22)
    assert habit.timezone == "Asia/Kolkata"
    assert habit.reminder_times == ["09:00:00", "18:00:00"]
    assert habit.current_streak == 0
    assert habit.longest_streak == 0
    assert habit.total_completions == 0


def test_create_habit_defaults_start_date_using_timezone(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    habit = service.create_habit(
        title="Read",
        timezone="Asia/Kolkata",
    )

    expected_date = datetime.now(ZoneInfo("Asia/Kolkata")).date()

    assert habit.start_date == expected_date


def test_create_flexible_weekly_habit(db_session: Session) -> None:
    service = HabitService(db=db_session)

    habit = service.create_habit(
        title="Exercise three times",
        frequency="WEEKLY",
        target_count=3,
        start_date=date(2026, 6, 22),
    )

    assert habit.frequency == "weekly"
    assert habit.schedule_mode == "flexible"
    assert habit.target_count == 3
    assert habit.days_of_week == []


def test_create_fixed_weekly_habit(db_session: Session) -> None:
    service = HabitService(db=db_session)

    habit = service.create_habit(
        title="Exercise",
        frequency="weekly",
        schedule_mode="fixed",
        target_count=3,
        days_of_week=[4, 0, 2, 2],
        start_date=date(2026, 6, 22),
    )

    assert habit.schedule_mode == "fixed"
    assert habit.days_of_week == [0, 2, 4]


def test_create_fixed_monthly_habit_applies_overflow_default(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    habit = service.create_habit(
        title="Review goals",
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        start_date=date(2026, 6, 22),
    )

    assert habit.frequency == "monthly"
    assert habit.schedule_mode == "fixed"
    assert habit.day_of_month == 31
    assert habit.monthly_overflow_policy == "last_day"


def test_create_habit_rejects_invalid_schedule(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    with pytest.raises(
        InvalidHabitDataError,
        match="Invalid habit data",
    ):
        service.create_habit(
            title="Invalid daily habit",
            frequency="daily",
            days_of_week=[0],
        )


def test_create_habit_rejects_end_before_resolved_start(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    with pytest.raises(
        InvalidHabitDataError,
        match="resolved start_date",
    ):
        service.create_habit(
            title="Invalid date habit",
            timezone="UTC",
            end_date=date(2020, 1, 1),
        )


def test_create_habit_rejects_missing_source_message(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    with pytest.raises(
        HabitSourceNotFoundError,
        match="Source message not found",
    ):
        service.create_habit(
            title="Read",
            source_message_id=999,
        )


def test_create_habit_rejects_missing_source_memory(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    with pytest.raises(
        HabitSourceNotFoundError,
        match="Source memory not found",
    ):
        service.create_habit(
            title="Read",
            source_memory_id=999,
        )


def test_create_habit_can_link_to_message_and_memory(
    db_session: Session,
) -> None:
    conversation = Conversation(
        user_id=1,
        title="Habits",
    )
    db_session.add(conversation)
    db_session.flush()

    message = Message(
        user_id=1,
        conversation_id=conversation.id,
        role="user",
        content="I want to read every day.",
    )
    db_session.add(message)
    db_session.flush()

    memory = Memory(
        user_id=1,
        source_message_id=message.id,
        raw_input="I want to read every day.",
        summary="User wants to read every day.",
        intent="create_habit",
        memory_type="habit",
        importance_score=7,
        confidence_score=0.9,
        should_store=True,
        is_active=True,
    )
    db_session.add(memory)
    db_session.commit()

    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Read",
        source_message_id=message.id,
        source_memory_id=memory.id,
    )

    assert habit.source_message_id == message.id
    assert habit.source_memory_id == memory.id


def test_list_habits_excludes_archived_by_default(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    active = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )
    archived = service.create_habit(
        title="Exercise",
        start_date=date(2026, 6, 22),
    )
    service.archive_habit(habit_id=archived.id)

    habits = service.list_habits()

    assert [habit.id for habit in habits] == [active.id]


def test_list_habits_can_include_archived(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    active = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )
    archived = service.create_habit(
        title="Exercise",
        start_date=date(2026, 6, 22),
    )
    service.archive_habit(habit_id=archived.id)

    habits = service.list_habits(include_archived=True)

    assert {habit.id for habit in habits} == {
        active.id,
        archived.id,
    }


def test_list_habits_filters_status_frequency_and_schedule(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    target = service.create_habit(
        title="Exercise three times",
        frequency="weekly",
        schedule_mode="flexible",
        target_count=3,
        start_date=date(2026, 6, 22),
    )
    service.create_habit(
        title="Read",
        frequency="daily",
        start_date=date(2026, 6, 22),
    )

    habits = service.list_habits(
        status="ACTIVE",
        frequency="WEEKLY",
        schedule_mode="FLEXIBLE",
    )

    assert [habit.id for habit in habits] == [target.id]


def test_list_habits_rejects_invalid_filters(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)

    with pytest.raises(InvalidHabitStatusError):
        service.list_habits(status="deleted")

    with pytest.raises(InvalidHabitFrequencyError):
        service.list_habits(frequency="yearly")

    with pytest.raises(InvalidHabitScheduleModeError):
        service.list_habits(schedule_mode="random")


def test_list_habits_respects_limit(db_session: Session) -> None:
    service = HabitService(db=db_session)

    service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )
    service.create_habit(
        title="Exercise",
        start_date=date(2026, 6, 22),
    )

    habits = service.list_habits(limit=1)

    assert len(habits) == 1


def test_pause_habit(db_session: Session) -> None:
    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )

    paused = service.pause_habit(habit_id=habit.id)

    assert paused.status == "paused"
    assert paused.paused_at is not None
    assert paused.archived_at is None


def test_pause_habit_is_idempotent(db_session: Session) -> None:
    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )

    first = service.pause_habit(habit_id=habit.id)
    first_paused_at = first.paused_at
    second = service.pause_habit(habit_id=habit.id)

    assert second.status == "paused"
    assert second.paused_at == first_paused_at


def test_resume_habit(db_session: Session) -> None:
    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )
    service.pause_habit(habit_id=habit.id)

    resumed = service.resume_habit(habit_id=habit.id)

    assert resumed.status == "active"
    assert resumed.paused_at is None
    assert resumed.archived_at is None


def test_ended_habit_cannot_be_resumed(db_session: Session) -> None:
    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Historical habit",
        start_date=date(2020, 1, 1),
        end_date=date(2020, 1, 31),
        timezone="UTC",
    )
    service.pause_habit(habit_id=habit.id)

    with pytest.raises(
        HabitEndedError,
        match="ended habit cannot be resumed",
    ):
        service.resume_habit(habit_id=habit.id)


def test_archive_habit(db_session: Session) -> None:
    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )

    archived = service.archive_habit(habit_id=habit.id)

    assert archived.status == "archived"
    assert archived.archived_at is not None
    assert archived.paused_at is None


def test_archived_habit_cannot_be_paused_or_resumed(
    db_session: Session,
) -> None:
    service = HabitService(db=db_session)
    habit = service.create_habit(
        title="Read",
        start_date=date(2026, 6, 22),
    )
    service.archive_habit(habit_id=habit.id)

    with pytest.raises(InvalidHabitStateTransitionError):
        service.pause_habit(habit_id=habit.id)

    with pytest.raises(InvalidHabitStateTransitionError):
        service.resume_habit(habit_id=habit.id)


def test_missing_habit_raises_error(db_session: Session) -> None:
    service = HabitService(db=db_session)

    with pytest.raises(HabitNotFoundError):
        service.pause_habit(habit_id=999)


def test_habits_are_scoped_by_user(db_session: Session) -> None:
    second_user = User(
        id=2,
        email="second@memora.local",
        display_name="Second User",
        role="user",
    )
    db_session.add(second_user)
    db_session.commit()

    service = HabitService(db=db_session)
    second_user_habit = service.create_habit(
        title="Second user habit",
        start_date=date(2026, 6, 22),
        user_id=2,
    )

    assert service.get_habit(
        habit_id=second_user_habit.id,
        user_id=1,
    ) is None

    assert service.list_habits(user_id=1) == []

    second_user_habits = service.list_habits(user_id=2)

    assert [habit.id for habit in second_user_habits] == [
        second_user_habit.id
    ]