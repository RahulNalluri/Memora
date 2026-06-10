from datetime import datetime

import pytest

from backend.app.services.memory_indexing import (
    InactiveMemoryIndexError,
    MemoryIndexingService,
)


class FakeMemory:
    def __init__(self) -> None:
        self.id = 1
        self.user_id = 1
        self.summary = "User wants to watch Fight Club this weekend."
        self.memory_type = "watchlist"
        self.importance_score = 5
        self.source_message_id = 10
        self.created_at = datetime(2026, 6, 10, 10, 0, 0)
        self.is_active = True


class FakeEmbeddingService:
    def __init__(self) -> None:
        self.last_text = None

    def embed_text(self, text: str) -> list[float]:
        self.last_text = text
        return [0.1, 0.2, 0.3]


class FakeVectorStoreService:
    def __init__(self) -> None:
        self.last_upsert = None
        self.last_deleted_memory_id = None

    def upsert_memory(
        self,
        memory_id: int,
        user_id: int,
        document: str,
        embedding: list[float],
        memory_type: str,
        importance_score: int,
        source_message_id: int | None = None,
        created_at: str | None = None,
    ) -> None:
        self.last_upsert = {
            "memory_id": memory_id,
            "user_id": user_id,
            "document": document,
            "embedding": embedding,
            "memory_type": memory_type,
            "importance_score": importance_score,
            "source_message_id": source_message_id,
            "created_at": created_at,
        }

    def delete_memory(self, memory_id: int) -> None:
        self.last_deleted_memory_id = memory_id


def test_index_memory_embeds_summary_and_upserts_vector() -> None:
    memory = FakeMemory()
    embedding_service = FakeEmbeddingService()
    vector_store_service = FakeVectorStoreService()

    service = MemoryIndexingService(
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    service.index_memory(memory)

    assert embedding_service.last_text == "User wants to watch Fight Club this weekend."
    assert vector_store_service.last_upsert == {
        "memory_id": 1,
        "user_id": 1,
        "document": "User wants to watch Fight Club this weekend.",
        "embedding": [0.1, 0.2, 0.3],
        "memory_type": "watchlist",
        "importance_score": 5,
        "source_message_id": 10,
        "created_at": "2026-06-10T10:00:00",
    }


def test_index_memory_rejects_inactive_memory() -> None:
    memory = FakeMemory()
    memory.is_active = False

    service = MemoryIndexingService(
        embedding_service=FakeEmbeddingService(),
        vector_store_service=FakeVectorStoreService(),
    )

    with pytest.raises(InactiveMemoryIndexError, match="Inactive memory cannot be indexed"):
        service.index_memory(memory)


def test_delete_memory_index_deletes_vector_record() -> None:
    vector_store_service = FakeVectorStoreService()
    service = MemoryIndexingService(
        embedding_service=FakeEmbeddingService(),
        vector_store_service=vector_store_service,
    )

    service.delete_memory_index(memory_id=1)

    assert vector_store_service.last_deleted_memory_id == 1