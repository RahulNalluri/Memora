import pytest
from pydantic import ValidationError

from backend.app.schemas.retrieval import RetrievalQuery, RetrievalResult


def test_retrieval_result_strips_strings_and_deduplicates_lists() -> None:
    result = RetrievalResult(
        memory_id=1,
        summary="  User wants to watch Fight Club this weekend.  ",
        memory_type="  watchlist  ",
        score=7.5,
        sources=["keyword", "keyword", "vector"],
        matched_terms=["fight club", "movie", "fight club"],
    )

    assert result.summary == "User wants to watch Fight Club this weekend."
    assert result.memory_type == "watchlist"
    assert result.sources == ["keyword", "vector"]
    assert result.matched_terms == ["fight club", "movie"]


def test_retrieval_result_rejects_empty_summary() -> None:
    with pytest.raises(ValidationError):
        RetrievalResult(
            memory_id=1,
            summary="",
            memory_type="watchlist",
            score=1.0,
        )


def test_retrieval_result_rejects_negative_score() -> None:
    with pytest.raises(ValidationError):
        RetrievalResult(
            memory_id=1,
            summary="User wants to watch Fight Club.",
            memory_type="watchlist",
            score=-1.0,
        )


def test_retrieval_result_rejects_invalid_source() -> None:
    with pytest.raises(ValidationError):
        RetrievalResult(
            memory_id=1,
            summary="User wants to watch Fight Club.",
            memory_type="watchlist",
            score=1.0,
            sources=["invalid"],
        )


def test_retrieval_query_strips_query_and_normalizes_memory_types() -> None:
    query = RetrievalQuery(
        query="  What movie did I want to watch?  ",
        user_id=1,
        limit=5,
        memory_types=[" Watchlist ", "watchlist", " TASK ", ""],
    )

    assert query.query == "What movie did I want to watch?"
    assert query.user_id == 1
    assert query.limit == 5
    assert query.memory_types == ["watchlist", "task"]


def test_retrieval_query_rejects_empty_query() -> None:
    with pytest.raises(ValidationError):
        RetrievalQuery(query="")


def test_retrieval_query_rejects_invalid_limit() -> None:
    with pytest.raises(ValidationError):
        RetrievalQuery(
            query="What movie did I want to watch?",
            limit=0,
        )

    with pytest.raises(ValidationError):
        RetrievalQuery(
            query="What movie did I want to watch?",
            limit=21,
        )