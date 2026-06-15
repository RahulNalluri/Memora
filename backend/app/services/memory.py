from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Memory, MemoryEntity, MemoryKeyword, Message
from backend.app.schemas.memory_extraction import MemoryExtractionResult


class MemoryServiceError(Exception):
    pass


class SourceMessageNotFoundError(MemoryServiceError):
    pass


class UnsafeMemorySaveError(MemoryServiceError):
    pass


class MemoryService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def save_memory(
        self,
        extraction: MemoryExtractionResult,
        source_message_id: int | None = None,
        user_id: int | None = None,
    ) -> Memory:
        resolved_user_id = user_id or self.settings.default_user_id

        if extraction.importance_score == 0 or extraction.metadata.get(
            "unsafe_sensitive_data"
        ):
            raise UnsafeMemorySaveError("Unsafe or zero-importance memory cannot be saved")

        if source_message_id is not None:
            self._ensure_source_message_exists(
                source_message_id=source_message_id,
                user_id=resolved_user_id,
            )

        try:
            memory = Memory(
                user_id=resolved_user_id,
                source_message_id=source_message_id,
                raw_input=extraction.raw_input,
                summary=extraction.summary,
                intent=extraction.intent,
                memory_type=extraction.memory_type,
                importance_score=extraction.importance_score,
                confidence_score=extraction.confidence_score,
                should_store=True,
                is_active=True,
                memory_metadata=extraction.metadata,
            )

            self.db.add(memory)
            self.db.flush()

            for entity in self._unique_entities(extraction):
                self.db.add(
                    MemoryEntity(
                        memory_id=memory.id,
                        user_id=resolved_user_id,
                        entity_text=entity.text,
                        entity_type=entity.type,
                        normalized_value=entity.normalized_value,
                    )
                )

            for keyword in self._unique_keywords(extraction):
                self.db.add(
                    MemoryKeyword(
                        memory_id=memory.id,
                        user_id=resolved_user_id,
                        keyword=keyword,
                    )
                )

            self.db.commit()
            self.db.refresh(memory)

            return memory
        except Exception:
            self.db.rollback()
            raise

    def get_memory(
        self,
        memory_id: int,
        user_id: int | None = None,
    ) -> Memory | None:
        return (
            self.db.query(Memory)
            .filter(
                Memory.id == memory_id,
                Memory.user_id == (user_id or self.settings.default_user_id),
                Memory.is_active.is_(True),
            )
            .first()
        )

    def list_memories(
        self,
        user_id: int | None = None,
        memory_type: str | None = None,
        limit: int = 20,
    ) -> list[Memory]:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_limit = self._normalize_limit(limit)
        normalized_memory_type = self._normalize_optional_text(memory_type)

        query = self.db.query(Memory).filter(
            Memory.user_id == resolved_user_id,
            Memory.is_active.is_(True),
        )

        if normalized_memory_type is not None:
            query = query.filter(Memory.memory_type == normalized_memory_type)

        return (
            query.order_by(Memory.created_at.desc(), Memory.id.desc())
            .limit(normalized_limit)
            .all()
        )

    def _ensure_source_message_exists(
        self,
        source_message_id: int,
        user_id: int,
    ) -> None:
        source_message = (
            self.db.query(Message)
            .filter(
                Message.id == source_message_id,
                Message.user_id == user_id,
            )
            .first()
        )

        if source_message is None:
            raise SourceMessageNotFoundError(
                f"Source message not found: {source_message_id}"
            )

    def _unique_keywords(
        self,
        extraction: MemoryExtractionResult,
    ) -> list[str]:
        return list(dict.fromkeys(extraction.keywords))

    def _unique_entities(
        self,
        extraction: MemoryExtractionResult,
    ):
        seen = set()
        unique_entities = []

        for entity in extraction.entities:
            key = (
                entity.text.lower(),
                entity.type.lower(),
                entity.normalized_value.lower() if entity.normalized_value else None,
            )

            if key in seen:
                continue

            seen.add(key)
            unique_entities.append(entity)

        return unique_entities

    def _normalize_limit(self, limit: int) -> int:
        if limit <= 0:
            return 20

        return min(limit, 100)

    def _normalize_optional_text(self, value: str | None) -> str | None:
        if value is None:
            return None

        normalized = value.strip().lower()

        return normalized or None