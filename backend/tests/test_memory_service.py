import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.conversation import ConversationService
from backend.app.services.memory import (
    MemoryService,
    SourceMessageNotFoundError,
    UnsafeMemorySaveError,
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
        raw_input="I want to watch Interstellar this weekend.",
        summary="User wants to watch Interstellar this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        confidence_score=0.95,
        entities=[
            {
                "text": "Interstellar",
                "type": "movie",
                "normalized_value": "interstellar",
            },
            {
                "text": "Interstellar",
                "type": "movie",
                "normalized_value": "interstellar",
            },
            {
                "text": "this weekend",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["movie", "interstellar", "watch", "movie"],
        metadata={
            "item_type": "movie",
            "planned_for": "this weekend",
        },
    )


def make_unsafe_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="My API key is secret.",
        summary="Unsafe sensitive data detected.",
        intent="save_memory",
        memory_type="general_memory",
        importance_score=0,
        confidence_score=1.0,
        entities=[],
        keywords=[],
        metadata={"unsafe_sensitive_data": True},
    )


def test_save_memory_with_entities_and_keywords(db_session) -> None:
    conversation_service = ConversationService(db=db_session)
    memory_service = MemoryService(db=db_session)

    conversation = conversation_service.create_conversation(title="Watchlist")
    message = conversation_service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="I want to watch Interstellar this weekend.",
    )

    memory = memory_service.save_memory(
        extraction=make_watchlist_extraction(),
        source_message_id=message.id,
    )

    assert memory.id is not None
    assert memory.user_id == 1
    assert memory.source_message_id == message.id
    assert memory.raw_input == "I want to watch Interstellar this weekend."
    assert memory.summary == "User wants to watch Interstellar this weekend."
    assert memory.intent == "create_watchlist_item"
    assert memory.memory_type == "watchlist"
    assert memory.importance_score == 5
    assert memory.confidence_score == 0.95
    assert memory.should_store is True
    assert memory.is_active is True
    assert memory.memory_metadata == {
        "item_type": "movie",
        "planned_for": "this weekend",
    }

    assert len(memory.entities) == 2
    assert {(entity.entity_text, entity.entity_type) for entity in memory.entities} == {
        ("Interstellar", "movie"),
        ("this weekend", "date"),
    }

    assert len(memory.keywords) == 3
    assert {keyword.keyword for keyword in memory.keywords} == {
        "movie",
        "interstellar",
        "watch",
    }


def test_get_memory_returns_active_memory(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    saved = memory_service.save_memory(
        extraction=make_watchlist_extraction(),
    )

    found = memory_service.get_memory(memory_id=saved.id)

    assert found is not None
    assert found.id == saved.id
    assert found.summary == "User wants to watch Interstellar this weekend."


def test_get_memory_does_not_return_inactive_memory(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    saved = memory_service.save_memory(
        extraction=make_watchlist_extraction(),
    )

    saved.is_active = False
    db_session.commit()

    found = memory_service.get_memory(memory_id=saved.id)

    assert found is None


def test_save_memory_rejects_missing_source_message(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    with pytest.raises(SourceMessageNotFoundError, match="Source message not found"):
        memory_service.save_memory(
            extraction=make_watchlist_extraction(),
            source_message_id=999,
        )


def test_save_memory_rejects_unsafe_memory(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    with pytest.raises(
        UnsafeMemorySaveError,
        match="Unsafe or zero-importance memory cannot be saved",
    ):
        memory_service.save_memory(
            extraction=make_unsafe_extraction(),
        )
        
def test_list_memories_returns_active_memories_newest_first(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    first = memory_service.save_memory(
        extraction=MemoryExtractionResult(
            raw_input="I prefer short explanations.",
            summary="User prefers short explanations.",
            intent="preference_update",
            memory_type="preference",
            importance_score=5,
            confidence_score=0.9,
            entities=[],
            keywords=["short", "explanations"],
            metadata={},
        )
    )
    second = memory_service.save_memory(
        extraction=make_watchlist_extraction()
    )

    memories = memory_service.list_memories()

    assert [memory.id for memory in memories] == [second.id, first.id]


def test_list_memories_filters_by_memory_type(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    memory_service.save_memory(
        extraction=MemoryExtractionResult(
            raw_input="I prefer short explanations.",
            summary="User prefers short explanations.",
            intent="preference_update",
            memory_type="preference",
            importance_score=5,
            confidence_score=0.9,
            entities=[],
            keywords=["short", "explanations"],
            metadata={},
        )
    )
    watchlist_memory = memory_service.save_memory(
        extraction=make_watchlist_extraction()
    )

    memories = memory_service.list_memories(memory_type=" WATCHLIST ")

    assert [memory.id for memory in memories] == [watchlist_memory.id]


def test_list_memories_excludes_inactive_memories(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    active_memory = memory_service.save_memory(
        extraction=make_watchlist_extraction()
    )
    inactive_memory = memory_service.save_memory(
        extraction=MemoryExtractionResult(
            raw_input="I prefer short explanations.",
            summary="User prefers short explanations.",
            intent="preference_update",
            memory_type="preference",
            importance_score=5,
            confidence_score=0.9,
            entities=[],
            keywords=["short", "explanations"],
            metadata={},
        )
    )

    inactive_memory.is_active = False
    db_session.commit()

    memories = memory_service.list_memories()

    assert [memory.id for memory in memories] == [active_memory.id]


def test_list_memories_respects_limit(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    first = memory_service.save_memory(
        extraction=MemoryExtractionResult(
            raw_input="I prefer short explanations.",
            summary="User prefers short explanations.",
            intent="preference_update",
            memory_type="preference",
            importance_score=5,
            confidence_score=0.9,
            entities=[],
            keywords=["short", "explanations"],
            metadata={},
        )
    )
    second = memory_service.save_memory(
        extraction=make_watchlist_extraction()
    )

    memories = memory_service.list_memories(limit=1)

    assert len(memories) == 1
    assert memories[0].id == second.id
    assert first.id not in [memory.id for memory in memories]


def test_list_memories_normalizes_bad_limits(db_session) -> None:
    memory_service = MemoryService(db=db_session)

    memory = memory_service.save_memory(
        extraction=make_watchlist_extraction()
    )

    zero_limit_memories = memory_service.list_memories(limit=0)
    huge_limit_memories = memory_service.list_memories(limit=1000)

    assert [item.id for item in zero_limit_memories] == [memory.id]
    assert [item.id for item in huge_limit_memories] == [memory.id]