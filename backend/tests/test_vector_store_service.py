import pytest

from backend.app.services.vector_store import (
    EmptyEmbeddingError,
    EmptyVectorDocumentError,
    VectorStoreService,
)


class FakeVectorCollection:
    def __init__(self) -> None:
        self.last_upsert = None
        self.last_query = None
        self.last_delete = None

    def upsert(self, ids, documents, embeddings, metadatas) -> None:
        self.last_upsert = {
            "ids": ids,
            "documents": documents,
            "embeddings": embeddings,
            "metadatas": metadatas,
        }

    def query(self, query_embeddings, n_results, where=None):
        self.last_query = {
            "query_embeddings": query_embeddings,
            "n_results": n_results,
            "where": where,
        }

        return {
            "ids": [["1"]],
            "documents": [["User wants to watch Fight Club this weekend."]],
            "metadatas": [[{"memory_id": 1, "user_id": 1}]],
            "distances": [[0.12]],
        }

    def delete(self, ids) -> None:
        self.last_delete = {"ids": ids}


def test_upsert_memory_stores_expected_chroma_record() -> None:
    collection = FakeVectorCollection()
    service = VectorStoreService(collection=collection)

    service.upsert_memory(
        memory_id=1,
        user_id=1,
        document="  User wants to watch Fight Club this weekend.  ",
        embedding=[0.1, 0.2, 0.3],
        memory_type="watchlist",
        importance_score=5,
        source_message_id=10,
        created_at="2026-06-10T10:00:00",
    )

    assert collection.last_upsert == {
        "ids": ["1"],
        "documents": ["User wants to watch Fight Club this weekend."],
        "embeddings": [[0.1, 0.2, 0.3]],
        "metadatas": [
            {
                "user_id": 1,
                "memory_id": 1,
                "memory_type": "watchlist",
                "importance_score": 5,
                "source_message_id": 10,
                "created_at": "2026-06-10T10:00:00",
            }
        ],
    }


def test_upsert_memory_rejects_empty_document() -> None:
    service = VectorStoreService(collection=FakeVectorCollection())

    with pytest.raises(EmptyVectorDocumentError, match="Vector document cannot be empty"):
        service.upsert_memory(
            memory_id=1,
            user_id=1,
            document="   ",
            embedding=[0.1, 0.2, 0.3],
            memory_type="watchlist",
            importance_score=5,
        )


def test_upsert_memory_rejects_empty_embedding() -> None:
    service = VectorStoreService(collection=FakeVectorCollection())

    with pytest.raises(EmptyEmbeddingError, match="Embedding cannot be empty"):
        service.upsert_memory(
            memory_id=1,
            user_id=1,
            document="User wants to watch Fight Club.",
            embedding=[],
            memory_type="watchlist",
            importance_score=5,
        )


def test_query_memories_scopes_by_user_id() -> None:
    collection = FakeVectorCollection()
    service = VectorStoreService(collection=collection)

    result = service.query_memories(
        query_embedding=[0.1, 0.2, 0.3],
        user_id=1,
        n_results=3,
    )

    assert collection.last_query == {
        "query_embeddings": [[0.1, 0.2, 0.3]],
        "n_results": 3,
        "where": {"user_id": 1},
    }
    assert result["ids"] == [["1"]]


def test_query_memories_rejects_empty_embedding() -> None:
    service = VectorStoreService(collection=FakeVectorCollection())

    with pytest.raises(EmptyEmbeddingError, match="Embedding cannot be empty"):
        service.query_memories(
            query_embedding=[],
            user_id=1,
        )


def test_delete_memory_deletes_by_memory_id() -> None:
    collection = FakeVectorCollection()
    service = VectorStoreService(collection=collection)

    service.delete_memory(memory_id=1)

    assert collection.last_delete == {"ids": ["1"]}


def test_upsert_document_chunks_stores_expected_chroma_records() -> None:
    collection = FakeVectorCollection()
    service = VectorStoreService(collection=collection)

    service.upsert_document_chunks(
        chunks=[
            {
                "vector_chunk_id": "document:1:10:chunk:0",
                "document": "Rahul Aadhaar identity document.",
                "embedding": [0.1, 0.2],
                "user_id": 1,
                "document_id": 10,
                "chunk_id": 100,
                "chunk_index": 0,
            }
        ]
    )

    assert collection.last_upsert == {
        "ids": ["document:1:10:chunk:0"],
        "documents": ["Rahul Aadhaar identity document."],
        "embeddings": [[0.1, 0.2]],
        "metadatas": [
            {
                "user_id": 1,
                "document_id": 10,
                "chunk_id": 100,
                "chunk_index": 0,
                "vector_type": "document_chunk",
            }
        ],
    }


def test_query_document_chunks_scopes_to_document_chunk_vectors() -> None:
    collection = FakeVectorCollection()
    service = VectorStoreService(collection=collection)

    service.query_document_chunks(
        query_embedding=[0.1, 0.2],
        user_id=1,
        n_results=4,
    )

    assert collection.last_query == {
        "query_embeddings": [[0.1, 0.2]],
        "n_results": 4,
        "where": {
            "$and": [
                {"user_id": 1},
                {"vector_type": "document_chunk"},
            ]
        },
    }


def test_delete_document_chunks_deletes_vector_ids() -> None:
    collection = FakeVectorCollection()
    service = VectorStoreService(collection=collection)

    service.delete_document_chunks(
        vector_chunk_ids=["document:1:10:chunk:0", " "],
    )

    assert collection.last_delete == {
        "ids": ["document:1:10:chunk:0"],
    }
