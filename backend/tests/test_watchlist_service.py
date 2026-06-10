from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.conversation import ConversationService
from backend.app.services.memory import MemoryService
from backend.app.services.watchlist import (
    EmptyWatchlistTitleError,
    InvalidWatchlistItemTypeError,
    InvalidWatchlistStatusError,
    WatchlistItemNotFoundError,
    WatchlistService,
    WatchlistSourceNotFoundError,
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


def make_watchlist_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        confidence_score=0.95,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "fight club",
            },
            {
                "text": "this weekend",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["movie", "fight club", "watch"],
        metadata={
            "item_type": "movie",
            "planned_for_text": "this weekend",
        },
    )


def create_source_message_and_memory(db_session):
    conversation_service = ConversationService(db=db_session)
    memory_service = MemoryService(db=db_session)

    conversation = conversation_service.create_conversation(title="Watchlist")
    message = conversation_service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="I want to watch Fight Club this weekend.",
    )
    memory = memory_service.save_memory(
        extraction=make_watchlist_extraction(),
        source_message_id=message.id,
    )

    return message, memory


def test_create_watchlist_item(db_session) -> None:
    service = WatchlistService(db=db_session)

    item = service.create_item(
        title="  Fight Club  ",
        item_type="MOVIE",
        watchlist_metadata={"planned_for_text": "this weekend"},
    )

    assert item.id is not None
    assert item.user_id == 1
    assert item.title == "Fight Club"
    assert item.item_type == "movie"
    assert item.status == "pending"
    assert item.completed_at is None
    assert item.archived_at is None
    assert item.watchlist_metadata == {"planned_for_text": "this weekend"}


def test_create_watchlist_item_can_link_to_source_message_and_memory(db_session) -> None:
    message, memory = create_source_message_and_memory(db_session)
    service = WatchlistService(db=db_session)

    item = service.create_item(
        title="Fight Club",
        item_type="movie",
        source_message_id=message.id,
        source_memory_id=memory.id,
    )

    assert item.source_message_id == message.id
    assert item.source_memory_id == memory.id


def test_create_watchlist_item_rejects_empty_title(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(
        EmptyWatchlistTitleError,
        match="Watchlist item title cannot be empty",
    ):
        service.create_item(title="   ")


def test_create_watchlist_item_rejects_invalid_item_type(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(
        InvalidWatchlistItemTypeError,
        match="Invalid watchlist item type",
    ):
        service.create_item(
            title="Fight Club",
            item_type="podcast",
        )


def test_create_watchlist_item_rejects_missing_source_message(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(WatchlistSourceNotFoundError, match="Source message not found"):
        service.create_item(
            title="Fight Club",
            source_message_id=999,
        )


def test_create_watchlist_item_rejects_missing_source_memory(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(WatchlistSourceNotFoundError, match="Source memory not found"):
        service.create_item(
            title="Fight Club",
            source_memory_id=999,
        )


def test_list_watchlist_items_excludes_archived_by_default(db_session) -> None:
    service = WatchlistService(db=db_session)

    active_item = service.create_item(title="Fight Club", item_type="movie")
    archived_item = service.create_item(title="Old Article", item_type="article")
    service.archive_item(item_id=archived_item.id)

    items = service.list_items()

    assert [item.id for item in items] == [active_item.id]


def test_list_watchlist_items_can_include_archived(db_session) -> None:
    service = WatchlistService(db=db_session)

    active_item = service.create_item(title="Fight Club", item_type="movie")
    archived_item = service.create_item(title="Old Article", item_type="article")
    service.archive_item(item_id=archived_item.id)

    items = service.list_items(include_archived=True)

    assert {item.id for item in items} == {active_item.id, archived_item.id}


def test_list_watchlist_items_can_filter_by_status(db_session) -> None:
    service = WatchlistService(db=db_session)

    pending_item = service.create_item(title="Fight Club", item_type="movie")
    completed_item = service.create_item(title="Interstellar", item_type="movie")
    service.mark_completed(item_id=completed_item.id)

    items = service.list_items(status="COMPLETED")

    assert [item.id for item in items] == [completed_item.id]
    assert pending_item.id not in [item.id for item in items]


def test_list_watchlist_items_can_filter_by_item_type(db_session) -> None:
    service = WatchlistService(db=db_session)

    movie_item = service.create_item(title="Fight Club", item_type="movie")
    book_item = service.create_item(title="Atomic Habits", item_type="book")

    items = service.list_items(item_type="MOVIE")

    assert [item.id for item in items] == [movie_item.id]
    assert book_item.id not in [item.id for item in items]


def test_list_watchlist_items_rejects_invalid_status(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(InvalidWatchlistStatusError, match="Invalid watchlist status"):
        service.list_items(status="bad_status")


def test_list_watchlist_items_rejects_invalid_item_type(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(
        InvalidWatchlistItemTypeError,
        match="Invalid watchlist item type",
    ):
        service.list_items(item_type="podcast")


def test_mark_completed(db_session) -> None:
    service = WatchlistService(db=db_session)
    item = service.create_item(title="Fight Club", item_type="movie")

    completed = service.mark_completed(item_id=item.id)

    assert completed.status == "completed"
    assert completed.completed_at is not None
    assert completed.archived_at is None


def test_mark_pending_clears_completed_and_archived_timestamps(db_session) -> None:
    service = WatchlistService(db=db_session)
    item = service.create_item(title="Fight Club", item_type="movie")

    service.mark_completed(item_id=item.id)
    service.archive_item(item_id=item.id)

    pending = service.mark_pending(item_id=item.id)

    assert pending.status == "pending"
    assert pending.completed_at is None
    assert pending.archived_at is None


def test_archive_watchlist_item(db_session) -> None:
    service = WatchlistService(db=db_session)
    item = service.create_item(title="Fight Club", item_type="movie")

    archived = service.archive_item(item_id=item.id)

    assert archived.status == "archived"
    assert archived.archived_at is not None


def test_mark_completed_rejects_missing_item(db_session) -> None:
    service = WatchlistService(db=db_session)

    with pytest.raises(WatchlistItemNotFoundError, match="Watchlist item not found"):
        service.mark_completed(item_id=999)