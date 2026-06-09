from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import Conversation, Message


ALLOWED_MESSAGE_ROLES = {"user", "assistant", "system", "tool"}


class ConversationServiceError(Exception):
    pass


class ConversationNotFoundError(ConversationServiceError):
    pass


class InvalidMessageRoleError(ConversationServiceError):
    pass


class ConversationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_conversation(
        self,
        title: str | None = None,
        user_id: int | None = None,
    ) -> Conversation:
        conversation = Conversation(
            user_id=user_id or self.settings.default_user_id,
            title=title,
        )

        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)

        return conversation

    def get_conversation(
        self,
        conversation_id: int,
        user_id: int | None = None,
    ) -> Conversation | None:
        return (
            self.db.query(Conversation)
            .filter(
                Conversation.id == conversation_id,
                Conversation.user_id == (user_id or self.settings.default_user_id),
            )
            .first()
        )

    def save_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        user_id: int | None = None,
        message_metadata: dict | None = None,
    ) -> Message:
        resolved_user_id = user_id or self.settings.default_user_id

        if role not in ALLOWED_MESSAGE_ROLES:
            raise InvalidMessageRoleError(f"Invalid message role: {role}")

        conversation = self.get_conversation(
            conversation_id=conversation_id,
            user_id=resolved_user_id,
        )

        if conversation is None:
            raise ConversationNotFoundError(
                f"Conversation not found: {conversation_id}"
            )

        message = Message(
            user_id=resolved_user_id,
            conversation_id=conversation.id,
            role=role,
            content=content,
            message_metadata=message_metadata,
        )

        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)

        return message

    def list_messages(
        self,
        conversation_id: int,
        user_id: int | None = None,
    ) -> list[Message]:
        resolved_user_id = user_id or self.settings.default_user_id

        conversation = self.get_conversation(
            conversation_id=conversation_id,
            user_id=resolved_user_id,
        )

        if conversation is None:
            raise ConversationNotFoundError(
                f"Conversation not found: {conversation_id}"
            )

        return (
            self.db.query(Message)
            .filter(
                Message.conversation_id == conversation_id,
                Message.user_id == resolved_user_id,
            )
            .order_by(Message.created_at.asc(), Message.id.asc())
            .all()
        )