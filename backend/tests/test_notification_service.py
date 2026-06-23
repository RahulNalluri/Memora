from datetime import datetime, timedelta
from datetime import date, datetime, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.conversation import ConversationService
from backend.app.services.memory import MemoryService
from backend.app.services.notification import (
    EmptyNotificationMessageError,
    EmptyNotificationTitleError,
    InvalidNotificationChannelError,
    InvalidNotificationPriorityError,
    InvalidNotificationScheduleError,
    InvalidNotificationStatusError,
    InvalidNotificationTypeError,
    NotificationNotFoundError,
    NotificationService,
    NotificationSourceNotFoundError,
)
from backend.app.services.reminder import ReminderService
from backend.app.services.task import TaskService


@pytest.fixture
def db_session():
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


def future_datetime(hours: int = 1) -> datetime:
    return datetime.now() + timedelta(hours=hours)


def make_memory_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Remind me to watch Fight Club tomorrow evening.",
        summary="User wants a reminder to watch Fight Club tomorrow evening.",
        intent="create_reminder",
        memory_type="reminder",
        importance_score=8,
        confidence_score=0.9,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "Fight Club",
            }
        ],
        keywords=["reminder", "fight club", "watch"],
        metadata={"due_text": "tomorrow evening"},
    )


def create_sources(db_session):
    conversation_service = ConversationService(db=db_session)
    memory_service = MemoryService(db=db_session)
    reminder_service = ReminderService(db=db_session)
    task_service = TaskService(db=db_session)

    conversation = conversation_service.create_conversation(title="Notifications")
    message = conversation_service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="Remind me to watch Fight Club tomorrow evening.",
    )
    memory = memory_service.save_memory(
        extraction=make_memory_extraction(),
        source_message_id=message.id,
    )
    reminder = reminder_service.create_reminder(
        title="Watch Fight Club",
        note="Movie reminder",
        due_at=future_datetime(hours=2),
        source_message_id=message.id,
        source_memory_id=memory.id,
    )
    task = task_service.create_task(
        title="Prepare notes",
        source_message_id=message.id,
        source_memory_id=memory.id,
    )

    return message, memory, reminder, task


def test_create_notification(db_session) -> None:
    service = NotificationService(db=db_session)
    scheduled_for = future_datetime()
    expires_at = future_datetime(hours=24)

    notification = service.create_notification(
        title="  Watch Fight Club  ",
        message="  You asked to watch Fight Club tomorrow evening.  ",
        notification_type="REMINDER",
        notification_channel="BROWSER",
        priority="HIGH",
        scheduled_for=scheduled_for,
        expires_at=expires_at,
        recipient="  browser-session-1  ",
        notification_metadata={"delivery_hint": "pwa"},
    )

    assert notification.id is not None
    assert notification.user_id == 1
    assert notification.title == "Watch Fight Club"
    assert notification.message == "You asked to watch Fight Club tomorrow evening."
    assert notification.notification_type == "reminder"
    assert notification.notification_channel == "browser"
    assert notification.status == "pending"
    assert notification.priority == "high"
    assert notification.scheduled_for == scheduled_for
    assert notification.expires_at == expires_at
    assert notification.recipient == "browser-session-1"
    assert notification.delivery_attempts == 0
    assert notification.error_message is None
    assert notification.notification_metadata == {"delivery_hint": "pwa"}


def test_create_notification_can_link_to_sources(db_session) -> None:
    message, memory, reminder, task = create_sources(db_session)
    service = NotificationService(db=db_session)

    notification = service.create_notification(
        title="Watch Fight Club",
        message="Movie reminder",
        notification_type="reminder",
        source_message_id=message.id,
        source_reminder_id=reminder.id,
        source_task_id=task.id,
        source_memory_id=memory.id,
    )

    assert notification.source_message_id == message.id
    assert notification.source_reminder_id == reminder.id
    assert notification.source_task_id == task.id
    assert notification.source_memory_id == memory.id


def test_create_notification_rejects_empty_title(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        EmptyNotificationTitleError,
        match="Notification title cannot be empty",
    ):
        service.create_notification(
            title="   ",
            message="Message",
            notification_type="system",
        )


def test_create_notification_rejects_empty_message(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        EmptyNotificationMessageError,
        match="Notification message cannot be empty",
    ):
        service.create_notification(
            title="Title",
            message="   ",
            notification_type="system",
        )


def test_create_notification_rejects_invalid_type(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(InvalidNotificationTypeError, match="Invalid notification type"):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="news",
        )


def test_create_notification_rejects_invalid_channel(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        InvalidNotificationChannelError,
        match="Invalid notification channel",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="system",
            notification_channel="telegram",
        )


def test_create_notification_rejects_invalid_priority(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        InvalidNotificationPriorityError,
        match="Invalid notification priority",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="system",
            priority="critical",
        )


def test_create_notification_rejects_invalid_schedule_window(db_session) -> None:
    service = NotificationService(db=db_session)

    scheduled_for = future_datetime(hours=2)
    expires_at = future_datetime(hours=1)

    with pytest.raises(
        InvalidNotificationScheduleError,
        match="Notification expires_at must be later than scheduled_for",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="system",
            scheduled_for=scheduled_for,
            expires_at=expires_at,
        )


def test_create_notification_rejects_missing_source_message(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        NotificationSourceNotFoundError,
        match="Source message not found",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="system",
            source_message_id=999,
        )


def test_create_notification_rejects_missing_source_reminder(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        NotificationSourceNotFoundError,
        match="Source reminder not found",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="reminder",
            source_reminder_id=999,
        )


def test_create_notification_rejects_missing_source_task(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        NotificationSourceNotFoundError,
        match="Source task not found",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="task",
            source_task_id=999,
        )


def test_create_notification_rejects_missing_source_memory(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        NotificationSourceNotFoundError,
        match="Source memory not found",
    ):
        service.create_notification(
            title="Title",
            message="Message",
            notification_type="system",
            source_memory_id=999,
        )


def test_list_notifications_excludes_archived_by_default(db_session) -> None:
    service = NotificationService(db=db_session)

    active = service.create_notification(
        title="Active",
        message="Message",
        notification_type="system",
    )
    archived = service.create_notification(
        title="Archived",
        message="Message",
        notification_type="system",
    )
    service.archive_notification(notification_id=archived.id)

    notifications = service.list_notifications()

    assert [notification.id for notification in notifications] == [active.id]


def test_list_notifications_excludes_expired_by_default(db_session) -> None:
    service = NotificationService(db=db_session)

    active = service.create_notification(
        title="Active",
        message="Message",
        notification_type="system",
        expires_at=future_datetime(hours=1),
    )
    expired = service.create_notification(
        title="Expired",
        message="Message",
        notification_type="system",
        expires_at=datetime(2020, 1, 1, 10, 0, 0),
    )

    notifications = service.list_notifications()

    assert [notification.id for notification in notifications] == [active.id]
    assert expired.id not in [notification.id for notification in notifications]


def test_list_notifications_can_include_expired(db_session) -> None:
    service = NotificationService(db=db_session)

    active = service.create_notification(
        title="Active",
        message="Message",
        notification_type="system",
        expires_at=future_datetime(hours=1),
    )
    expired = service.create_notification(
        title="Expired",
        message="Message",
        notification_type="system",
        expires_at=datetime(2020, 1, 1, 10, 0, 0),
    )

    notifications = service.list_notifications(include_expired=True)

    assert {notification.id for notification in notifications} == {
        active.id,
        expired.id,
    }


def test_list_notifications_can_filter_by_status_type_channel_and_priority(db_session) -> None:
    service = NotificationService(db=db_session)

    target = service.create_notification(
        title="Target",
        message="Message",
        notification_type="reminder",
        notification_channel="browser",
        priority="high",
    )
    other = service.create_notification(
        title="Other",
        message="Message",
        notification_type="system",
        notification_channel="in_app",
        priority="low",
    )

    notifications = service.list_notifications(
        status="PENDING",
        notification_type="REMINDER",
        notification_channel="BROWSER",
        priority="HIGH",
    )

    assert [notification.id for notification in notifications] == [target.id]
    assert other.id not in [notification.id for notification in notifications]


def test_list_notifications_rejects_invalid_status(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        InvalidNotificationStatusError,
        match="Invalid notification status",
    ):
        service.list_notifications(status="sent")


def test_list_notifications_respects_limit(db_session) -> None:
    service = NotificationService(db=db_session)

    first = service.create_notification(
        title="First",
        message="Message",
        notification_type="system",
    )
    second = service.create_notification(
        title="Second",
        message="Message",
        notification_type="system",
    )

    notifications = service.list_notifications(limit=1)

    assert len(notifications) == 1
    assert notifications[0].id in {first.id, second.id}


def test_mark_delivered_updates_delivery_state(db_session) -> None:
    service = NotificationService(db=db_session)
    notification = service.create_notification(
        title="Title",
        message="Message",
        notification_type="system",
    )

    delivered = service.mark_delivered(notification_id=notification.id)

    assert delivered.status == "delivered"
    assert delivered.delivered_at is not None
    assert delivered.last_attempted_at == delivered.delivered_at
    assert delivered.delivery_attempts == 1
    assert delivered.error_message is None
    assert delivered.failed_at is None


def test_mark_read_sets_delivered_time_if_missing(db_session) -> None:
    service = NotificationService(db=db_session)
    notification = service.create_notification(
        title="Title",
        message="Message",
        notification_type="system",
    )

    read = service.mark_read(notification_id=notification.id)

    assert read.status == "read"
    assert read.read_at is not None
    assert read.delivered_at is not None
    assert read.failed_at is None
    assert read.error_message is None


def test_mark_failed_updates_retry_state(db_session) -> None:
    service = NotificationService(db=db_session)
    notification = service.create_notification(
        title="Title",
        message="Message",
        notification_type="system",
    )

    failed = service.mark_failed(
        notification_id=notification.id,
        error_message="  Provider timeout  ",
    )

    assert failed.status == "failed"
    assert failed.failed_at is not None
    assert failed.last_attempted_at == failed.failed_at
    assert failed.delivery_attempts == 1
    assert failed.error_message == "Provider timeout"


def test_mark_pending_clears_delivery_read_and_failure_state(db_session) -> None:
    service = NotificationService(db=db_session)
    notification = service.create_notification(
        title="Title",
        message="Message",
        notification_type="system",
    )

    service.mark_delivered(notification_id=notification.id)
    service.mark_read(notification_id=notification.id)
    service.mark_failed(
        notification_id=notification.id,
        error_message="Provider timeout",
    )

    pending = service.mark_pending(notification_id=notification.id)

    assert pending.status == "pending"
    assert pending.delivered_at is None
    assert pending.read_at is None
    assert pending.failed_at is None
    assert pending.error_message is None
    assert pending.archived_at is None
    assert pending.delivery_attempts == 2


def test_archive_notification(db_session) -> None:
    service = NotificationService(db=db_session)
    notification = service.create_notification(
        title="Title",
        message="Message",
        notification_type="system",
    )

    archived = service.archive_notification(notification_id=notification.id)

    assert archived.status == "archived"
    assert archived.archived_at is not None


def test_mark_read_rejects_missing_notification(db_session) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(NotificationNotFoundError, match="Notification not found"):
        service.mark_read(notification_id=999)
        
def test_create_notification_can_link_to_habit(
    db_session,
) -> None:
    from backend.app.db.models import Habit

    habit = Habit(
        user_id=1,
        title="Exercise",
        status="active",
        frequency="daily",
        schedule_mode="fixed",
        target_count=1,
        days_of_week=[],
        start_date=date.today(),
        timezone="Asia/Kolkata",
        reminder_times=["07:00:00"],
    )
    db_session.add(habit)
    db_session.commit()
    db_session.refresh(habit)

    service = NotificationService(db=db_session)
    notification = service.create_notification(
        title="Exercise reminder",
        message="Your exercise habit is still pending.",
        notification_type="habit",
        source_habit_id=habit.id,
    )

    assert notification.source_habit_id == habit.id


def test_create_notification_rejects_missing_source_habit(
    db_session,
) -> None:
    service = NotificationService(db=db_session)

    with pytest.raises(
        NotificationSourceNotFoundError,
        match="Source habit not found",
    ):
        service.create_notification(
            title="Exercise reminder",
            message="Your exercise habit is still pending.",
            notification_type="habit",
            source_habit_id=999,
        )