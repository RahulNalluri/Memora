from datetime import datetime

import pytest
from pydantic import ValidationError

from backend.app.schemas.memory import (
    MemoryListQuery,
    MemoryRead,
    MemorySearchQuery,
    MemorySearchResponse,
)
from backend.app.schemas.retrieval import RetrievalResult


def test_memory_read_accepts_valid_memory_data() -> None:
    created_at = datetime(2026, 6, 15, 10, 0, 0)
    updated_at = datetime(2026, 6, 15, 10, 5, 0)

    memory = MemoryRead(
        id=1,
        user_id=1,
        source_message_id=10,
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        confidence_score=0.95,
        should_store=True,
        is_active=True,
        created_at=created_at,
        updated_at=updated_at,
        memory_metadata={"item_type": "movie"},
    )

    assert memory.id == 1
    assert memory.memory_type == "watchlist"
    assert memory.importance_score == 5
    assert memory.confidence_score == 0.95
    assert memory.memory_metadata == {"item_type": "movie"}


def test_memory_read_rejects_invalid_memory_type() -> None:
    with pytest.raises(ValidationError):
        MemoryRead(
            id=1,
            user_id=1,
            raw_input="Some input",
            summary="Some summary",
            intent="save_memory",
            memory_type="invalid",
            importance_score=5,
            confidence_score=0.9,
            should_store=True,
            is_active=True,
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )


def test_memory_read_rejects_invalid_scores() -> None:
    with pytest.raises(ValidationError):
        MemoryRead(
            id=1,
            user_id=1,
            raw_input="Some input",
            summary="Some summary",
            intent="save_memory",
            memory_type="general_memory",
            importance_score=11,
            confidence_score=0.9,
            should_store=True,
            is_active=True,
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )

    with pytest.raises(ValidationError):
        MemoryRead(
            id=1,
            user_id=1,
            raw_input="Some input",
            summary="Some summary",
            intent="save_memory",
            memory_type="general_memory",
            importance_score=5,
            confidence_score=1.5,
            should_store=True,
            is_active=True,
            created_at=datetime(2026, 6, 15, 10, 0, 0),
            updated_at=datetime(2026, 6, 15, 10, 5, 0),
        )


def test_memory_list_query_defaults_and_filters() -> None:
    query = MemoryListQuery(
        memory_type="watchlist",
        limit=10,
    )

    assert query.user_id == 1
    assert query.memory_type == "watchlist"
    assert query.limit == 10


def test_memory_list_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        MemoryListQuery(limit=0)

    with pytest.raises(ValidationError):
        MemoryListQuery(limit=101)


def test_memory_search_query_strips_query_and_deduplicates_memory_types() -> None:
    query = MemorySearchQuery(
        query="  What movie did I want to watch?  ",
        memory_types=["watchlist", "watchlist", "task"],
        limit=5,
    )

    assert query.query == "What movie did I want to watch?"
    assert query.memory_types == ["watchlist", "task"]
    assert query.limit == 5


def test_memory_search_query_rejects_empty_query() -> None:
    with pytest.raises(ValidationError):
        MemorySearchQuery(query="   ")


def test_memory_search_query_rejects_invalid_memory_type() -> None:
    with pytest.raises(ValidationError):
        MemorySearchQuery(
            query="test",
            memory_types=["invalid"],
        )


def test_memory_search_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        MemorySearchQuery(query="test", limit=0)

    with pytest.raises(ValidationError):
        MemorySearchQuery(query="test", limit=21)


def test_memory_search_response_includes_query_total_and_results() -> None:
    response = MemorySearchResponse(
        query="What movie did I want to watch?",
        total_results=1,
        results=[
            RetrievalResult(
                memory_id=1,
                summary="User wants to watch Fight Club this weekend.",
                memory_type="watchlist",
                score=8.5,
                sources=["keyword", "vector"],
                matched_terms=["movie"],
            )
        ],
    )

    assert response.query == "What movie did I want to watch?"
    assert response.total_results == 1
    assert response.results[0].memory_id == 1