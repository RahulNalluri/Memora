import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.services.conversation import (
    ConversationNotFoundError,
    ConversationService,
    InvalidMessageRoleError,
)


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = TestingSessionLocal()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def test_create_conversation(db_session) -> None:
    service = ConversationService(db=db_session)

    conversation = service.create_conversation(title="Test conversation")

    assert conversation.id is not None
    assert conversation.user_id == 1
    assert conversation.title == "Test conversation"


def test_get_conversation(db_session) -> None:
    service = ConversationService(db=db_session)
    created = service.create_conversation(title="Memory planning")

    found = service.get_conversation(conversation_id=created.id)

    assert found is not None
    assert found.id == created.id
    assert found.title == "Memory planning"


def test_save_user_message(db_session) -> None:
    service = ConversationService(db=db_session)
    conversation = service.create_conversation(title="Chat")

    message = service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="I want to watch Interstellar this weekend.",
        message_metadata={"source": "test"},
    )

    assert message.id is not None
    assert message.user_id == 1
    assert message.conversation_id == conversation.id
    assert message.role == "user"
    assert message.content == "I want to watch Interstellar this weekend."
    assert message.message_metadata == {"source": "test"}


def test_save_assistant_message(db_session) -> None:
    service = ConversationService(db=db_session)
    conversation = service.create_conversation(title="Chat")

    message = service.save_message(
        conversation_id=conversation.id,
        role="assistant",
        content="Added Interstellar to your watchlist.",
    )

    assert message.role == "assistant"
    assert message.content == "Added Interstellar to your watchlist."


def test_list_messages_returns_messages_in_order(db_session) -> None:
    service = ConversationService(db=db_session)
    conversation = service.create_conversation(title="Chat")

    first = service.save_message(
        conversation_id=conversation.id,
        role="user",
        content="Hello",
    )
    second = service.save_message(
        conversation_id=conversation.id,
        role="assistant",
        content="Hi, how can I help?",
    )

    messages = service.list_messages(conversation_id=conversation.id)

    assert [message.id for message in messages] == [first.id, second.id]
    assert [message.content for message in messages] == [
        "Hello",
        "Hi, how can I help?",
    ]


def test_save_message_rejects_invalid_role(db_session) -> None:
    service = ConversationService(db=db_session)
    conversation = service.create_conversation(title="Chat")

    with pytest.raises(InvalidMessageRoleError, match="Invalid message role"):
        service.save_message(
            conversation_id=conversation.id,
            role="invalid",
            content="Bad role",
        )


def test_save_message_rejects_missing_conversation(db_session) -> None:
    service = ConversationService(db=db_session)

    with pytest.raises(ConversationNotFoundError, match="Conversation not found"):
        service.save_message(
            conversation_id=999,
            role="user",
            content="Hello",
        )


def test_list_messages_rejects_missing_conversation(db_session) -> None:
    service = ConversationService(db=db_session)

    with pytest.raises(ConversationNotFoundError, match="Conversation not found"):
        service.list_messages(conversation_id=999)