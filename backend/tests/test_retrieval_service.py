import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.schemas.retrieval import RetrievalQuery
from backend.app.services.memory import MemoryService
from backend.app.services.retrieval import RetrievalService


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


def save_memory(
    db_session,
    raw_input: str,
    summary: str,
    intent: str,
    memory_type: str,
    importance_score: int,
    entities: list[dict],
    keywords: list[str],
):
    service = MemoryService(db=db_session)

    return service.save_memory(
        extraction=MemoryExtractionResult(
            raw_input=raw_input,
            summary=summary,
            intent=intent,
            memory_type=memory_type,
            importance_score=importance_score,
            confidence_score=0.9,
            entities=entities,
            keywords=keywords,
            metadata={},
        )
    )


def test_keyword_search_finds_memory(db_session) -> None:
    save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[],
        keywords=["movie", "fight", "club", "watch"],
    )

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(query="What movie did I want to watch?")
    )

    assert len(results) == 1
    assert results[0].summary == "User wants to watch Fight Club this weekend."
    assert "keyword" in results[0].sources
    assert "movie" in results[0].matched_terms


def test_entity_search_finds_memory(db_session) -> None:
    save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "fight club",
            }
        ],
        keywords=[],
    )

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(query="What about Fight Club?")
    )

    assert len(results) == 1
    assert results[0].memory_type == "watchlist"
    assert "entity" in results[0].sources
    assert "Fight Club" in results[0].matched_terms


def test_metadata_search_finds_memory_summary(db_session) -> None:
    save_memory(
        db_session=db_session,
        raw_input="I prefer short explanations.",
        summary="User prefers short explanations.",
        intent="preference_update",
        memory_type="preference",
        importance_score=5,
        entities=[],
        keywords=[],
    )

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(query="short explanations")
    )

    assert len(results) == 1
    assert results[0].memory_type == "preference"
    assert "metadata" in results[0].sources


def test_search_merges_keyword_entity_and_metadata_matches(db_session) -> None:
    save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "fight club",
            }
        ],
        keywords=["fight", "club", "movie"],
    )

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(query="Fight Club movie")
    )

    assert len(results) == 1
    assert set(results[0].sources) == {"keyword", "entity", "metadata"}
    assert results[0].score > 9.0


def test_search_respects_memory_type_filter(db_session) -> None:
    save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club.",
        summary="User wants to watch Fight Club.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[],
        keywords=["movie"],
    )
    save_memory(
        db_session=db_session,
        raw_input="I have to submit assignment.",
        summary="User needs to submit an assignment.",
        intent="create_task",
        memory_type="task",
        importance_score=8,
        entities=[],
        keywords=["assignment"],
    )

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(
            query="assignment movie",
            memory_types=["task"],
        )
    )

    assert len(results) == 1
    assert results[0].memory_type == "task"


def test_search_excludes_inactive_memories(db_session) -> None:
    memory = save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club.",
        summary="User wants to watch Fight Club.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[],
        keywords=["movie"],
    )

    memory.is_active = False
    db_session.commit()

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(query="movie")
    )

    assert results == []


def test_search_respects_limit(db_session) -> None:
    for index in range(3):
        save_memory(
            db_session=db_session,
            raw_input=f"I want to watch movie {index}.",
            summary=f"User wants to watch movie {index}.",
            intent="create_watchlist_item",
            memory_type="watchlist",
            importance_score=5,
            entities=[],
            keywords=["movie"],
        )

    service = RetrievalService(db=db_session)

    results = service.search_sqlite(
        RetrievalQuery(query="movie", limit=2)
    )

    assert len(results) == 2


def test_query_terms_remove_stopwords_and_short_words(db_session) -> None:
    service = RetrievalService(db=db_session)

    terms = service._query_terms("What movie did I want to watch?")

    assert terms == ["movie", "want", "watch"]
    
    
class FakeEmbeddingService:
    def __init__(self) -> None:
        self.last_text = None

    def embed_text(self, text: str) -> list[float]:
        self.last_text = text
        return [0.1, 0.2, 0.3]


class FakeVectorStoreService:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.last_query_embedding = None
        self.last_user_id = None
        self.last_n_results = None

    def query_memories(
        self,
        query_embedding: list[float],
        user_id: int,
        n_results: int = 5,
    ) -> dict:
        self.last_query_embedding = query_embedding
        self.last_user_id = user_id
        self.last_n_results = n_results
        return self.response


def test_vector_search_finds_memory_by_chroma_id(db_session) -> None:
    memory = save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[],
        keywords=[],
    )
    embedding_service = FakeEmbeddingService()
    vector_store_service = FakeVectorStoreService(
        response={
            "ids": [[str(memory.id)]],
            "distances": [[0.25]],
        }
    )
    service = RetrievalService(
        db=db_session,
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    results = service.search_vector(
        RetrievalQuery(query="What movie did I want to watch?", limit=3)
    )

    assert embedding_service.last_text == "What movie did I want to watch?"
    assert vector_store_service.last_query_embedding == [0.1, 0.2, 0.3]
    assert vector_store_service.last_user_id == 1
    assert vector_store_service.last_n_results == 3

    assert len(results) == 1
    assert results[0].memory_id == memory.id
    assert results[0].summary == "User wants to watch Fight Club this weekend."
    assert results[0].sources == ["vector"]
    assert results[0].matched_terms == ["What movie did I want to watch?"]
    assert results[0].score == 5.75


def test_vector_search_requires_vector_dependencies(db_session) -> None:
    service = RetrievalService(db=db_session)

    with pytest.raises(
        ValueError,
        match="embedding_service and vector_store_service are required for vector search",
    ):
        service.search_vector(
            RetrievalQuery(query="What movie did I want to watch?")
        )


def test_vector_search_skips_missing_memory_ids(db_session) -> None:
    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [["999"]],
                "distances": [[0.1]],
            }
        ),
    )

    results = service.search_vector(
        RetrievalQuery(query="What movie did I want to watch?")
    )

    assert results == []


def test_vector_search_skips_inactive_memory(db_session) -> None:
    memory = save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club.",
        summary="User wants to watch Fight Club.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[],
        keywords=[],
    )
    memory.is_active = False
    db_session.commit()

    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [[str(memory.id)]],
                "distances": [[0.1]],
            }
        ),
    )

    results = service.search_vector(
        RetrievalQuery(query="What movie did I want to watch?")
    )

    assert results == []


def test_vector_search_respects_memory_type_filter(db_session) -> None:
    watchlist_memory = save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club.",
        summary="User wants to watch Fight Club.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[],
        keywords=[],
    )

    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [[str(watchlist_memory.id)]],
                "distances": [[0.1]],
            }
        ),
    )

    results = service.search_vector(
        RetrievalQuery(
            query="What movie did I want to watch?",
            memory_types=["task"],
        )
    )

    assert results == []


def test_vector_search_sorts_by_score(db_session) -> None:
    high_importance = save_memory(
        db_session=db_session,
        raw_input="Important project deadline.",
        summary="User has an important project deadline.",
        intent="save_memory",
        memory_type="project",
        importance_score=9,
        entities=[],
        keywords=[],
    )
    low_importance = save_memory(
        db_session=db_session,
        raw_input="Casual movie plan.",
        summary="User wants to watch a movie.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=4,
        entities=[],
        keywords=[],
    )

    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [[str(low_importance.id), str(high_importance.id)]],
                "distances": [[0.1, 0.1]],
            }
        ),
    )

    results = service.search_vector(
        RetrievalQuery(query="What important thing did I mention?")
    )

    assert [result.memory_id for result in results] == [
        high_importance.id,
        low_importance.id,
    ]
    
def test_hybrid_search_merges_sqlite_and_vector_results(db_session) -> None:
    memory = save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "fight club",
            }
        ],
        keywords=["movie", "fight", "club"],
    )

    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [[str(memory.id)]],
                "distances": [[0.25]],
            }
        ),
    )

    results = service.search_hybrid(
        RetrievalQuery(query="Fight Club movie", limit=5)
    )

    assert len(results) == 1
    assert results[0].memory_id == memory.id
    assert set(results[0].sources) == {"keyword", "entity", "metadata", "vector"}
    assert "Fight Club" in results[0].matched_terms
    assert "Fight Club movie" in results[0].matched_terms


def test_hybrid_search_works_without_vector_dependencies(db_session) -> None:
    save_memory(
        db_session=db_session,
        raw_input="I prefer short explanations.",
        summary="User prefers short explanations.",
        intent="preference_update",
        memory_type="preference",
        importance_score=5,
        entities=[],
        keywords=["short", "explanations"],
    )

    service = RetrievalService(db=db_session)

    results = service.search_hybrid(
        RetrievalQuery(query="short explanations")
    )

    assert len(results) == 1
    assert results[0].memory_type == "preference"
    assert set(results[0].sources) == {"keyword", "metadata"}


def test_hybrid_search_combines_different_results_and_sorts(db_session) -> None:
    sqlite_memory = save_memory(
        db_session=db_session,
        raw_input="I prefer short explanations.",
        summary="User prefers short explanations.",
        intent="preference_update",
        memory_type="preference",
        importance_score=5,
        entities=[],
        keywords=["short", "explanations"],
    )
    vector_memory = save_memory(
        db_session=db_session,
        raw_input="I want to watch Fight Club.",
        summary="User wants to watch Fight Club.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=8,
        entities=[],
        keywords=[],
    )

    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [[str(vector_memory.id)]],
                "distances": [[0.1]],
            }
        ),
    )

    results = service.search_hybrid(
        RetrievalQuery(query="short explanations", limit=5)
    )

    assert [result.memory_id for result in results] == [
        sqlite_memory.id,
        vector_memory.id,
    ]
    assert "keyword" in results[0].sources
    assert "vector" in results[1].sources


def test_hybrid_search_respects_limit_after_merging(db_session) -> None:
    for index in range(3):
        save_memory(
            db_session=db_session,
            raw_input=f"I want to watch movie {index}.",
            summary=f"User wants to watch movie {index}.",
            intent="create_watchlist_item",
            memory_type="watchlist",
            importance_score=5,
            entities=[],
            keywords=["movie"],
        )

    service = RetrievalService(db=db_session)

    results = service.search_hybrid(
        RetrievalQuery(query="movie", limit=2)
    )

    assert len(results) == 2


def test_vector_search_skips_invalid_chroma_ids(db_session) -> None:
    service = RetrievalService(
        db=db_session,
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(
            response={
                "ids": [["not-an-int"]],
                "distances": [[0.1]],
            }
        ),
    )

    results = service.search_vector(
        RetrievalQuery(query="What movie did I want to watch?")
    )

    assert results == []