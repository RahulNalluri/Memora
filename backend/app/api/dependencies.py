from functools import lru_cache

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.security import InvalidAccessTokenError, JWTService
from backend.app.db.models import User
from backend.app.db.session import get_db
from backend.app.services.birthday import BirthdayService
from backend.app.services.auth import (
    AuthenticatedUserNotFoundError,
    AuthService,
    InactiveUserError,
)
from backend.app.services.chat import ChatService
from backend.app.services.context_builder import ContextBuilder
from backend.app.services.conversation import ConversationService
from backend.app.services.discovery import DiscoveryService
from backend.app.services.document import DocumentService
from backend.app.services.document_indexing import DocumentIndexingService
from backend.app.services.document_retrieval import DocumentRetrievalService
from backend.app.services.embedding import EmbeddingService
from backend.app.services.habit import HabitService
from backend.app.services.habit_chat_action import (
    HabitChatActionService,
)
from backend.app.services.llm.provider import (
    OpenAICompatibleLLMProvider,
)
from backend.app.services.memory import MemoryService
from backend.app.services.memory_extraction import (
    MemoryExtractionService,
)
from backend.app.services.memory_indexing import MemoryIndexingService
from backend.app.services.notification import NotificationService
from backend.app.services.reminder import ReminderService
from backend.app.services.response_generation import (
    ResponseGenerationService,
)
from backend.app.services.retrieval import RetrievalService
from backend.app.services.task import TaskService
from backend.app.services.vector_store import VectorStoreService
from backend.app.services.watchlist import WatchlistService


oauth2_bearer = OAuth2PasswordBearer(
    tokenUrl="/auth/development-token",
    auto_error=False,
)


def get_current_user(
    token: str | None = Depends(oauth2_bearer),
    db: Session = Depends(get_db),
) -> User:
    settings = get_settings()
    auth_service = AuthService(db=db, settings=settings)

    try:
        if token:
            claims = JWTService(settings=settings).decode_access_token(token)
            return auth_service.get_active_user(user_id=claims.user_id)

        if settings.auth_required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication is required.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        return auth_service.get_active_user(
            user_id=settings.default_user_id
        )
    except InvalidAccessTokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except AuthenticatedUserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except InactiveUserError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error


def get_current_user_id(
    token: str | None = Depends(oauth2_bearer),
    db: Session = Depends(get_db),
) -> int:
    settings = get_settings()

    if not token:
        if settings.auth_required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication is required.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return settings.default_user_id

    try:
        claims = JWTService(settings=settings).decode_access_token(token)
        user = AuthService(
            db=db,
            settings=settings,
        ).get_active_user(user_id=claims.user_id)
    except InvalidAccessTokenError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except AuthenticatedUserNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(error),
            headers={"WWW-Authenticate": "Bearer"},
        ) from error
    except InactiveUserError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error

    return user.id


def get_current_admin_user(
    user: User = Depends(get_current_user),
) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Current user does not have admin access.",
        )
    return user


@lru_cache
def get_embedding_service() -> EmbeddingService:
    return EmbeddingService()


@lru_cache
def get_vector_store_service() -> VectorStoreService:
    return VectorStoreService()


@lru_cache
def get_document_vector_store_service() -> VectorStoreService:
    return VectorStoreService(collection_name="document_chunks")


def get_llm_provider() -> OpenAICompatibleLLMProvider:
    return OpenAICompatibleLLMProvider(
        settings=get_settings()
    )


def get_chat_service(
    db: Session = Depends(get_db),
    embedding_service: EmbeddingService = Depends(
        get_embedding_service
    ),
    vector_store_service: VectorStoreService = Depends(
        get_vector_store_service
    ),
    document_vector_store_service: VectorStoreService = Depends(
        get_document_vector_store_service
    ),
) -> ChatService:
    settings = get_settings()
    llm_provider = get_llm_provider()

    conversation_service = ConversationService(db=db)
    discovery_service = DiscoveryService(
        llm_provider=llm_provider
    )
    memory_extraction_service = MemoryExtractionService(
        llm_provider=llm_provider,
        default_timezone=settings.default_timezone,
    )
    memory_service = MemoryService(db=db)
    habit_service = HabitService(db=db)

    memory_indexing_service = MemoryIndexingService(
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    retrieval_service = RetrievalService(
        db=db,
        embedding_service=embedding_service,
        vector_store_service=vector_store_service,
    )

    habit_chat_action_service = HabitChatActionService(
        habit_service=habit_service,
        default_timezone=settings.default_timezone,
    )
    document_service = DocumentService(db=db)

    return ChatService(
        conversation_service=conversation_service,
        discovery_service=discovery_service,
        memory_extraction_service=memory_extraction_service,
        memory_service=memory_service,
        retrieval_service=retrieval_service,
        context_builder=ContextBuilder(),
        response_generation_service=ResponseGenerationService(
            llm_provider=llm_provider
        ),
        task_service=TaskService(db=db),
        watchlist_service=WatchlistService(db=db),
        reminder_service=ReminderService(db=db),
        notification_service=NotificationService(db=db),
        habit_chat_action_service=habit_chat_action_service,
        birthday_service=BirthdayService(db=db),
        document_service=document_service,
        document_indexing_service=DocumentIndexingService(
            db=db,
            embedding_service=embedding_service,
            vector_store_service=document_vector_store_service,
        ),
        document_retrieval_service=DocumentRetrievalService(
            db=db,
            embedding_service=embedding_service,
            vector_store_service=document_vector_store_service,
        ),
        memory_indexing_service=memory_indexing_service,
    )
