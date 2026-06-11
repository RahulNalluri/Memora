import re
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Memory, MemoryEntity, MemoryKeyword
from backend.app.schemas.retrieval import RetrievalQuery, RetrievalResult
from backend.app.services.embedding import EmbeddingService
from backend.app.services.vector_store import VectorStoreService


KEYWORD_MATCH_SCORE = 3.0
ENTITY_MATCH_SCORE = 4.0
METADATA_MATCH_SCORE = 2.0
VECTOR_MATCH_BASE_SCORE = 5.0
IMPORTANCE_SCORE_WEIGHT = 0.2

STOPWORDS = {
    "a",
    "about",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "did",
    "do",
    "does",
    "for",
    "from",
    "have",
    "i",
    "in",
    "is",
    "it",
    "me",
    "my",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "what",
    "when",
    "where",
    "which",
    "who",
    "with",
}


class RetrievalService:
    def __init__(
        self,
        db: Session,
        embedding_service: EmbeddingService | None = None,
        vector_store_service: VectorStoreService | None = None,
    ) -> None:
        self.db = db
        self.settings = get_settings()
        self.embedding_service = embedding_service
        self.vector_store_service = vector_store_service

    def search_sqlite(self, query: RetrievalQuery) -> list[RetrievalResult]:
        results_by_memory_id: dict[int, RetrievalResult] = {}

        self._apply_keyword_matches(
            query=query,
            results_by_memory_id=results_by_memory_id,
        )
        self._apply_entity_matches(
            query=query,
            results_by_memory_id=results_by_memory_id,
        )
        self._apply_metadata_matches(
            query=query,
            results_by_memory_id=results_by_memory_id,
        )

        return self._sort_and_limit(
            results=list(results_by_memory_id.values()),
            limit=query.limit,
        )

    def search_vector(self, query: RetrievalQuery) -> list[RetrievalResult]:
        if self.embedding_service is None or self.vector_store_service is None:
            raise ValueError(
                "embedding_service and vector_store_service are required for vector search"
            )

        query_embedding = self.embedding_service.embed_text(query.query)
        vector_response = self.vector_store_service.query_memories(
            query_embedding=query_embedding,
            user_id=query.user_id,
            n_results=query.limit,
        )

        return self._vector_response_to_results(
            vector_response=vector_response,
            query=query,
        )
    def search_hybrid(self, query: RetrievalQuery) -> list[RetrievalResult]:
        sqlite_results = self.search_sqlite(query)

        try:
            vector_results = self.search_vector(query)
        except ValueError:
            vector_results = []

        return self._merge_results(
            results=[*sqlite_results, *vector_results],
            limit=query.limit,
        )

    def _vector_response_to_results(
        self,
        vector_response: dict[str, Any],
        query: RetrievalQuery,
    ) -> list[RetrievalResult]:
        ids = vector_response.get("ids", [[]])[0]
        distances = vector_response.get("distances", [[]])[0]

        results: list[RetrievalResult] = []

        for index, memory_id_value in enumerate(ids):
            try:
                memory_id = int(memory_id_value)
            except (TypeError, ValueError):
                continue
            memory = self._get_active_memory(
                memory_id=memory_id,
                user_id=query.user_id,
            )

            if memory is None:
                continue

            if not self._memory_type_allowed(memory, query):
                continue

            distance = distances[index] if index < len(distances) else None
            vector_score = self._vector_score(distance)

            results.append(
                RetrievalResult(
                    memory_id=memory.id,
                    summary=memory.summary,
                    memory_type=memory.memory_type,
                    score=vector_score + self._importance_boost(memory),
                    sources=["vector"],
                    matched_terms=[query.query],
                )
            )

        return self._sort_and_limit(results=results, limit=query.limit)

    def _apply_keyword_matches(
        self,
        query: RetrievalQuery,
        results_by_memory_id: dict[int, RetrievalResult],
    ) -> None:
        terms = self._query_terms(query.query)

        if not terms:
            return

        rows = (
            self.db.query(Memory, MemoryKeyword.keyword)
            .join(MemoryKeyword, MemoryKeyword.memory_id == Memory.id)
            .filter(
                Memory.user_id == query.user_id,
                Memory.is_active.is_(True),
                MemoryKeyword.user_id == query.user_id,
                or_(*[MemoryKeyword.keyword.ilike(f"%{term}%") for term in terms]),
            )
            .all()
        )

        for memory, matched_keyword in rows:
            if not self._memory_type_allowed(memory, query):
                continue

            self._add_or_update_result(
                memory=memory,
                score=KEYWORD_MATCH_SCORE,
                source="keyword",
                matched_term=matched_keyword,
                results_by_memory_id=results_by_memory_id,
            )

    def _apply_entity_matches(
        self,
        query: RetrievalQuery,
        results_by_memory_id: dict[int, RetrievalResult],
    ) -> None:
        terms = self._query_terms(query.query)

        if not terms:
            return

        rows = (
            self.db.query(Memory, MemoryEntity.entity_text)
            .join(MemoryEntity, MemoryEntity.memory_id == Memory.id)
            .filter(
                Memory.user_id == query.user_id,
                Memory.is_active.is_(True),
                MemoryEntity.user_id == query.user_id,
                or_(*[MemoryEntity.entity_text.ilike(f"%{term}%") for term in terms]),
            )
            .all()
        )

        for memory, matched_entity in rows:
            if not self._memory_type_allowed(memory, query):
                continue

            self._add_or_update_result(
                memory=memory,
                score=ENTITY_MATCH_SCORE,
                source="entity",
                matched_term=matched_entity,
                results_by_memory_id=results_by_memory_id,
            )

    def _apply_metadata_matches(
        self,
        query: RetrievalQuery,
        results_by_memory_id: dict[int, RetrievalResult],
    ) -> None:
        terms = self._query_terms(query.query)

        if not terms:
            return

        rows = (
            self.db.query(Memory)
            .filter(
                Memory.user_id == query.user_id,
                Memory.is_active.is_(True),
                or_(
                    *[Memory.summary.ilike(f"%{term}%") for term in terms],
                    *[Memory.raw_input.ilike(f"%{term}%") for term in terms],
                    *[Memory.intent.ilike(f"%{term}%") for term in terms],
                    *[Memory.memory_type.ilike(f"%{term}%") for term in terms],
                ),
            )
            .all()
        )

        for memory in rows:
            if not self._memory_type_allowed(memory, query):
                continue

            self._add_or_update_result(
                memory=memory,
                score=METADATA_MATCH_SCORE,
                source="metadata",
                matched_term=query.query,
                results_by_memory_id=results_by_memory_id,
            )

    def _add_or_update_result(
        self,
        memory: Memory,
        score: float,
        source: str,
        matched_term: str,
        results_by_memory_id: dict[int, RetrievalResult],
    ) -> None:
        existing_result = results_by_memory_id.get(memory.id)

        if existing_result is None:
            results_by_memory_id[memory.id] = RetrievalResult(
                memory_id=memory.id,
                summary=memory.summary,
                memory_type=memory.memory_type,
                score=score + self._importance_boost(memory),
                sources=[source],
                matched_terms=[matched_term],
            )
            return

        existing_result.score += score
        existing_result.sources = list(
            dict.fromkeys([*existing_result.sources, source])
        )
        existing_result.matched_terms = list(
            dict.fromkeys([*existing_result.matched_terms, matched_term])
        )

    def _get_active_memory(
        self,
        memory_id: int,
        user_id: int,
    ) -> Memory | None:
        return (
            self.db.query(Memory)
            .filter(
                Memory.id == memory_id,
                Memory.user_id == user_id,
                Memory.is_active.is_(True),
            )
            .first()
        )

    def _memory_type_allowed(
        self,
        memory: Memory,
        query: RetrievalQuery,
    ) -> bool:
        if not query.memory_types:
            return True

        return memory.memory_type in query.memory_types

    def _importance_boost(self, memory: Memory) -> float:
        return memory.importance_score * IMPORTANCE_SCORE_WEIGHT

    def _query_terms(self, query: str) -> list[str]:
        raw_terms = re.findall(r"[a-zA-Z0-9]+", query.lower())
        terms = []

        for term in raw_terms:
            if len(term) < 3:
                continue

            if term in STOPWORDS:
                continue

            if term not in terms:
                terms.append(term)

        return terms

    def _vector_score(self, distance: float | None) -> float:
        if distance is None:
            return VECTOR_MATCH_BASE_SCORE

        return max(0.0, VECTOR_MATCH_BASE_SCORE - float(distance))
    
    def _merge_results(
        self,
        results: list[RetrievalResult],
        limit: int,
    ) -> list[RetrievalResult]:
        merged_by_memory_id: dict[int, RetrievalResult] = {}

        for result in results:
            existing_result = merged_by_memory_id.get(result.memory_id)

            if existing_result is None:
                merged_by_memory_id[result.memory_id] = result
                continue

            existing_result.score += result.score
            existing_result.sources = list(
                dict.fromkeys([*existing_result.sources, *result.sources])
            )
            existing_result.matched_terms = list(
                dict.fromkeys([*existing_result.matched_terms, *result.matched_terms])
            )

        return self._sort_and_limit(
            results=list(merged_by_memory_id.values()),
            limit=limit,
        )
    
    
    
    def _sort_and_limit(
        self,
        results: list[RetrievalResult],
        limit: int,
    ) -> list[RetrievalResult]:
        results.sort(key=lambda result: result.score, reverse=True)
        return results[:limit]