from typing import Any

from backend.app.core.config import get_settings


class VectorStoreServiceError(Exception):
    pass


class EmptyVectorDocumentError(VectorStoreServiceError):
    pass


class EmptyEmbeddingError(VectorStoreServiceError):
    pass


class VectorCollectionProtocol:
    def upsert(
        self,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict[str, Any]],
    ) -> None:
        raise NotImplementedError

    def query(
        self,
        query_embeddings: list[list[float]],
        n_results: int,
        where: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def delete(self, ids: list[str]) -> None:
        raise NotImplementedError


class VectorStoreService:
    def __init__(
        self,
        collection: VectorCollectionProtocol | None = None,
        collection_name: str = "memories",
    ) -> None:
        self.settings = get_settings()
        self.collection_name = collection_name
        self._collection = collection

    @property
    def collection(self) -> VectorCollectionProtocol:
        if self._collection is None:
            import chromadb

            client = chromadb.PersistentClient(path=self.settings.chroma_persist_dir)
            self._collection = client.get_or_create_collection(
                name=self.collection_name
            )

        return self._collection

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
        cleaned_document = self._clean_document(document)
        cleaned_embedding = self._clean_embedding(embedding)

        metadata: dict[str, Any] = {
            "user_id": user_id,
            "memory_id": memory_id,
            "memory_type": memory_type,
            "importance_score": importance_score,
        }

        if source_message_id is not None:
            metadata["source_message_id"] = source_message_id

        if created_at is not None:
            metadata["created_at"] = created_at

        self.collection.upsert(
            ids=[str(memory_id)],
            documents=[cleaned_document],
            embeddings=[cleaned_embedding],
            metadatas=[metadata],
        )

    def query_memories(
        self,
        query_embedding: list[float],
        user_id: int,
        n_results: int = 5,
    ) -> dict[str, Any]:
        cleaned_embedding = self._clean_embedding(query_embedding)

        return self.collection.query(
            query_embeddings=[cleaned_embedding],
            n_results=n_results,
            where={"user_id": user_id},
        )

    def delete_memory(self, memory_id: int) -> None:
        self.collection.delete(ids=[str(memory_id)])

    def _clean_document(self, document: str) -> str:
        cleaned_document = document.strip()

        if not cleaned_document:
            raise EmptyVectorDocumentError("Vector document cannot be empty")

        return cleaned_document

    def _clean_embedding(self, embedding: list[float]) -> list[float]:
        if not embedding:
            raise EmptyEmbeddingError("Embedding cannot be empty")

        return [float(value) for value in embedding]