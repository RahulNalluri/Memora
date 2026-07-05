import pytest
from pydantic import ValidationError

from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.retrieval import RetrievalResult


def make_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="ask_memory",
        memory_candidate=False,
        memory_type=None,
        importance_score=0,
        requires_retrieval=True,
        retrieval_targets=["memories"],
        requires_llm_response=True,
        requires_action=True,
        action_type="search_memory",
        entities=[],
        keywords=[],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=False,
        reasoning="User is asking about stored memory.",
    )


def test_chat_request_strips_message() -> None:
    request = ChatRequest(
        message="  What movie did I want to watch?  ",
        conversation_id=10,
        user_id=1,
    )

    assert request.message == "What movie did I want to watch?"
    assert request.conversation_id == 10
    assert request.user_id == 1


def test_chat_request_rejects_empty_message() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(message="   ")


def test_chat_request_accepts_document_attachment() -> None:
    request = ChatRequest(
        message="Save this document and send it whenever I ask.",
        document_attachment={
            "file_name": "rahul-aadhaar.pdf",
            "file_path": "storage/documents/rahul-aadhaar.pdf",
            "mime_type": "application/pdf",
            "file_size": 87100,
            "checksum": "ABC123",
            "title": "Rahul Aadhaar Card",
            "document_type": "identity",
            "sensitivity": "restricted",
            "keywords": ["aadhaar", "identity", "aadhaar"],
        },
    )

    assert request.document_attachment is not None
    assert request.document_attachment.checksum == "abc123"
    assert request.document_attachment.mime_type == "application/pdf"
    assert request.document_attachment.keywords == ["aadhaar", "identity"]


def test_chat_response_strips_assistant_response() -> None:
    response = ChatResponse(
        assistant_response="  You wanted to watch Fight Club this weekend.  ",
        conversation_id=1,
        user_message_id=10,
        assistant_message_id=11,
        discovery=make_discovery(),
        retrieval_results=[
            RetrievalResult(
                memory_id=5,
                summary="User wants to watch Fight Club this weekend.",
                memory_type="watchlist",
                score=8.0,
                sources=["keyword", "vector"],
                matched_terms=["movie"],
            )
        ],
        retrieved_context=(
            "Relevant memories:\n"
            "1. [watchlist] User wants to watch Fight Club this weekend."
        ),
    )

    assert response.assistant_response == "You wanted to watch Fight Club this weekend."
    assert response.conversation_id == 1
    assert response.user_message_id == 10
    assert response.assistant_message_id == 11
    assert response.retrieval_results[0].memory_id == 5
    assert "Fight Club" in response.retrieved_context


def test_chat_response_rejects_empty_assistant_response() -> None:
    with pytest.raises(ValidationError):
        ChatResponse(
            assistant_response="   ",
            conversation_id=1,
            user_message_id=10,
            discovery=make_discovery(),
        )


def test_chat_response_supports_action_ids() -> None:
    response = ChatResponse(
        assistant_response="Added Fight Club to your watchlist.",
        conversation_id=1,
        user_message_id=10,
        assistant_message_id=11,
        discovery=DiscoveryResult(
            primary_intent="create_watchlist_item",
            memory_candidate=True,
            memory_type="watchlist",
            importance_score=5,
            requires_retrieval=False,
            retrieval_targets=[],
            requires_llm_response=True,
            requires_action=True,
            action_type="create_watchlist_item",
            entities=["Fight Club"],
            keywords=["movie", "fight", "club"],
            sensitive_data_detected=False,
            sensitive_data_types=[],
            should_store=True,
            reasoning="User wants to add a movie to watchlist.",
        ),
        saved_memory_id=20,
        created_watchlist_item_id=30,
        created_notification_id=50,
        created_reminder_id=40,
        created_birthday_id=60,
        created_document_id=70,
    )

    assert response.saved_memory_id == 20
    assert response.created_watchlist_item_id == 30
    assert response.created_reminder_id == 40
    assert response.created_notification_id == 50
    assert response.created_birthday_id == 60
    assert response.created_document_id == 70
    assert response.created_task_id is None
    
def test_chat_response_supports_created_habit_id() -> None:
    response = ChatResponse(
        assistant_response="Your habit has been created.",
        conversation_id=1,
        user_message_id=2,
        assistant_message_id=3,
        discovery={
            "primary_intent": "create_habit",
            "memory_candidate": True,
            "memory_type": "habit",
            "importance_score": 7,
            "requires_action": True,
            "action_type": "create_habit",
            "should_store": True,
        },
        created_habit_id=25,
    )

    assert response.created_habit_id == 25
