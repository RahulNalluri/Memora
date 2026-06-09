from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.conversation import ConversationService
from backend.app.services.memory import MemoryService
from backend.app.services.task import (
    EmptyTaskTitleError,
    InvalidTaskPriorityError,
    InvalidTaskStatusError,
    TaskNotFoundError,
    TaskService,
    TaskSourceNotFoundError,
)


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


def make_task_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="I have to submit my assignment tomorrow.",
        summary="User needs to submit an assignment tomorrow.",
        intent="create_task",
        memory_type="task",
        importance_score=8,
        confidence_score=0.9,
        entities=[
            {
                "text": "assignment",
                "type": "task",
                "normalized_value": "assignment",
            },
            {
                "text": "tomorrow",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["assignment", "submit", "task"],
        metadata={
            "due_text": "tomorrow",
            "priority_hint": "medium",
        },
    )


def create_source_message_and_memory(db_session):
    conversation_service = ConversationService(db=db_session)
    memory_service = MemoryService(db=db_session)

    conversation = conversation_service.create_conversation(title="Tasks")
    message = conversation_service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="I have to submit my assignment tomorrow.",
    )
    memory = memory_service.save_memory(
        extraction=make_task_extraction(),
        source_message_id=message.id,
    )

    return message, memory


def test_create_task(db_session) -> None:
    service = TaskService(db=db_session)

    task = service.create_task(
        title="  Submit assignment  ",
        description="  Finish and submit the assignment  ",
        priority="HIGH",
        category="  college  ",
        task_metadata={"due_text": "tomorrow"},
    )

    assert task.id is not None
    assert task.user_id == 1
    assert task.title == "Submit assignment"
    assert task.description == "Finish and submit the assignment"
    assert task.status == "pending"
    assert task.priority == "high"
    assert task.category == "college"
    assert task.completed_at is None
    assert task.archived_at is None
    assert task.task_metadata == {"due_text": "tomorrow"}


def test_create_task_can_link_to_source_message_and_memory(db_session) -> None:
    message, memory = create_source_message_and_memory(db_session)
    service = TaskService(db=db_session)

    task = service.create_task(
        title="Submit assignment",
        source_message_id=message.id,
        source_memory_id=memory.id,
    )

    assert task.source_message_id == message.id
    assert task.source_memory_id == memory.id


def test_create_task_rejects_empty_title(db_session) -> None:
    service = TaskService(db=db_session)

    with pytest.raises(EmptyTaskTitleError, match="Task title cannot be empty"):
        service.create_task(title="   ")


def test_create_task_rejects_invalid_priority(db_session) -> None:
    service = TaskService(db=db_session)

    with pytest.raises(InvalidTaskPriorityError, match="Invalid task priority"):
        service.create_task(
            title="Submit assignment",
            priority="critical",
        )


def test_create_task_rejects_missing_source_message(db_session) -> None:
    service = TaskService(db=db_session)

    with pytest.raises(TaskSourceNotFoundError, match="Source message not found"):
        service.create_task(
            title="Submit assignment",
            source_message_id=999,
        )


def test_create_task_rejects_missing_source_memory(db_session) -> None:
    service = TaskService(db=db_session)

    with pytest.raises(TaskSourceNotFoundError, match="Source memory not found"):
        service.create_task(
            title="Submit assignment",
            source_memory_id=999,
        )


def test_list_tasks_excludes_archived_by_default(db_session) -> None:
    service = TaskService(db=db_session)

    active_task = service.create_task(title="Active task")
    archived_task = service.create_task(title="Archived task")
    service.archive_task(task_id=archived_task.id)

    tasks = service.list_tasks()

    assert [task.id for task in tasks] == [active_task.id]


def test_list_tasks_can_include_archived(db_session) -> None:
    service = TaskService(db=db_session)

    active_task = service.create_task(title="Active task")
    archived_task = service.create_task(title="Archived task")
    service.archive_task(task_id=archived_task.id)

    tasks = service.list_tasks(include_archived=True)

    assert {task.id for task in tasks} == {active_task.id, archived_task.id}


def test_list_tasks_can_filter_by_status(db_session) -> None:
    service = TaskService(db=db_session)

    pending_task = service.create_task(title="Pending task")
    completed_task = service.create_task(title="Completed task")
    service.mark_completed(task_id=completed_task.id)

    tasks = service.list_tasks(status="COMPLETED")

    assert [task.id for task in tasks] == [completed_task.id]
    assert pending_task.id not in [task.id for task in tasks]


def test_list_tasks_rejects_invalid_status(db_session) -> None:
    service = TaskService(db=db_session)

    with pytest.raises(InvalidTaskStatusError, match="Invalid task status"):
        service.list_tasks(status="bad_status")


def test_mark_completed(db_session) -> None:
    service = TaskService(db=db_session)
    task = service.create_task(title="Submit assignment")

    completed = service.mark_completed(task_id=task.id)

    assert completed.status == "completed"
    assert completed.completed_at is not None
    assert completed.archived_at is None


def test_mark_pending_clears_completed_and_archived_timestamps(db_session) -> None:
    service = TaskService(db=db_session)
    task = service.create_task(title="Submit assignment")

    service.mark_completed(task_id=task.id)
    service.archive_task(task_id=task.id)

    pending = service.mark_pending(task_id=task.id)

    assert pending.status == "pending"
    assert pending.completed_at is None
    assert pending.archived_at is None


def test_archive_task(db_session) -> None:
    service = TaskService(db=db_session)
    task = service.create_task(title="Submit assignment")

    archived = service.archive_task(task_id=task.id)

    assert archived.status == "archived"
    assert archived.archived_at is not None


def test_mark_completed_rejects_missing_task(db_session) -> None:
    service = TaskService(db=db_session)

    with pytest.raises(TaskNotFoundError, match="Task not found"):
        service.mark_completed(task_id=999)