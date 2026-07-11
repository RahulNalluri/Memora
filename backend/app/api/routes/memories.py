from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_embedding_service,
    get_current_user_id,
    get_vector_store_service,
)
from backend.app.db.session import get_db
from backend.app.schemas.discovery import MemoryType
from backend.app.schemas.memory import MemoryRead, MemorySearchResponse
from backend.app.schemas.retrieval import RetrievalQuery
from backend.app.services.embedding import EmbeddingService
from backend.app.services.memory import MemoryService
from backend.app.services.retrieval import RetrievalService
from backend.app.services.vector_store import VectorStoreService


router = APIRouter(prefix="/memories", tags=["memories"])


@router.get("", response_model=list[MemoryRead])
def list_memories(
    memory_type: MemoryType | None = None,
    limit: int = Query(default=20, gt=0, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> list[MemoryRead]:
    memory_service = MemoryService(db=db)

    return memory_service.list_memories(
        user_id=user_id,
        memory_type=memory_type.value if memory_type else None,
        limit=limit,
    )


@router.get("/search", response_model=MemorySearchResponse)
def search_memories(
    query: str = Query(min_length=1),
    memory_types: list[MemoryType] = Query(default_factory=list),
    limit: int = Query(default=5, gt=0, le=20),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
    embedding_service: EmbeddingService = Depends(get_embedding_service),
    vector_store_service: VectorStoreService = Depends(get_vector_store_service),
) -> MemorySearchResponse:
    cleaned_query = query.strip()

    if not cleaned_query:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="query cannot be empty",
        )

    retrieval_query = RetrievalQuery(
        query=cleaned_query,
        user_id=user_id,
        memory_types=[memory_type.value for memory_type in memory_types],
        limit=limit,
    )

    retrieval_service = RetrievalService(
        db=db,
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    results = retrieval_service.search_hybrid(retrieval_query)

    return MemorySearchResponse(
        query=cleaned_query,
        total_results=len(results),
        results=results,
    )
