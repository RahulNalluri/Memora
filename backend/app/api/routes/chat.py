from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status

from backend.app.api.dependencies import get_chat_service, get_current_user_id
from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.services.chat import ChatConversationNotFoundError, ChatService


router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    user_id: int = Depends(get_current_user_id),
    chat_service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    try:
        return chat_service.handle_message(
            request=request.model_copy(update={"user_id": user_id}),
            current_datetime=datetime.now(UTC),
        )
    except ChatConversationNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
