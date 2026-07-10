from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.db.models import Document, DocumentChunk
from backend.app.services.embedding import EmbeddingService
from backend.app.services.vector_store import VectorStoreService


class DocumentRerankerProtocol(Protocol):
    def rerank(
        self,
        *,
        query: str,
        results: list["DocumentRetrievalResult"],
    ) -> list["DocumentRetrievalResult"]:
        raise NotImplementedError


@dataclass(frozen=True, slots=True)
class DocumentRetrievalScoringConfig:
    metadata_score: float = 3.0
    keyword_score: float = 4.0
    chunk_keyword_score: float = 5.0
    vector_base_score: float = 8.0
    exact_title_bonus: float = 8.0
    exact_owner_bonus: float = 5.0
    inferred_type_bonus: float = 6.0
    sensitivity_boost: dict[str, float] = field(
        default_factory=lambda: {
            "restricted": 1.0,
            "high": 0.7,
            "medium": 0.3,
            "low": 0.0,
        }
    )


@dataclass(frozen=True, slots=True)
class DocumentRetrievalConfig:
    max_terms: int = 16
    max_chunk_keyword_rows: int = 80
    vector_multiplier: int = 3
    default_limit: int = 5
    stopwords: set[str] = field(
        default_factory=lambda: {
            "a",
            "an",
            "and",
            "card",
            "document",
            "file",
            "for",
            "get",
            "give",
            "me",
            "my",
            "of",
            "open",
            "please",
            "send",
            "show",
            "the",
            "to",
        }
    )
    synonyms: dict[str, set[str]] = field(
        default_factory=lambda: {
            "aadhaar": {"aadhar", "adhar", "uidai", "identity"},
            "aadhar": {"aadhaar", "adhar", "uidai", "identity"},
            "cv": {"resume"},
            "resume": {"cv"},
            "income": {"salary", "earnings"},
            "certificate": set(),
            "medical": {"health", "report"},
            "bill": {"invoice", "receipt"},
            "passport": {"identity"},
            "pan": {"identity", "tax"},
        }
    )


@dataclass(slots=True)
class DocumentRetrievalResult:
    document: Document
    score: float
    sources: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    matched_chunk_ids: list[int] = field(default_factory=list)
    matched_chunk_previews: list[str] = field(default_factory=list)


class DocumentRetrievalService:
    def __init__(
        self,
        *,
        db: Session,
        embedding_service: EmbeddingService | None = None,
        vector_store_service: VectorStoreService | None = None,
        reranker: DocumentRerankerProtocol | None = None,
        config: DocumentRetrievalConfig | None = None,
        scoring_config: DocumentRetrievalScoringConfig | None = None,
    ) -> None:
        self.db = db
        self.embedding_service = embedding_service
        self.vector_store_service = vector_store_service
        self.reranker = reranker
        self.config = config or DocumentRetrievalConfig()
        self.scoring_config = scoring_config or DocumentRetrievalScoringConfig()

    def search_hybrid(
        self,
        *,
        query: str,
        user_id: int,
        limit: int | None = None,
        document_type: str | None = None,
        status: str = "active",
        sensitivity: str | None = None,
    ) -> list[DocumentRetrievalResult]:
        cleaned_query = " ".join(query.split())
        resolved_limit = limit or self.config.default_limit
        inferred_document_type = document_type or self._infer_document_type(
            cleaned_query
        )

        if not cleaned_query:
            return []

        results_by_document_id: dict[int, DocumentRetrievalResult] = {}

        self._apply_document_matches(
            query=cleaned_query,
            user_id=user_id,
            status=status,
            document_type=document_type,
            inferred_document_type=inferred_document_type,
            sensitivity=sensitivity,
            results_by_document_id=results_by_document_id,
        )
        self._apply_chunk_keyword_matches(
            query=cleaned_query,
            user_id=user_id,
            status=status,
            document_type=document_type,
            inferred_document_type=inferred_document_type,
            sensitivity=sensitivity,
            results_by_document_id=results_by_document_id,
        )
        self._apply_vector_matches(
            query=cleaned_query,
            user_id=user_id,
            limit=resolved_limit,
            status=status,
            document_type=document_type,
            inferred_document_type=inferred_document_type,
            sensitivity=sensitivity,
            results_by_document_id=results_by_document_id,
        )

        filtered_results = self._filter_results_for_inferred_type(
            results=list(results_by_document_id.values()),
            inferred_document_type=inferred_document_type,
            query=cleaned_query,
        )

        results = sorted(
            filtered_results,
            key=lambda result: (
                result.score,
                result.document.updated_at,
                result.document.id,
            ),
            reverse=True,
        )[:resolved_limit]

        if self.reranker is not None and results:
            return self.reranker.rerank(
                query=cleaned_query,
                results=results,
            )[:resolved_limit]

        return results

    def find_best_match(
        self,
        *,
        query: str,
        user_id: int,
        document_type: str | None = None,
        status: str = "active",
        sensitivity: str | None = None,
    ) -> DocumentRetrievalResult | None:
        results = self.search_hybrid(
            query=query,
            user_id=user_id,
            limit=1,
            document_type=document_type,
            status=status,
            sensitivity=sensitivity,
        )
        return results[0] if results else None

    def _apply_document_matches(
        self,
        *,
        query: str,
        user_id: int,
        status: str,
        document_type: str | None,
        sensitivity: str | None,
        inferred_document_type: str | None,
        results_by_document_id: dict[int, DocumentRetrievalResult],
    ) -> None:
        terms = self._query_terms(query)

        if not terms:
            return

        rows = (
            self._base_document_query(
                user_id=user_id,
                status=status,
                document_type=document_type,
                sensitivity=sensitivity,
            )
            .filter(
                or_(
                    *[
                        Document.normalized_title.ilike(f"%{term}%")
                        for term in terms
                    ],
                    *[
                        Document.normalized_owner_name.ilike(f"%{term}%")
                        for term in terms
                    ],
                    *[
                        Document.file_name.ilike(f"%{term}%")
                        for term in terms
                    ],
                    *[
                        Document.summary.ilike(f"%{term}%")
                        for term in terms
                    ],
                    *[
                        Document.document_type.ilike(f"%{term}%")
                        for term in terms
                    ],
                )
            )
            .all()
        )

        normalized_query = self._normalize_text(query)

        for document in rows:
            matched_terms = self._matched_document_terms(
                document=document,
                terms=terms,
            )

            if not matched_terms:
                continue

            score = (
                self.scoring_config.metadata_score
                + self._sensitivity_boost(document)
            )

            if document.normalized_title == normalized_query:
                score += self.scoring_config.exact_title_bonus

            if document.normalized_owner_name == normalized_query:
                score += self.scoring_config.exact_owner_bonus

            if (
                inferred_document_type is not None
                and document.document_type == inferred_document_type
            ):
                score += self.scoring_config.inferred_type_bonus

            self._add_or_update_result(
                document=document,
                score=score,
                source="metadata",
                matched_terms=matched_terms,
                results_by_document_id=results_by_document_id,
            )

            keywords = [
                keyword
                for keyword in (document.keywords or [])
                if any(term in keyword.lower() for term in terms)
            ]

            if keywords:
                self._add_or_update_result(
                    document=document,
                    score=self.scoring_config.keyword_score,
                    source="keyword",
                    matched_terms=keywords,
                    results_by_document_id=results_by_document_id,
                )

    def _apply_chunk_keyword_matches(
        self,
        *,
        query: str,
        user_id: int,
        status: str,
        document_type: str | None,
        sensitivity: str | None,
        inferred_document_type: str | None,
        results_by_document_id: dict[int, DocumentRetrievalResult],
    ) -> None:
        terms = self._query_terms(query)

        if not terms:
            return

        rows = (
            self.db.query(DocumentChunk, Document)
            .join(Document, Document.id == DocumentChunk.document_id)
            .filter(
                DocumentChunk.user_id == user_id,
                Document.user_id == user_id,
                Document.status == status,
                *self._optional_document_filters(
                    document_type=document_type,
                    sensitivity=sensitivity,
                ),
                or_(
                    *[
                        DocumentChunk.chunk_text.ilike(f"%{term}%")
                        for term in terms
                    ]
                ),
            )
            .limit(self.config.max_chunk_keyword_rows)
            .all()
        )

        for chunk, document in rows:
            matched_terms = [
                term
                for term in terms
                if term in self._normalize_text(chunk.chunk_text)
            ]

            if not matched_terms:
                continue

            score = self.scoring_config.chunk_keyword_score

            if (
                inferred_document_type is not None
                and document.document_type == inferred_document_type
            ):
                score += self.scoring_config.inferred_type_bonus

            self._add_or_update_result(
                document=document,
                score=score,
                source="chunk_keyword",
                matched_terms=matched_terms,
                chunk=chunk,
                results_by_document_id=results_by_document_id,
            )

    def _apply_vector_matches(
        self,
        *,
        query: str,
        user_id: int,
        limit: int,
        status: str,
        document_type: str | None,
        inferred_document_type: str | None,
        sensitivity: str | None,
        results_by_document_id: dict[int, DocumentRetrievalResult],
    ) -> None:
        if self.embedding_service is None or self.vector_store_service is None:
            return

        query_embedding = self.embedding_service.embed_text(query)
        vector_response = self.vector_store_service.query_document_chunks(
            query_embedding=query_embedding,
            user_id=user_id,
            n_results=max(limit * self.config.vector_multiplier, limit),
        )
        ids = vector_response.get("ids", [[]])[0]
        distances = vector_response.get("distances", [[]])[0]
        metadatas = vector_response.get("metadatas", [[]])[0]

        for index, _vector_id in enumerate(ids):
            metadata = metadatas[index] if index < len(metadatas) else {}
            chunk_id = metadata.get("chunk_id")

            if chunk_id is None:
                continue

            row = (
                self.db.query(DocumentChunk, Document)
                .join(Document, Document.id == DocumentChunk.document_id)
                .filter(
                    DocumentChunk.id == int(chunk_id),
                    DocumentChunk.user_id == user_id,
                    Document.user_id == user_id,
                    Document.status == status,
                    *self._optional_document_filters(
                        document_type=document_type,
                        sensitivity=sensitivity,
                    ),
                )
                .first()
            )

            if row is None:
                continue

            chunk, document = row
            distance = distances[index] if index < len(distances) else None
            score = self._vector_score(distance)

            if (
                inferred_document_type is not None
                and document.document_type == inferred_document_type
            ):
                score += self.scoring_config.inferred_type_bonus

            self._add_or_update_result(
                document=document,
                score=score,
                source="vector",
                matched_terms=[],
                chunk=chunk,
                results_by_document_id=results_by_document_id,
            )

    def _base_document_query(
        self,
        *,
        user_id: int,
        status: str,
        document_type: str | None,
        sensitivity: str | None,
    ):
        return self.db.query(Document).filter(
            Document.user_id == user_id,
            Document.status == status,
            *self._optional_document_filters(
                document_type=document_type,
                sensitivity=sensitivity,
            ),
        )

    def _optional_document_filters(
        self,
        *,
        document_type: str | None,
        sensitivity: str | None,
    ) -> list:
        filters = []

        if document_type is not None:
            filters.append(Document.document_type == document_type)

        if sensitivity is not None:
            filters.append(Document.sensitivity == sensitivity)

        return filters

    def _add_or_update_result(
        self,
        *,
        document: Document,
        score: float,
        source: str,
        matched_terms: list[str],
        results_by_document_id: dict[int, DocumentRetrievalResult],
        chunk: DocumentChunk | None = None,
    ) -> None:
        existing = results_by_document_id.get(document.id)

        if existing is None:
            existing = DocumentRetrievalResult(
                document=document,
                score=0.0,
            )
            results_by_document_id[document.id] = existing

        existing.score += score

        if source not in existing.sources:
            existing.sources.append(source)

        for term in matched_terms:
            if term not in existing.matched_terms:
                existing.matched_terms.append(term)

        if chunk is not None and chunk.id not in existing.matched_chunk_ids:
            existing.matched_chunk_ids.append(chunk.id)
            existing.matched_chunk_previews.append(
                self._preview(chunk.chunk_text)
            )

    def _query_terms(self, query: str) -> list[str]:
        raw_terms = re.findall(r"[a-z0-9]+", query.lower())
        expanded_terms: list[str] = []

        for raw_term in raw_terms:
            term = self._normalize_query_term(raw_term)

            if len(term) < 2 or term in self.config.stopwords:
                continue

            self._append_unique(expanded_terms, term)

            for synonym in self.config.synonyms.get(term, set()):
                self._append_unique(expanded_terms, synonym)

            for typo_variant in self._typo_variants(term):
                self._append_unique(expanded_terms, typo_variant)

            if len(expanded_terms) >= self.config.max_terms:
                break

        return expanded_terms[: self.config.max_terms]

    def _normalize_query_term(self, value: str) -> str:
        normalized = value.strip().lower()

        direct_map = {
            "aadhar": "aadhaar",
            "adhar": "aadhaar",
            "uidai": "aadhaar",
            "licence": "license",
        }

        return direct_map.get(normalized, normalized)

    def _typo_variants(self, value: str) -> set[str]:
        variants: set[str] = set()

        if value == "aadhaar":
            variants.update({"aadhar", "adhar"})

        if value == "resume":
            variants.update({"cv"})

        if value == "certificate":
            variants.update({"cert"})

        return variants

    def _normalize_text(self, value: str) -> str:
        return " ".join(value.casefold().split())

    def _append_unique(self, values: list[str], value: str) -> None:
        cleaned = value.strip().lower()

        if cleaned and cleaned not in values:
            values.append(cleaned)

    def _infer_document_type(self, query: str) -> str | None:
        terms = set(self._query_terms(query))
        normalized_query = self._normalize_text(query)

        rules: tuple[tuple[str, set[str]], ...] = (
            ("resume", {"resume", "cv", "curriculum vitae"}),
            (
                "identity",
                {
                    "aadhaar",
                    "aadhar",
                    "adhar",
                    "uidai",
                    "pan",
                    "passport",
                    "identity",
                },
            ),
            (
                "income_certificate",
                {"income certificate", "income", "salary", "earnings"},
            ),
            ("medical", {"medical", "health", "report"}),
            ("bill", {"bill", "invoice", "receipt"}),
            (
                "education",
                {
                    "academic",
                    "campus",
                    "college",
                    "degree",
                    "education",
                    "hackathon",
                    "institute",
                    "marksheet",
                    "student",
                    "university",
                },
            ),
            ("certificate", {"certificate", "cert"}),
            ("legal", {"legal", "agreement", "contract"}),
        )

        for document_type, triggers in rules:
            for trigger in triggers:
                if " " in trigger and trigger in normalized_query:
                    return document_type

                if trigger in terms:
                    return document_type

        return None

    def _filter_results_for_inferred_type(
        self,
        *,
        results: list[DocumentRetrievalResult],
        inferred_document_type: str | None,
        query: str,
    ) -> list[DocumentRetrievalResult]:
        if inferred_document_type is None:
            return results

        distinctive_lexical_results = [
            result
            for result in results
            if self._result_matches_distinctive_query_terms(
                result=result,
                query=query,
            )
        ]

        matching_type_results = [
            result
            for result in results
            if result.document.document_type == inferred_document_type
        ]

        if not matching_type_results:
            return distinctive_lexical_results or [
                result
                for result in results
                if any(source != "vector" for source in result.sources)
            ]

        merged_results: dict[int, DocumentRetrievalResult] = {
            result.document.id: result for result in matching_type_results
        }

        for result in distinctive_lexical_results:
            merged_results.setdefault(result.document.id, result)

        return list(merged_results.values())

    def _matched_document_terms(
        self,
        *,
        document: Document,
        terms: list[str],
    ) -> list[str]:
        searchable_text = self._normalize_text(
            " ".join(
                [
                    document.normalized_title or "",
                    document.normalized_owner_name or "",
                    document.file_name or "",
                    document.summary or "",
                    document.document_type or "",
                ]
            )
        )

        return [term for term in terms if term in searchable_text]

    def _result_matches_distinctive_query_terms(
        self,
        *,
        result: DocumentRetrievalResult,
        query: str,
    ) -> bool:
        distinctive_terms = self._distinctive_query_terms(query)

        if not distinctive_terms:
            return False

        lexical_sources = {"metadata", "keyword", "chunk_keyword"}

        if not any(source in lexical_sources for source in result.sources):
            return False

        matched_terms = {term.lower() for term in result.matched_terms}

        return any(term in matched_terms for term in distinctive_terms)

    def _distinctive_query_terms(self, query: str) -> set[str]:
        generic_document_terms = {
            "academic",
            "bill",
            "card",
            "certificate",
            "cert",
            "cv",
            "document",
            "education",
            "file",
            "identity",
            "income",
            "medical",
            "pdf",
            "proof",
            "report",
            "resume",
        }

        return {
            term
            for term in self._query_terms(query)
            if len(term) >= 2 and term not in generic_document_terms
        }

    def _preview(self, value: str) -> str:
        cleaned = " ".join(value.split())
        return cleaned[:240]

    def _vector_score(self, distance: Any) -> float:
        if distance is None:
            return self.scoring_config.vector_base_score

        try:
            normalized_distance = max(float(distance), 0.0)
        except (TypeError, ValueError):
            return self.scoring_config.vector_base_score

        return max(
            self.scoring_config.vector_base_score - normalized_distance,
            0.0,
        )

    def _sensitivity_boost(self, document: Document) -> float:
        return self.scoring_config.sensitivity_boost.get(
            document.sensitivity,
            0.0,
        )
