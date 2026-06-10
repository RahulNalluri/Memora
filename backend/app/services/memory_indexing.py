from backend.app.db.models import Memory
from backend.app.services.embedding import EmbeddingService
from backend.app.services.vector_store import VectorStoreService


class MemoryIndexingServiceError(Exception):
    pass


class InactiveMemoryIndexError(MemoryIndexingServiceError):
    pass


class MemoryIndexingService:
    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store_service: VectorStoreService,
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store_service = vector_store_service

    def index_memory(self, memory: Memory) -> None:
        if not memory.is_active:
            raise InactiveMemoryIndexError("Inactive memory cannot be indexed")

        embedding = self.embedding_service.embed_text(memory.summary)

        self.vector_store_service.upsert_memory(
            memory_id=memory.id,
            user_id=memory.user_id,
            document=memory.summary,
            embedding=embedding,
            memory_type=memory.memory_type,
            importance_score=memory.importance_score,
            source_message_id=memory.source_message_id,
            created_at=memory.created_at.isoformat() if memory.created_at else None,
        )

    def delete_memory_index(self, memory_id: int) -> None:
        self.vector_store_service.delete_memory(memory_id=memory_id)