from datetime import datetime

from fastapi.testclient import TestClient

from backend.app.api.dependencies import (
    get_embedding_service,
    get_vector_store_service,
)
from backend.app.db.session import get_db
from backend.app.main import app
from backend.app.schemas.retrieval import RetrievalResult


class FakeMemory:
    def __init__(
        self,
        memory_id: int,
        summary: str,
        memory_type: str = "watchlist",
    ) -> None:
        now = datetime(2026, 6, 15, 10, 0, 0)

        self.id = memory_id
        self.user_id = 1
        self.source_message_id = None
        self.raw_input = summary
        self.summary = summary
        self.intent = "save_memory"
        self.memory_type = memory_type
        self.importance_score = 5
        self.confidence_score = 0.9
        self.should_store = True
        self.is_active = True
        self.created_at = now
        self.updated_at = now
        self.memory_metadata = {}


class FakeMemoryService:
    def __init__(self, db) -> None:
        pass

    def list_memories(
        self,
        user_id=1,
        memory_type=None,
        limit=20,
    ):
        assert user_id == 1
        assert limit == 20

        if memory_type is not None:
            assert memory_type == "watchlist"

        return [
            FakeMemory(
                memory_id=1,
                summary="User wants to watch Fight Club this weekend.",
                memory_type="watchlist",
            )
        ]


class FakeEmbeddingService:
    pass


class FakeVectorStoreService:
    pass


class FakeRetrievalService:
    def __init__(
        self,
        db,
        embedding_service=None,
        vector_store_service=None,
    ) -> None:
        self.db = db
        self.embedding_service = embedding_service
        self.vector_store_service = vector_store_service

    def search_hybrid(self, query):
        assert query.query == "What movie did I want to watch?"
        assert query.user_id == 1
        assert query.memory_types == ["watchlist"]
        assert query.limit == 5

        return [
            RetrievalResult(
                memory_id=1,
                summary="User wants to watch Fight Club this weekend.",
                memory_type="watchlist",
                score=8.5,
                sources=["keyword", "vector"],
                matched_terms=["movie"],
            )
        ]


def override_get_db():
    yield None


def override_embedding_service():
    return FakeEmbeddingService()


def override_vector_store_service():
    return FakeVectorStoreService()


def test_list_memories_returns_memories(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.memories.MemoryService",
        FakeMemoryService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/memories")

        assert response.status_code == 200
        payload = response.json()

        assert len(payload) == 1
        assert payload[0]["id"] == 1
        assert payload[0]["summary"] == "User wants to watch Fight Club this weekend."
        assert payload[0]["memory_type"] == "watchlist"
    finally:
        app.dependency_overrides.clear()


def test_list_memories_passes_memory_type_filter(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.memories.MemoryService",
        FakeMemoryService,
    )
    app.dependency_overrides[get_db] = override_get_db

    try:
        client = TestClient(app)
        response = client.get("/memories?memory_type=watchlist")

        assert response.status_code == 200
        assert response.json()[0]["memory_type"] == "watchlist"
    finally:
        app.dependency_overrides.clear()


def test_list_memories_rejects_invalid_memory_type() -> None:
    client = TestClient(app)

    response = client.get("/memories?memory_type=invalid")

    assert response.status_code == 422


def test_search_memories_returns_hybrid_results(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.app.api.routes.memories.RetrievalService",
        FakeRetrievalService,
    )
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_embedding_service] = override_embedding_service
    app.dependency_overrides[get_vector_store_service] = override_vector_store_service

    try:
        client = TestClient(app)
        response = client.get(
            "/memories/search?query=What movie did I want to watch?&memory_types=watchlist"
        )

        assert response.status_code == 200
        payload = response.json()

        assert payload["query"] == "What movie did I want to watch?"
        assert payload["total_results"] == 1
        assert payload["results"][0]["memory_id"] == 1
        assert payload["results"][0]["sources"] == ["keyword", "vector"]
    finally:
        app.dependency_overrides.clear()


def test_search_memories_rejects_empty_query() -> None:
    client = TestClient(app)

    response = client.get("/memories/search?query=   ")

    assert response.status_code == 422


def test_search_memories_rejects_invalid_memory_type() -> None:
    client = TestClient(app)

    response = client.get("/memories/search?query=test&memory_types=invalid")

    assert response.status_code == 422


def test_search_memories_rejects_invalid_limit() -> None:
    client = TestClient(app)

    response = client.get("/memories/search?query=test&limit=0")

    assert response.status_code == 422

    response = client.get("/memories/search?query=test&limit=21")

    assert response.status_code == 422