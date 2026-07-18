from datetime import datetime, timedelta

import pytest

from backend.app.schemas.chat import ChatRequest
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.schemas.retrieval import RetrievalResult
from backend.app.services.chat import ChatConversationNotFoundError, ChatService
from backend.app.services.habit_chat_action import HabitChatActionResult
from backend.app.services.habit_chat_action import (
    HabitChatActionResult,
)
from backend.app.services.memory_extraction import MemoryExtractionService


class FakeConversation:
    def __init__(self, conversation_id: int, title: str | None = None) -> None:
        self.id = conversation_id
        self.title = title


class FakeMessage:
    def __init__(
        self,
        message_id: int,
        role: str,
        content: str,
        message_metadata: dict | None = None,
    ) -> None:
        self.id = message_id
        self.role = role
        self.content = content
        self.message_metadata = message_metadata


class FakeConversationService:
    def __init__(self) -> None:
        self.created_conversations = []
        self.saved_messages = []
        self.next_conversation_id = 1
        self.next_message_id = 10

    def create_conversation(self, title: str | None = None, user_id: int | None = None):
        conversation = FakeConversation(
            conversation_id=self.next_conversation_id,
            title=title,
        )
        self.next_conversation_id += 1
        self.created_conversations.append(
            {
                "title": title,
                "user_id": user_id,
            }
        )
        return conversation

    def get_conversation(self, conversation_id: int, user_id: int | None = None):
        return FakeConversation(conversation_id=conversation_id, title="Existing")

    def save_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        user_id: int | None = None,
        message_metadata: dict | None = None,
    ):
        message = FakeMessage(
            message_id=self.next_message_id,
            role=role,
            content=content,
            message_metadata=message_metadata,
        )
        self.next_message_id += 1
        self.saved_messages.append(
            {
                "conversation_id": conversation_id,
                "role": role,
                "content": content,
                "user_id": user_id,
                "message_metadata": message_metadata,
            }
        )
        return message

    def list_messages(
        self,
        conversation_id: int,
        user_id: int | None = None,
    ):
        return [
            FakeMessage(
                message_id=index,
                role=saved_message["role"],
                content=saved_message["content"],
                message_metadata=saved_message["message_metadata"],
            )
            for index, saved_message in enumerate(
                self.saved_messages,
                start=1,
            )
            if saved_message["conversation_id"] == conversation_id
        ]


class FakeDiscoveryService:
    def __init__(self, discovery: DiscoveryResult) -> None:
        self.discovery = discovery
        self.last_user_message = None
        self.last_current_datetime = None

    def discover(self, user_message: str, current_datetime: datetime) -> DiscoveryResult:
        self.last_user_message = user_message
        self.last_current_datetime = current_datetime
        return self.discovery


class FakeMemoryExtractionService:
    def extract(self, user_message, discovery_result, current_datetime):
        raise AssertionError("Memory extraction should not run")


class NoCallLLMProvider:
    def chat(self, request):
        raise AssertionError("LLM should not run for reminder clarification")


class FakeMemoryService:
    def save_memory(self, extraction, source_message_id, user_id):
        raise AssertionError("Memory save should not run")


class FakeRetrievalService:
    def search_hybrid(self, query):
        raise AssertionError("Retrieval should not run")


class FakeContextBuilder:
    def __init__(self) -> None:
        self.last_results = None

    def build_memory_context(self, results):
        self.last_results = results
        return "No relevant memories were found."


class FakeResponseGenerationService:
    def __init__(self) -> None:
        self.last_user_message = None
        self.last_retrieved_context = None
        self.last_current_datetime = None

    def generate_response(self, user_message, retrieved_context, current_datetime):
        self.last_user_message = user_message
        self.last_retrieved_context = retrieved_context
        self.last_current_datetime = current_datetime
        return "Hello. How can I help?"


def make_greeting_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="greeting",
        memory_candidate=False,
        memory_type=None,
        importance_score=0,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=False,
        action_type=None,
        entities=[],
        keywords=[],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=False,
        reasoning="Greeting only.",
    )


def build_chat_service(discovery: DiscoveryResult):
    conversation_service = FakeConversationService()
    discovery_service = FakeDiscoveryService(discovery=discovery)
    context_builder = FakeContextBuilder()
    response_generation_service = FakeResponseGenerationService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=discovery_service,
        memory_extraction_service=FakeMemoryExtractionService(),
        memory_service=FakeMemoryService(),
        retrieval_service=FakeRetrievalService(),
        context_builder=context_builder,
        response_generation_service=response_generation_service,
    )

    return {
        "service": service,
        "conversation_service": conversation_service,
        "discovery_service": discovery_service,
        "context_builder": context_builder,
        "response_generation_service": response_generation_service,
    }


def test_chat_service_handles_basic_greeting_flow() -> None:
    current_datetime = datetime(2026, 6, 12, 10, 0, 0)
    parts = build_chat_service(discovery=make_greeting_discovery())

    response = parts["service"].handle_message(
        request=ChatRequest(message="Hello", user_id=1),
        current_datetime=current_datetime,
    )

    assert response.assistant_response == "Hello. How can I help?"
    assert response.conversation_id == 1
    assert response.user_message_id == 10
    assert response.assistant_message_id == 11
    assert response.saved_memory_id is None
    assert response.created_task_id is None
    assert response.created_watchlist_item_id is None
    assert response.created_reminder_id is None
    assert response.created_notification_id is None
    assert response.created_habit_id is None
    assert response.created_birthday_id is None
    assert response.retrieval_results == []
    assert response.retrieved_context == "No relevant memories were found."

    assert parts["conversation_service"].created_conversations == [
        {
            "title": "Hello",
            "user_id": 1,
        }
    ]

    assert parts["conversation_service"].saved_messages[0] == {
        "conversation_id": 1,
        "role": "user",
        "content": "Hello",
        "user_id": 1,
        "message_metadata": None,
    }

    assert parts["conversation_service"].saved_messages[1]["role"] == "assistant"
    assert parts["conversation_service"].saved_messages[1]["content"] == (
        "Hello. How can I help?"
    )
    assert parts["conversation_service"].saved_messages[1]["message_metadata"] == {
        "primary_intent": "greeting",
        "saved_memory_id": None,
        "created_task_id": None,
        "created_watchlist_item_id": None,
        "created_reminder_id": None,
        "created_notification_id": None,
        "created_habit_id": None,
        "created_birthday_id": None,
    }

    assert parts["discovery_service"].last_user_message == "Hello"
    assert parts["discovery_service"].last_current_datetime == current_datetime
    assert parts["context_builder"].last_results == []
    assert parts["response_generation_service"].last_user_message == "Hello"
    assert parts["response_generation_service"].last_retrieved_context == (
        "No relevant memories were found."
    )


class FakeMemory:
    def __init__(self, memory_id: int) -> None:
        self.id = memory_id


class FakeMemoryExtractionServiceWithResult:
    def __init__(self, extraction: MemoryExtractionResult) -> None:
        self.extraction = extraction
        self.last_user_message = None
        self.last_discovery_result = None
        self.last_current_datetime = None

    def extract(self, user_message, discovery_result, current_datetime):
        self.last_user_message = user_message
        self.last_discovery_result = discovery_result
        self.last_current_datetime = current_datetime
        return self.extraction


class FakeMemoryServiceWithSave:
    def __init__(self) -> None:
        self.last_extraction = None
        self.last_source_message_id = None
        self.last_user_id = None

    def save_memory(self, extraction, source_message_id, user_id):
        self.last_extraction = extraction
        self.last_source_message_id = source_message_id
        self.last_user_id = user_id
        return FakeMemory(memory_id=20)


class FakeMemoryIndexingService:
    def __init__(self) -> None:
        self.last_memory = None

    def index_memory(self, memory):
        self.last_memory = memory


def make_preference_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="preference_update",
        memory_candidate=True,
        memory_type="preference",
        importance_score=5,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=False,
        action_type=None,
        entities=[],
        keywords=["short", "answers"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User shared a useful preference.",
    )


def make_preference_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="I prefer short answers.",
        summary="User prefers short answers.",
        intent="preference_update",
        memory_type="preference",
        importance_score=5,
        confidence_score=0.9,
        entities=[],
        keywords=["short", "answers"],
        metadata={"preference_category": "communication_style"},
    )


def test_chat_service_saves_and_indexes_memory_when_discovery_allows_storage() -> None:
    current_datetime = datetime(2026, 6, 12, 10, 0, 0)

    conversation_service = FakeConversationService()
    discovery_service = FakeDiscoveryService(discovery=make_preference_discovery())
    extraction_service = FakeMemoryExtractionServiceWithResult(
        extraction=make_preference_extraction()
    )
    memory_service = FakeMemoryServiceWithSave()
    memory_indexing_service = FakeMemoryIndexingService()
    context_builder = FakeContextBuilder()
    response_generation_service = FakeResponseGenerationService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=discovery_service,
        memory_extraction_service=extraction_service,
        memory_service=memory_service,
        retrieval_service=FakeRetrievalService(),
        context_builder=context_builder,
        response_generation_service=response_generation_service,
        memory_indexing_service=memory_indexing_service,
    )

    response = service.handle_message(
        request=ChatRequest(message="I prefer short answers.", user_id=1),
        current_datetime=current_datetime,
    )

    assert response.saved_memory_id == 20
    assert response.created_task_id is None
    assert response.created_watchlist_item_id is None
    assert response.created_reminder_id is None
    assert response.created_notification_id is None

    assert extraction_service.last_user_message == "I prefer short answers."
    assert extraction_service.last_discovery_result.primary_intent == "preference_update"
    assert extraction_service.last_current_datetime == current_datetime

    assert memory_service.last_extraction.summary == "User prefers short answers."
    assert memory_service.last_source_message_id == 10
    assert memory_service.last_user_id == 1

    assert memory_indexing_service.last_memory.id == 20

    assistant_metadata = conversation_service.saved_messages[1]["message_metadata"]
    assert assistant_metadata["saved_memory_id"] == 20
    assert assistant_metadata["primary_intent"] == "preference_update"
    assert assistant_metadata["created_reminder_id"] is None
    assert assistant_metadata["created_notification_id"] is None


class FakeTask:
    def __init__(self, task_id: int) -> None:
        self.id = task_id


class FakeTaskService:
    def __init__(self) -> None:
        self.last_title = None
        self.last_description = None
        self.last_priority = None
        self.last_due_date = None
        self.last_source_message_id = None
        self.last_source_memory_id = None
        self.last_task_metadata = None
        self.last_user_id = None

    def create_task(
        self,
        title,
        description=None,
        priority="medium",
        due_date=None,
        category=None,
        source_message_id=None,
        source_memory_id=None,
        task_metadata=None,
        user_id=None,
    ):
        self.last_title = title
        self.last_description = description
        self.last_priority = priority
        self.last_due_date = due_date
        self.last_source_message_id = source_message_id
        self.last_source_memory_id = source_memory_id
        self.last_task_metadata = task_metadata
        self.last_user_id = user_id
        return FakeTask(task_id=30)


def make_task_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_task",
        memory_candidate=True,
        memory_type="task",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_task",
        entities=["assignment", "tomorrow"],
        keywords=["assignment", "submit", "task"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to create a task.",
    )


def make_task_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="I have to submit my assignment tomorrow.",
        summary="User needs to submit an assignment tomorrow.",
        intent="create_task",
        memory_type="task",
        importance_score=8,
        confidence_score=0.9,
        entities=[],
        keywords=["assignment", "submit", "task"],
        metadata={
            "title": "Submit assignment",
            "due_text": "tomorrow",
            "priority_hint": "high",
        },
    )


def test_chat_service_creates_task_when_discovery_intent_is_create_task() -> None:
    current_datetime = datetime(2026, 6, 12, 10, 0, 0)

    conversation_service = FakeConversationService()
    discovery_service = FakeDiscoveryService(discovery=make_task_discovery())
    extraction_service = FakeMemoryExtractionServiceWithResult(
        extraction=make_task_extraction()
    )
    memory_service = FakeMemoryServiceWithSave()
    memory_indexing_service = FakeMemoryIndexingService()
    task_service = FakeTaskService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=discovery_service,
        memory_extraction_service=extraction_service,
        memory_service=memory_service,
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        task_service=task_service,
        memory_indexing_service=memory_indexing_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="I have to submit my assignment tomorrow.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.saved_memory_id == 20
    assert response.created_task_id == 30
    assert response.assistant_response == "Task added."
    assert response.created_watchlist_item_id is None
    assert response.created_reminder_id is None
    assert response.created_notification_id is None

    assert task_service.last_title == "Submit assignment"
    assert task_service.last_description == "User needs to submit an assignment tomorrow."
    assert task_service.last_priority == "high"
    assert task_service.last_due_date is None
    assert task_service.last_source_message_id == 10
    assert task_service.last_source_memory_id == 20
    assert task_service.last_task_metadata == {
        "title": "Submit assignment",
        "due_text": "tomorrow",
        "priority_hint": "high",
    }
    assert task_service.last_user_id == 1

    assistant_metadata = conversation_service.saved_messages[1]["message_metadata"]
    assert assistant_metadata["created_task_id"] == 30
    assert assistant_metadata["saved_memory_id"] == 20
    assert assistant_metadata["created_reminder_id"] is None
    assert assistant_metadata["created_notification_id"] is None


def test_chat_service_shortens_command_style_task_title() -> None:
    extraction = make_task_extraction().model_copy(
        update={
            "summary": (
                "User wants to create a task to submit the assessment "
                "tomorrow at 12 pm."
            ),
            "metadata": {
                "title": (
                    "create a task to submit the assessment tomorrow "
                    "at 12 pm"
                ),
                "due_text": "tomorrow at 12 pm",
                "priority_hint": "medium",
            },
        }
    )
    task_service = FakeTaskService()
    service = ChatService(
        conversation_service=FakeConversationService(),
        discovery_service=FakeDiscoveryService(
            discovery=make_task_discovery()
        ),
        memory_extraction_service=FakeMemoryExtractionServiceWithResult(
            extraction=extraction
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        task_service=task_service,
    )

    service.handle_message(
        request=ChatRequest(
            message=(
                "create a task to submit the assessment tomorrow at "
                "12 pm"
            ),
            user_id=1,
        ),
        current_datetime=datetime(2026, 7, 18, 10, 0, 0),
    )

    assert task_service.last_title == "Submit the assessment"


def test_chat_service_passes_extracted_task_due_date() -> None:
    due_date = datetime(2026, 7, 20, 23, 59, 0)
    extraction = make_task_extraction().model_copy(
        update={
            "metadata": {
                "title": "Complete the project",
                "due_text": "20th july",
                "due_date": due_date.isoformat(),
                "priority_hint": "medium",
            }
        }
    )
    task_service = FakeTaskService()
    service = ChatService(
        conversation_service=FakeConversationService(),
        discovery_service=FakeDiscoveryService(
            discovery=make_task_discovery()
        ),
        memory_extraction_service=FakeMemoryExtractionServiceWithResult(
            extraction=extraction
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        task_service=task_service,
    )

    service.handle_message(
        request=ChatRequest(
            message="Complete the project by 20th July.",
            user_id=1,
        ),
        current_datetime=datetime(2026, 7, 18, 10, 0, 0),
    )

    assert task_service.last_due_date == due_date


class FakeWatchlistItem:
    def __init__(self, item_id: int) -> None:
        self.id = item_id


class FakeWatchlistService:
    def __init__(self) -> None:
        self.last_title = None
        self.last_item_type = None
        self.last_source_message_id = None
        self.last_source_memory_id = None
        self.last_watchlist_metadata = None
        self.last_user_id = None

    def create_item(
        self,
        title,
        item_type="other",
        planned_for=None,
        source_message_id=None,
        source_memory_id=None,
        watchlist_metadata=None,
        user_id=None,
    ):
        self.last_title = title
        self.last_item_type = item_type
        self.last_source_message_id = source_message_id
        self.last_source_memory_id = source_memory_id
        self.last_watchlist_metadata = watchlist_metadata
        self.last_user_id = user_id
        return FakeWatchlistItem(item_id=40)


def make_watchlist_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_watchlist_item",
        memory_candidate=True,
        memory_type="watchlist",
        importance_score=5,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_watchlist_item",
        entities=["Fight Club", "this weekend"],
        keywords=["movie", "fight", "club", "watch"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to add a movie to watchlist.",
    )


def make_watchlist_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="I want to watch Fight Club this weekend.",
        summary="User wants to watch Fight Club this weekend.",
        intent="create_watchlist_item",
        memory_type="watchlist",
        importance_score=5,
        confidence_score=0.95,
        entities=[
            {
                "text": "Fight Club",
                "type": "movie",
                "normalized_value": "fight club",
            },
            {
                "text": "this weekend",
                "type": "date",
                "normalized_value": None,
            },
        ],
        keywords=["movie", "fight", "club", "watch"],
        metadata={
            "item_type": "movie",
            "planned_for_text": "this weekend",
        },
    )


def test_chat_service_creates_watchlist_item_when_discovery_intent_is_create_watchlist_item() -> None:
    current_datetime = datetime(2026, 6, 12, 10, 0, 0)

    conversation_service = FakeConversationService()
    discovery_service = FakeDiscoveryService(discovery=make_watchlist_discovery())
    extraction_service = FakeMemoryExtractionServiceWithResult(
        extraction=make_watchlist_extraction()
    )
    memory_service = FakeMemoryServiceWithSave()
    memory_indexing_service = FakeMemoryIndexingService()
    watchlist_service = FakeWatchlistService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=discovery_service,
        memory_extraction_service=extraction_service,
        memory_service=memory_service,
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        watchlist_service=watchlist_service,
        memory_indexing_service=memory_indexing_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="I want to watch Fight Club this weekend.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.saved_memory_id == 20
    assert response.created_task_id is None
    assert response.created_watchlist_item_id == 40
    assert response.assistant_response == "Saved to your watchlist."
    assert response.created_reminder_id is None
    assert response.created_notification_id is None

    assert watchlist_service.last_title == "Fight Club"
    assert watchlist_service.last_item_type == "movie"
    assert watchlist_service.last_source_message_id == 10
    assert watchlist_service.last_source_memory_id == 20
    assert watchlist_service.last_watchlist_metadata == {
        "item_type": "movie",
        "planned_for_text": "this weekend",
    }
    assert watchlist_service.last_user_id == 1

    assistant_metadata = conversation_service.saved_messages[1]["message_metadata"]
    assert assistant_metadata["created_watchlist_item_id"] == 40
    assert assistant_metadata["saved_memory_id"] == 20
    assert assistant_metadata["created_reminder_id"] is None
    assert assistant_metadata["created_notification_id"] is None


class FakeReminder:
    def __init__(
        self,
        reminder_id: int,
        title: str,
        due_at: datetime,
        priority: str,
    ) -> None:
        self.id = reminder_id
        self.title = title
        self.due_at = due_at
        self.priority = priority


class FakeReminderService:
    def __init__(self) -> None:
        self.last_title = None
        self.last_note = None
        self.last_due_at = None
        self.last_priority = None
        self.last_source_message_id = None
        self.last_source_memory_id = None
        self.last_reminder_metadata = None
        self.last_user_id = None

    def create_reminder(
        self,
        title,
        due_at,
        note=None,
        priority="medium",
        source_message_id=None,
        source_memory_id=None,
        reminder_metadata=None,
        user_id=None,
    ):
        self.last_title = title
        self.last_note = note
        self.last_due_at = due_at
        self.last_priority = priority
        self.last_source_message_id = source_message_id
        self.last_source_memory_id = source_memory_id
        self.last_reminder_metadata = reminder_metadata
        self.last_user_id = user_id
        return FakeReminder(
            reminder_id=50,
            title=title,
            due_at=due_at,
            priority=priority,
        )


class FakeNotification:
    def __init__(self, notification_id: int) -> None:
        self.id = notification_id


class FakeNotificationService:
    def __init__(self) -> None:
        self.last_title = None
        self.last_message = None
        self.last_notification_type = None
        self.last_notification_channel = None
        self.last_priority = None
        self.last_scheduled_for = None
        self.last_expires_at = None
        self.last_source_message_id = None
        self.last_source_reminder_id = None
        self.last_source_memory_id = None
        self.last_notification_metadata = None
        self.last_user_id = None

    def create_notification(
        self,
        title,
        message,
        notification_type,
        notification_channel="in_app",
        priority="medium",
        scheduled_for=None,
        expires_at=None,
        recipient=None,
        source_message_id=None,
        source_reminder_id=None,
        source_task_id=None,
        source_habit_id=None,
        source_birthday_id=None,
        source_memory_id=None,
        notification_metadata=None,
        user_id=None,
    ):
        self.last_title = title
        self.last_message = message
        self.last_notification_type = notification_type
        self.last_notification_channel = notification_channel
        self.last_priority = priority
        self.last_scheduled_for = scheduled_for
        self.last_expires_at = expires_at
        self.last_source_message_id = source_message_id
        self.last_source_reminder_id = source_reminder_id
        self.last_source_memory_id = source_memory_id
        self.last_notification_metadata = notification_metadata
        self.last_user_id = user_id
        return FakeNotification(notification_id=60)


def make_reminder_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_reminder",
        memory_candidate=True,
        memory_type="reminder",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_reminder",
        entities=["Fight Club", "tomorrow evening"],
        keywords=["reminder", "fight", "club", "watch"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants a reminder.",
    )


def make_reminder_extraction(current_datetime: datetime) -> MemoryExtractionResult:
    due_at = current_datetime + timedelta(days=1)
    due_at = due_at.replace(hour=18, minute=0, second=0, microsecond=0)

    return MemoryExtractionResult(
        raw_input="Remind me to watch Fight Club tomorrow evening.",
        summary="User wants a reminder to watch Fight Club tomorrow evening.",
        intent="create_reminder",
        memory_type="reminder",
        importance_score=8,
        confidence_score=0.95,
        entities=[],
        keywords=["reminder", "fight club", "watch"],
        metadata={
            "title": "Watch Fight Club",
            "due_text": "tomorrow evening",
            "due_at": due_at.isoformat(),
            "priority_hint": "medium",
        },
    )


def test_chat_service_creates_reminder_and_notification_when_discovery_intent_is_create_reminder() -> None:
    current_datetime = datetime(2026, 6, 17, 10, 0, 0)

    conversation_service = FakeConversationService()
    discovery_service = FakeDiscoveryService(discovery=make_reminder_discovery())
    extraction_service = FakeMemoryExtractionServiceWithResult(
        extraction=make_reminder_extraction(current_datetime=current_datetime)
    )
    memory_service = FakeMemoryServiceWithSave()
    memory_indexing_service = FakeMemoryIndexingService()
    reminder_service = FakeReminderService()
    notification_service = FakeNotificationService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=discovery_service,
        memory_extraction_service=extraction_service,
        memory_service=memory_service,
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        reminder_service=reminder_service,
        notification_service=notification_service,
        memory_indexing_service=memory_indexing_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Remind me to watch Fight Club tomorrow evening.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    expected_due_at = datetime(2026, 6, 18, 18, 0, 0)

    assert response.saved_memory_id == 20
    assert response.created_task_id is None
    assert response.created_watchlist_item_id is None
    assert response.created_reminder_id == 50
    assert response.created_notification_id == 60
    assert response.assistant_response == "Reminder scheduled."

    assert reminder_service.last_title == "Watch Fight Club"
    assert reminder_service.last_note == (
        "User wants a reminder to watch Fight Club tomorrow evening."
    )
    assert reminder_service.last_due_at == expected_due_at
    assert reminder_service.last_priority == "medium"
    assert reminder_service.last_source_message_id == 10
    assert reminder_service.last_source_memory_id == 20
    assert reminder_service.last_reminder_metadata == {
        "title": "Watch Fight Club",
        "due_text": "tomorrow evening",
        "due_at": expected_due_at.isoformat(),
        "priority_hint": "medium",
    }
    assert reminder_service.last_user_id == 1

    assert notification_service.last_title == "Watch Fight Club"
    assert notification_service.last_message == (
        "User wants a reminder to watch Fight Club tomorrow evening."
    )
    assert notification_service.last_notification_type == "reminder"
    assert notification_service.last_notification_channel == "in_app"
    assert notification_service.last_priority == "medium"
    assert notification_service.last_scheduled_for == expected_due_at
    assert notification_service.last_expires_at == expected_due_at + timedelta(days=1)
    assert notification_service.last_source_message_id == 10
    assert notification_service.last_source_reminder_id == 50
    assert notification_service.last_source_memory_id == 20
    assert notification_service.last_notification_metadata == {
        "source": "chat_reminder",
        "reminder_due_at": expected_due_at.isoformat(),
    }
    assert notification_service.last_user_id == 1

    assistant_metadata = conversation_service.saved_messages[1]["message_metadata"]
    assert assistant_metadata["created_reminder_id"] == 50
    assert assistant_metadata["created_notification_id"] == 60
    assert assistant_metadata["saved_memory_id"] == 20


def test_chat_service_asks_when_reminder_has_no_schedule() -> None:
    extraction = make_reminder_extraction(
        current_datetime=datetime(2026, 6, 17, 10, 0, 0)
    ).model_copy(
        update={
            "metadata": {
                "title": "Watch Fight Club",
                "priority_hint": "medium",
                "reminder_creation_ready": False,
                "missing_fields": ["date", "time"],
                "clarification_question": (
                    "What date and time should I remind you?"
                ),
            }
        }
    )
    service = ChatService(
        conversation_service=FakeConversationService(),
        discovery_service=FakeDiscoveryService(
            discovery=make_reminder_discovery()
        ),
        memory_extraction_service=FakeMemoryExtractionServiceWithResult(
            extraction=extraction
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        reminder_service=FakeReminderService(),
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Remind me to watch Fight Club.",
            user_id=1,
        ),
        current_datetime=datetime(2026, 6, 17, 10, 0, 0),
    )

    assert response.assistant_response == (
        "What date and time should I remind you?"
    )
    assert response.created_reminder_id is None
    assert response.created_notification_id is None


def test_chat_service_completes_pending_reminder_from_follow_up() -> None:
    current_datetime = datetime(2026, 7, 18, 10, 0, 0)
    conversation_service = FakeConversationService()
    reminder_service = FakeReminderService()
    notification_service = FakeNotificationService()
    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_reminder_discovery()
        ),
        memory_extraction_service=MemoryExtractionService(
            llm_provider=NoCallLLMProvider()
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FailingResponseGenerationService(),
        reminder_service=reminder_service,
        notification_service=notification_service,
    )

    clarification = service.handle_message(
        request=ChatRequest(
            message="Remind me to watch the FIFA finals.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert clarification.assistant_response == (
        "What date and time should I remind you?"
    )
    assert clarification.saved_memory_id is None
    pending_metadata = conversation_service.saved_messages[1][
        "message_metadata"
    ]["pending_reminder"]
    assert pending_metadata["title"] == "Watch the FIFA finals"
    assert pending_metadata["missing_fields"] == ["date", "time"]

    completed = service.handle_message(
        request=ChatRequest(
            message="Tomorrow at 8 PM.",
            conversation_id=clarification.conversation_id,
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert completed.assistant_response == "Reminder scheduled."
    assert completed.created_reminder_id == 50
    assert completed.created_notification_id == 60
    assert reminder_service.last_title == "Watch the FIFA finals"
    assert reminder_service.last_due_at == datetime(2026, 7, 19, 20, 0)
    completed_metadata = conversation_service.saved_messages[-1][
        "message_metadata"
    ]
    assert "pending_reminder" not in completed_metadata


class FakeRetrievalServiceWithResults:
    def __init__(self, results: list[RetrievalResult]) -> None:
        self.results = results
        self.last_query = None

    def search_hybrid(self, query):
        self.last_query = query
        return self.results


class FakeContextBuilderWithResult:
    def __init__(self, context: str) -> None:
        self.context = context
        self.last_results = None

    def build_memory_context(self, results):
        self.last_results = results
        return self.context


class FakeResponseGenerationServiceWithAnswer:
    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.last_user_message = None
        self.last_retrieved_context = None
        self.last_current_datetime = None

    def generate_response(self, user_message, retrieved_context, current_datetime):
        self.last_user_message = user_message
        self.last_retrieved_context = retrieved_context
        self.last_current_datetime = current_datetime
        return self.answer


def make_ask_memory_discovery() -> DiscoveryResult:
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
        keywords=["movie", "watch"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=False,
        reasoning="User is asking about stored memory.",
    )


def test_chat_service_retrieves_context_and_generates_memory_based_response() -> None:
    current_datetime = datetime(2026, 6, 12, 10, 0, 0)

    retrieval_results = [
        RetrievalResult(
            memory_id=20,
            summary="User wants to watch Fight Club this weekend.",
            memory_type="watchlist",
            score=8.5,
            sources=["keyword", "vector"],
            matched_terms=["movie", "watch"],
        )
    ]

    retrieval_service = FakeRetrievalServiceWithResults(results=retrieval_results)
    context_builder = FakeContextBuilderWithResult(
        context=(
            "Relevant memories:\n"
            "1. [watchlist] User wants to watch Fight Club this weekend."
        )
    )
    response_generation_service = FakeResponseGenerationServiceWithAnswer(
        answer="You wanted to watch Fight Club this weekend."
    )

    service = ChatService(
        conversation_service=FakeConversationService(),
        discovery_service=FakeDiscoveryService(discovery=make_ask_memory_discovery()),
        memory_extraction_service=FakeMemoryExtractionService(),
        memory_service=FakeMemoryService(),
        retrieval_service=retrieval_service,
        context_builder=context_builder,
        response_generation_service=response_generation_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="What movie did I want to watch?",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert retrieval_service.last_query.query == "What movie did I want to watch?"
    assert retrieval_service.last_query.user_id == 1
    assert retrieval_service.last_query.limit == 5

    assert context_builder.last_results == retrieval_results
    assert response_generation_service.last_retrieved_context == (
        "Relevant memories:\n"
        "1. [watchlist] User wants to watch Fight Club this weekend."
    )

    assert response.assistant_response == "You wanted to watch Fight Club this weekend."
    assert response.retrieval_results == retrieval_results
    assert response.retrieved_context == (
        "Relevant memories:\n"
        "1. [watchlist] User wants to watch Fight Club this weekend."
    )
    assert response.saved_memory_id is None
    assert response.created_task_id is None
    assert response.created_watchlist_item_id is None
    assert response.created_reminder_id is None
    assert response.created_notification_id is None


class FakeConversationServiceMissingConversation(FakeConversationService):
    def get_conversation(self, conversation_id: int, user_id: int | None = None):
        return None


def test_chat_service_rejects_missing_existing_conversation() -> None:
    service = ChatService(
        conversation_service=FakeConversationServiceMissingConversation(),
        discovery_service=FakeDiscoveryService(discovery=make_greeting_discovery()),
        memory_extraction_service=FakeMemoryExtractionService(),
        memory_service=FakeMemoryService(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=FakeResponseGenerationService(),
    )

    with pytest.raises(
        ChatConversationNotFoundError,
        match="Conversation not found: 999",
    ):
        service.handle_message(
            request=ChatRequest(
                message="Hello",
                conversation_id=999,
                user_id=1,
            ),
            current_datetime=datetime(2026, 6, 12, 10, 0, 0),
        )


class FakeHabitChatActionService:
    def __init__(
        self,
        result: HabitChatActionResult,
    ) -> None:
        self.result = result
        self.calls: list[dict] = []

    def create_from_extraction(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


class FailingResponseGenerationService:
    def generate_response(self, **kwargs):
        raise AssertionError(
            "Response generation should not run after a completed action"
        )


def make_habit_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_habit",
        memory_candidate=True,
        memory_type="habit",
        importance_score=7,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_habit",
        entities=["Exercise", "three times per week"],
        keywords=["exercise", "habit", "weekly"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to create a habit.",
    )


def make_habit_extraction(
    *,
    creation_ready: bool = True,
) -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Exercise three times every week at 7 AM.",
        summary="User wants to exercise three times every week.",
        intent="create_habit",
        memory_type="habit",
        importance_score=7,
        confidence_score=0.95,
        entities=[],
        keywords=["exercise", "habit", "weekly"],
        metadata={
            "title": "Exercise",
            "frequency": "weekly",
            "schedule_mode": "flexible",
            "target_count": 3,
            "days_of_week": [],
            "reminder_times": ["07:00:00"],
            "habit_creation_ready": creation_ready,
            "clarification_question": (
                None
                if creation_ready
                else "How many times per week?"
            ),
        },
    )


def test_chat_service_creates_habit_with_deterministic_response() -> None:
    current_datetime = datetime(2026, 6, 24, 10, 0, 0)
    conversation_service = FakeConversationService()
    habit_action_service = FakeHabitChatActionService(
        result=HabitChatActionResult(
            created_habit_id=70,
        )
    )

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_habit_discovery()
        ),
        memory_extraction_service=(
            FakeMemoryExtractionServiceWithResult(
                extraction=make_habit_extraction()
            )
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        habit_chat_action_service=habit_action_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Exercise three times every week at 7 AM.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.created_habit_id == 70
    assert response.saved_memory_id == 20
    assert response.assistant_response == "Habit added and ready to track."

    assert len(habit_action_service.calls) == 1
    call = habit_action_service.calls[0]

    assert call["source_message_id"] == 10
    assert call["source_memory_id"] == 20
    assert call["user_id"] == 1
    assert call["extraction"].memory_type == "habit"

    assistant_metadata = (
        conversation_service.saved_messages[1][
            "message_metadata"
        ]
    )

    assert assistant_metadata["created_habit_id"] == 70
    assert assistant_metadata["saved_memory_id"] == 20


def test_chat_service_returns_habit_clarification_without_llm() -> None:
    current_datetime = datetime(2026, 6, 24, 10, 0, 0)
    conversation_service = FakeConversationService()
    clarification = "How many times per week?"
    habit_action_service = FakeHabitChatActionService(
        result=HabitChatActionResult(
            clarification_question=clarification,
        )
    )

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_habit_discovery()
        ),
        memory_extraction_service=(
            FakeMemoryExtractionServiceWithResult(
                extraction=make_habit_extraction(
                    creation_ready=False
                )
            )
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        habit_chat_action_service=habit_action_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Make exercise a weekly habit.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.created_habit_id is None
    assert response.assistant_response == clarification

    assistant_metadata = (
        conversation_service.saved_messages[1][
            "message_metadata"
        ]
    )

    assert assistant_metadata["created_habit_id"] is None


class FakeBirthday:
    def __init__(self, birthday_id: int) -> None:
        self.id = birthday_id


class FakeBirthdayService:
    def __init__(self) -> None:
        self.last_kwargs = None

    def create_birthday(self, **kwargs):
        self.last_kwargs = kwargs
        return FakeBirthday(birthday_id=80)


def make_birthday_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="create_birthday",
        memory_candidate=True,
        memory_type="birthday",
        importance_score=9,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="create_birthday",
        entities=["Anika", "July 12"],
        keywords=["birthday"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to save a birthday.",
    )


def make_birthday_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Remember Anika's birthday is July 12.",
        summary="Anika's birthday is July 12.",
        intent="create_birthday",
        memory_type="birthday",
        importance_score=9,
        confidence_score=0.95,
        entities=[],
        keywords=["birthday", "anika"],
        metadata={
            "name": "Anika",
            "birth_month": 7,
            "birth_day": 12,
            "relationship": "friend",
            "timezone": "Asia/Kolkata",
            "reminder_days_before": [7, 1, 0],
            "reminder_time": "09:00:00",
            "leap_day_policy": "february_28",
        },
    )


def test_chat_service_creates_birthday_with_deterministic_response() -> None:
    current_datetime = datetime(2026, 7, 3, 10, 0, 0)
    conversation_service = FakeConversationService()
    birthday_service = FakeBirthdayService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_birthday_discovery()
        ),
        memory_extraction_service=(
            FakeMemoryExtractionServiceWithResult(
                extraction=make_birthday_extraction()
            )
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        birthday_service=birthday_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Remember Anika's birthday is July 12.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.saved_memory_id == 20
    assert response.created_birthday_id == 80
    assert response.assistant_response == "Birthday saved."

    assert birthday_service.last_kwargs["name"] == "Anika"
    assert birthday_service.last_kwargs["birth_month"] == 7
    assert birthday_service.last_kwargs["birth_day"] == 12
    assert birthday_service.last_kwargs["relationship"] == "friend"
    assert birthday_service.last_kwargs["timezone"] == "Asia/Kolkata"
    assert birthday_service.last_kwargs["source_message_id"] == 10
    assert birthday_service.last_kwargs["source_memory_id"] == 20
    assert birthday_service.last_kwargs["user_id"] == 1

    assistant_metadata = (
        conversation_service.saved_messages[1][
            "message_metadata"
        ]
    )

    assert assistant_metadata["created_birthday_id"] == 80
    assert assistant_metadata["saved_memory_id"] == 20


class FakeDocument:
    def __init__(self, document_id: int) -> None:
        self.id = document_id
        self.title = "Rahul Aadhaar Card"
        self.document_type = "identity"
        self.file_name = "rahul-aadhaar.pdf"
        self.file_path = "storage/documents/rahul-aadhaar.pdf"
        self.mime_type = "application/pdf"


class FakeDocumentService:
    def __init__(self) -> None:
        self.last_kwargs = None
        self.last_query = None
        self.last_user_id = None
        self.match = None
        self.documents = []
        self.last_list_query = None

    def create_document(self, **kwargs):
        self.last_kwargs = kwargs
        return FakeDocument(document_id=90)

    def find_best_match(self, *, query, user_id, **_kwargs):
        self.last_query = query
        self.last_user_id = user_id
        return self.match

    def list_documents(self, *, query, user_id):
        self.last_list_query = query
        self.last_user_id = user_id
        return self.documents


class FakeDocumentIndexingService:
    def __init__(self) -> None:
        self.last_document_id = None
        self.last_user_id = None

    def index_document(self, *, document_id, user_id):
        self.last_document_id = document_id
        self.last_user_id = user_id


class FakeDocumentRetrievalResult:
    def __init__(self) -> None:
        self.document = FakeDocument(document_id=90)
        self.score = 10.0
        self.sources = ["metadata", "vector"]
        self.matched_terms = ["aadhaar"]
        self.matched_chunk_ids = [900]
        self.matched_chunk_previews = ["Rahul Aadhaar identity document."]


class FakeDocumentRetrievalService:
    def __init__(self) -> None:
        self.last_query = None
        self.last_user_id = None

    def find_best_match(self, *, query, user_id):
        self.last_query = query
        self.last_user_id = user_id
        return FakeDocumentRetrievalResult()


def make_document_upload_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="document_upload",
        memory_candidate=True,
        memory_type="document",
        importance_score=8,
        requires_retrieval=False,
        retrieval_targets=[],
        requires_llm_response=True,
        requires_action=True,
        action_type="save_document",
        entities=["Rahul Aadhaar Card"],
        keywords=["document", "aadhaar"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=True,
        reasoning="User wants to save a document.",
    )


def make_document_question_discovery() -> DiscoveryResult:
    return DiscoveryResult(
        primary_intent="document_question",
        memory_candidate=False,
        memory_type=None,
        importance_score=7,
        requires_retrieval=True,
        retrieval_targets=["documents"],
        requires_llm_response=True,
        requires_action=True,
        action_type="search_documents",
        entities=["Rahul Aadhaar"],
        keywords=["document", "aadhaar"],
        sensitive_data_detected=False,
        sensitive_data_types=[],
        should_store=False,
        reasoning="User wants to retrieve a document.",
    )


def make_document_upload_extraction() -> MemoryExtractionResult:
    return MemoryExtractionResult(
        raw_input="Save this document as Rahul Aadhaar Card.",
        summary="User saved an identity document named Rahul Aadhaar Card.",
        intent="document_upload",
        memory_type="document",
        importance_score=8,
        confidence_score=0.9,
        entities=[],
        keywords=["document", "aadhaar", "identity"],
        metadata={
            "title": "Rahul Aadhaar Card",
            "document_type": "identity",
            "sensitivity": "restricted",
        },
    )


def test_chat_service_saves_document_from_chat_attachment() -> None:
    current_datetime = datetime(2026, 7, 5, 10, 0, 0)
    conversation_service = FakeConversationService()
    document_service = FakeDocumentService()
    document_indexing_service = FakeDocumentIndexingService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_document_upload_discovery()
        ),
        memory_extraction_service=(
            FakeMemoryExtractionServiceWithResult(
                extraction=make_document_upload_extraction()
            )
        ),
        memory_service=FakeMemoryServiceWithSave(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        document_service=document_service,
        document_indexing_service=document_indexing_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Save this document as Rahul Aadhaar Card.",
            user_id=1,
            document_attachment={
                "file_name": "rahul-aadhaar.pdf",
                "file_path": "storage/documents/rahul-aadhaar.pdf",
                "mime_type": "application/pdf",
                "file_size": 87100,
                "checksum": "checksum-document-1",
            },
        ),
        current_datetime=current_datetime,
    )

    assert response.saved_memory_id == 20
    assert response.created_document_id == 90
    assert response.assistant_response == (
        "Document saved and ready to retrieve."
    )

    assert document_service.last_kwargs["title"] == "Rahul Aadhaar Card"
    assert document_service.last_kwargs["document_type"] == "identity"
    assert document_service.last_kwargs["sensitivity"] == "restricted"
    assert document_service.last_kwargs["file_name"] == "rahul-aadhaar.pdf"
    assert document_service.last_kwargs["file_extension"] == "pdf"
    assert document_service.last_kwargs["source_message_id"] == 10
    assert document_service.last_kwargs["source_memory_id"] == 20
    assert document_service.last_kwargs["user_id"] == 1
    assert document_indexing_service.last_document_id == 90
    assert document_indexing_service.last_user_id == 1

    assistant_metadata = (
        conversation_service.saved_messages[1][
            "message_metadata"
        ]
    )

    assert assistant_metadata["created_document_id"] == 90
    assert assistant_metadata["saved_memory_id"] == 20


def test_chat_service_returns_document_for_document_question() -> None:
    current_datetime = datetime(2026, 7, 5, 10, 0, 0)
    conversation_service = FakeConversationService()
    retrieval_service = FakeDocumentRetrievalService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_document_question_discovery()
        ),
        memory_extraction_service=FakeMemoryExtractionService(),
        memory_service=FakeMemoryService(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        document_retrieval_service=retrieval_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Send me Rahul Aadhaar pdf.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.assistant_response == "Here is your document: Rahul Aadhaar Card."
    assert response.returned_document_id == 90
    assert response.returned_document_title == "Rahul Aadhaar Card"
    assert response.returned_document_file_name == "rahul-aadhaar.pdf"
    assert response.returned_document_sources == ["metadata", "vector"]
    assert retrieval_service.last_query == "Send me Rahul Aadhaar pdf."
    assert retrieval_service.last_user_id == 1

    assistant_metadata = (
        conversation_service.saved_messages[1][
            "message_metadata"
        ]
    )
    assert assistant_metadata["returned_document_id"] == 90


def test_chat_service_uses_fast_document_match_before_vector_retrieval() -> None:
    current_datetime = datetime(2026, 7, 5, 10, 0, 0)
    conversation_service = FakeConversationService()
    document_service = FakeDocumentService()
    document_service.match = FakeDocument(document_id=91)
    retrieval_service = FakeDocumentRetrievalService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_document_question_discovery()
        ),
        memory_extraction_service=FakeMemoryExtractionService(),
        memory_service=FakeMemoryService(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        document_service=document_service,
        document_retrieval_service=retrieval_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Send me my Tata Crucible certificate.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.returned_document_id == 91
    assert response.returned_document_sources == ["metadata"]
    assert document_service.last_query == "Send me my Tata Crucible certificate."
    assert document_service.last_user_id == 1
    assert retrieval_service.last_query is None


def test_chat_service_lists_documents_uploaded_this_month() -> None:
    current_datetime = datetime(2026, 7, 15, 10, 0, 0)
    conversation_service = FakeConversationService()
    document_service = FakeDocumentService()
    first_document = FakeDocument(document_id=91)
    first_document.title = "Tata Crucible Certificate"
    first_document.document_type = "certificate"
    second_document = FakeDocument(document_id=92)
    second_document.title = "Qualcomm AI Upskilling Certificate"
    second_document.document_type = "certificate"
    document_service.documents = [first_document, second_document]
    retrieval_service = FakeDocumentRetrievalService()

    service = ChatService(
        conversation_service=conversation_service,
        discovery_service=FakeDiscoveryService(
            discovery=make_document_question_discovery()
        ),
        memory_extraction_service=FakeMemoryExtractionService(),
        memory_service=FakeMemoryService(),
        retrieval_service=FakeRetrievalService(),
        context_builder=FakeContextBuilder(),
        response_generation_service=(
            FailingResponseGenerationService()
        ),
        document_service=document_service,
        document_retrieval_service=retrieval_service,
    )

    response = service.handle_message(
        request=ChatRequest(
            message="Send me the list of docs I uploaded this month.",
            user_id=1,
        ),
        current_datetime=current_datetime,
    )

    assert response.returned_document_id is None
    assert response.assistant_response == (
        "Documents uploaded this month:\n"
        "1. Tata Crucible Certificate (certificate)\n"
        "2. Qualcomm AI Upskilling Certificate (certificate)"
    )
    assert document_service.last_list_query.status == "active"
    assert document_service.last_list_query.limit == 20
    assert document_service.last_list_query.created_after.isoformat() == (
        "2026-07-01T00:00:00+00:00"
    )
    assert document_service.last_list_query.created_before.isoformat() == (
        "2026-08-01T00:00:00+00:00"
    )
    assert retrieval_service.last_query is None
