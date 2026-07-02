from fastapi.testclient import TestClient

from backend.app.api.dependencies import get_chat_service
from backend.app.main import app
from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.services.chat import ChatConversationNotFoundError


class FakeChatService:
    def __init__(self) -> None:
        self.last_request = None
        self.last_current_datetime = None

    def handle_message(self, request: ChatRequest, current_datetime):
        self.last_request = request
        self.last_current_datetime = current_datetime

        return ChatResponse(
            assistant_response="You wanted to watch Fight Club this weekend.",
            conversation_id=1,
            user_message_id=10,
            assistant_message_id=11,
            discovery=DiscoveryResult(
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
                keywords=["movie", "watch"],
                sensitive_data_detected=False,
                sensitive_data_types=[],
                should_store=False,
                reasoning="User is asking about stored memory.",
            ),
            saved_memory_id=None,
            created_task_id=None,
            created_watchlist_item_id=None,
            created_notification_id=None,
            created_reminder_id=None,
            retrieval_results=[],
            retrieved_context="No relevant memories were found.",
        )


class FakeMissingConversationChatService:
    def handle_message(self, request: ChatRequest, current_datetime):
        raise ChatConversationNotFoundError("Conversation not found: 999")


def test_chat_endpoint_returns_chat_response() -> None:
    fake_service = FakeChatService()

    def override_get_chat_service():
        return fake_service

    app.dependency_overrides[get_chat_service] = override_get_chat_service

    try:
        client = TestClient(app)

        response = client.post(
            "/chat",
            json={
                "message": "What movie did I want to watch?",
                "user_id": 1,
            },
        )

        assert response.status_code == 200
        payload = response.json()

        assert payload["assistant_response"] == (
            "You wanted to watch Fight Club this weekend."
        )
        assert payload["conversation_id"] == 1
        assert payload["user_message_id"] == 10
        assert payload["assistant_message_id"] == 11
        assert payload["discovery"]["primary_intent"] == "ask_memory"
        assert payload["retrieved_context"] == "No relevant memories were found."

        assert fake_service.last_request.message == "What movie did I want to watch?"
        assert fake_service.last_request.user_id == 1
        assert fake_service.last_current_datetime is not None
    finally:
        app.dependency_overrides.clear()


def test_chat_endpoint_rejects_empty_message() -> None:
    client = TestClient(app)

    response = client.post(
        "/chat",
        json={
            "message": "   ",
            "user_id": 1,
        },
    )

    assert response.status_code == 422


def test_chat_endpoint_returns_404_for_missing_conversation() -> None:
    def override_get_chat_service():
        return FakeMissingConversationChatService()

    app.dependency_overrides[get_chat_service] = override_get_chat_service

    try:
        client = TestClient(app)

        response = client.post(
            "/chat",
            json={
                "message": "Hello",
                "conversation_id": 999,
                "user_id": 1,
            },
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Conversation not found: 999"
    finally:
        app.dependency_overrides.clear()


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_cors_preflight_allows_frontend_origin() -> None:
    client = TestClient(app)

    response = client.options(
        "/emails/accounts",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert (
        response.headers["access-control-allow-origin"]
        == "http://localhost:3000"
    )
