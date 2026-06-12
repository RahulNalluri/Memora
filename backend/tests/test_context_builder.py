import pytest

from backend.app.schemas.retrieval import RetrievalResult
from backend.app.services.context_builder import (
    ContextBuilder,
    ContextBuilderConfig,
    InvalidContextLimitError,
)


def make_result(
    memory_id: int,
    summary: str,
    memory_type: str = "watchlist",
    score: float = 5.0,
    sources: list[str] | None = None,
    matched_terms: list[str] | None = None,
) -> RetrievalResult:
    return RetrievalResult(
        memory_id=memory_id,
        summary=summary,
        memory_type=memory_type,
        score=score,
        sources=sources or ["keyword"],
        matched_terms=matched_terms or [],
    )


def test_build_memory_context_from_single_result() -> None:
    builder = ContextBuilder()

    context = builder.build_memory_context(
        [
            make_result(
                memory_id=1,
                summary="User wants to watch Fight Club this weekend.",
                memory_type="watchlist",
                score=7.5,
                sources=["keyword", "vector"],
            )
        ]
    )

    assert context == (
        "Relevant memories:\n"
        "1. [watchlist] User wants to watch Fight Club this weekend. "
        "(score=7.50 | sources=keyword,vector)"
    )


def test_build_memory_context_sorts_by_score() -> None:
    builder = ContextBuilder()

    context = builder.build_memory_context(
        [
            make_result(
                memory_id=1,
                summary="Lower score memory.",
                score=2.0,
            ),
            make_result(
                memory_id=2,
                summary="Higher score memory.",
                memory_type="preference",
                score=9.0,
            ),
        ]
    )

    assert "1. [preference] Higher score memory." in context
    assert "2. [watchlist] Lower score memory." in context


def test_build_memory_context_respects_max_results() -> None:
    builder = ContextBuilder(
        config=ContextBuilderConfig(max_results=2)
    )

    context = builder.build_memory_context(
        [
            make_result(memory_id=1, summary="Memory one.", score=3.0),
            make_result(memory_id=2, summary="Memory two.", score=2.0),
            make_result(memory_id=3, summary="Memory three.", score=1.0),
        ]
    )

    assert "Memory one." in context
    assert "Memory two." in context
    assert "Memory three." not in context


def test_build_memory_context_respects_max_characters() -> None:
    builder = ContextBuilder(
        config=ContextBuilderConfig(max_results=5, max_characters=90)
    )

    context = builder.build_memory_context(
        [
            make_result(
                memory_id=1,
                summary="This memory fits.",
                score=5.0,
            ),
            make_result(
                memory_id=2,
                summary="This second memory should not fit because the limit is small.",
                score=4.0,
            ),
        ]
    )

    assert "This memory fits." in context
    assert "This second memory should not fit" not in context


def test_build_memory_context_can_hide_scores_and_sources() -> None:
    builder = ContextBuilder(
        config=ContextBuilderConfig(
            include_scores=False,
            include_sources=False,
        )
    )

    context = builder.build_memory_context(
        [
            make_result(
                memory_id=1,
                summary="User prefers short explanations.",
                memory_type="preference",
                score=8.0,
                sources=["keyword", "metadata"],
            )
        ]
    )

    assert context == (
        "Relevant memories:\n"
        "1. [preference] User prefers short explanations."
    )


def test_build_memory_context_returns_empty_message_for_no_results() -> None:
    builder = ContextBuilder()

    context = builder.build_memory_context([])

    assert context == "No relevant memories were found."


def test_build_memory_context_returns_empty_message_when_limit_too_small() -> None:
    builder = ContextBuilder(
        config=ContextBuilderConfig(max_characters=5)
    )

    context = builder.build_memory_context(
        [
            make_result(
                memory_id=1,
                summary="User wants to watch Fight Club.",
            )
        ]
    )

    assert context == "No relevant memories were found."


def test_context_builder_rejects_invalid_limits() -> None:
    with pytest.raises(InvalidContextLimitError, match="max_results must be greater than 0"):
        ContextBuilder(
            config=ContextBuilderConfig(max_results=0)
        )

    with pytest.raises(InvalidContextLimitError, match="max_characters must be greater than 0"):
        ContextBuilder(
            config=ContextBuilderConfig(max_characters=0)
        )