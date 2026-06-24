from datetime import UTC, datetime, timedelta
from typing import Any

from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.context_builder import ContextBuilder
from backend.app.services.conversation import ConversationService
from backend.app.services.discovery import DiscoveryService
from backend.app.services.habit_chat_action import (
    HabitChatActionService,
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
from backend.app.services.watchlist import WatchlistService


class ChatServiceError(Exception):
    pass


class ChatConversationNotFoundError(ChatServiceError):
    pass


class ChatService:
    def __init__(
        self,
        conversation_service: ConversationService,
        discovery_service: DiscoveryService,
        memory_extraction_service: MemoryExtractionService,
        memory_service: MemoryService,
        retrieval_service: RetrievalService,
        context_builder: ContextBuilder,
        response_generation_service: ResponseGenerationService,
        task_service: TaskService | None = None,
        watchlist_service: WatchlistService | None = None,
        reminder_service: ReminderService | None = None,
        notification_service: NotificationService | None = None,
        habit_chat_action_service: (
            HabitChatActionService | None
        ) = None,
        memory_indexing_service: MemoryIndexingService | None = None,
    ) -> None:
        self.conversation_service = conversation_service
        self.discovery_service = discovery_service
        self.memory_extraction_service = memory_extraction_service
        self.memory_service = memory_service
        self.retrieval_service = retrieval_service
        self.context_builder = context_builder
        self.response_generation_service = response_generation_service
        self.task_service = task_service
        self.watchlist_service = watchlist_service
        self.reminder_service = reminder_service
        self.notification_service = notification_service
        self.habit_chat_action_service = habit_chat_action_service
        self.memory_indexing_service = memory_indexing_service

    def handle_message(
        self,
        request: ChatRequest,
        current_datetime: datetime,
    ) -> ChatResponse:
        conversation = self._get_or_create_conversation(
            request=request
        )

        user_message = self.conversation_service.save_message(
            conversation_id=conversation.id,
            role="user",
            content=request.message,
            user_id=request.user_id,
        )

        discovery = self.discovery_service.discover(
            user_message=request.message,
            current_datetime=current_datetime,
        )

        extraction = self._extract_memory_if_needed(
            user_message=request.message,
            discovery=discovery,
            current_datetime=current_datetime,
        )

        saved_memory_id = self._save_and_index_memory_if_needed(
            extraction=extraction,
            source_message_id=user_message.id,
            user_id=request.user_id,
        )

        created_task_id = self._create_task_if_needed(
            discovery=discovery,
            extraction=extraction,
            source_message_id=user_message.id,
            source_memory_id=saved_memory_id,
            user_id=request.user_id,
        )

        created_watchlist_item_id = (
            self._create_watchlist_item_if_needed(
                discovery=discovery,
                extraction=extraction,
                source_message_id=user_message.id,
                source_memory_id=saved_memory_id,
                user_id=request.user_id,
            )
        )

        created_reminder_id, created_notification_id = (
            self._create_reminder_and_notification_if_needed(
                discovery=discovery,
                extraction=extraction,
                source_message_id=user_message.id,
                source_memory_id=saved_memory_id,
                user_id=request.user_id,
            )
        )

        created_habit_id, habit_clarification_question = (
            self._create_habit_if_needed(
                discovery=discovery,
                extraction=extraction,
                source_message_id=user_message.id,
                source_memory_id=saved_memory_id,
                user_id=request.user_id,
            )
        )

        retrieval_results = []
        retrieved_context = (
            self.context_builder.build_memory_context([])
        )

        if discovery.requires_retrieval:
            retrieval_results = (
                self.retrieval_service.search_hybrid(
                    self._build_retrieval_query(
                        user_message=request.message,
                        user_id=request.user_id,
                    )
                )
            )
            retrieved_context = (
                self.context_builder.build_memory_context(
                    retrieval_results
                )
            )

        if habit_clarification_question is not None:
            assistant_response = habit_clarification_question
        elif created_habit_id is not None:
            assistant_response = (
                "Your habit has been created successfully."
            )
        else:
            assistant_response = (
                self.response_generation_service.generate_response(
                    user_message=request.message,
                    retrieved_context=retrieved_context,
                    current_datetime=current_datetime,
                )
            )

        assistant_message = self.conversation_service.save_message(
            conversation_id=conversation.id,
            role="assistant",
            content=assistant_response,
            user_id=request.user_id,
            message_metadata={
                "primary_intent": discovery.primary_intent,
                "saved_memory_id": saved_memory_id,
                "created_task_id": created_task_id,
                "created_watchlist_item_id": (
                    created_watchlist_item_id
                ),
                "created_reminder_id": created_reminder_id,
                "created_notification_id": created_notification_id,
                "created_habit_id": created_habit_id,
            },
        )

        return ChatResponse(
            assistant_response=assistant_response,
            conversation_id=conversation.id,
            user_message_id=user_message.id,
            assistant_message_id=assistant_message.id,
            discovery=discovery,
            saved_memory_id=saved_memory_id,
            created_task_id=created_task_id,
            created_watchlist_item_id=created_watchlist_item_id,
            created_reminder_id=created_reminder_id,
            created_notification_id=created_notification_id,
            created_habit_id=created_habit_id,
            retrieval_results=retrieval_results,
            retrieved_context=retrieved_context,
        )

    def _get_or_create_conversation(
        self,
        request: ChatRequest,
    ):
        if request.conversation_id is None:
            return self.conversation_service.create_conversation(
                title=self._conversation_title_from_message(
                    request.message
                ),
                user_id=request.user_id,
            )

        conversation = (
            self.conversation_service.get_conversation(
                conversation_id=request.conversation_id,
                user_id=request.user_id,
            )
        )

        if conversation is None:
            raise ChatConversationNotFoundError(
                f"Conversation not found: {request.conversation_id}"
            )

        return conversation

    def _extract_memory_if_needed(
        self,
        user_message: str,
        discovery: DiscoveryResult,
        current_datetime: datetime,
    ) -> MemoryExtractionResult | None:
        if not discovery.should_store:
            return None

        return self.memory_extraction_service.extract(
            user_message=user_message,
            discovery_result=discovery,
            current_datetime=current_datetime,
        )

    def _save_and_index_memory_if_needed(
        self,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        user_id: int,
    ) -> int | None:
        if extraction is None:
            return None

        memory = self.memory_service.save_memory(
            extraction=extraction,
            source_message_id=source_message_id,
            user_id=user_id,
        )

        if self.memory_indexing_service is not None:
            self.memory_indexing_service.index_memory(memory)

        return memory.id

    def _create_task_if_needed(
        self,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> int | None:
        if discovery.primary_intent != "create_task":
            return None

        if self.task_service is None:
            return None

        task = self.task_service.create_task(
            title=self._task_title(
                extraction=extraction,
                fallback=discovery.reasoning,
            ),
            description=(
                extraction.summary
                if extraction is not None
                else None
            ),
            priority=self._metadata_value(
                extraction=extraction,
                key="priority_hint",
                default="medium",
            ),
            source_message_id=source_message_id,
            source_memory_id=source_memory_id,
            task_metadata=(
                extraction.metadata
                if extraction is not None
                else {}
            ),
            user_id=user_id,
        )

        return task.id

    def _create_watchlist_item_if_needed(
        self,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> int | None:
        if discovery.primary_intent != "create_watchlist_item":
            return None

        if self.watchlist_service is None:
            return None

        item = self.watchlist_service.create_item(
            title=self._watchlist_title(
                extraction=extraction,
                fallback=discovery.reasoning,
            ),
            item_type=self._metadata_value(
                extraction=extraction,
                key="item_type",
                default="other",
            ),
            source_message_id=source_message_id,
            source_memory_id=source_memory_id,
            watchlist_metadata=(
                extraction.metadata
                if extraction is not None
                else {}
            ),
            user_id=user_id,
        )

        return item.id

    def _create_habit_if_needed(
        self,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> tuple[int | None, str | None]:
        if discovery.primary_intent != "create_habit":
            return None, None

        if self.habit_chat_action_service is None:
            return None, None

        result = (
            self.habit_chat_action_service.create_from_extraction(
                extraction=extraction,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                user_id=user_id,
            )
        )

        return (
            result.created_habit_id,
            result.clarification_question,
        )

    def _create_reminder_and_notification_if_needed(
        self,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> tuple[int | None, int | None]:
        if discovery.primary_intent != "create_reminder":
            return None, None

        if self.reminder_service is None:
            return None, None

        due_at = self._reminder_due_at(
            extraction=extraction
        )

        if due_at is None:
            return None, None

        reminder_title = self._reminder_title(
            extraction=extraction,
            fallback=discovery.reasoning,
        )
        reminder_note = (
            extraction.summary
            if extraction is not None
            else None
        )
        reminder_priority = self._metadata_value(
            extraction=extraction,
            key="priority_hint",
            default="medium",
        )
        reminder_metadata = (
            extraction.metadata
            if extraction is not None
            else {}
        )

        reminder = self.reminder_service.create_reminder(
            title=reminder_title,
            note=reminder_note,
            due_at=due_at,
            priority=reminder_priority,
            source_message_id=source_message_id,
            source_memory_id=source_memory_id,
            reminder_metadata=reminder_metadata,
            user_id=user_id,
        )

        notification_id = (
            self._create_notification_for_reminder(
                reminder_id=reminder.id,
                reminder_title=reminder.title,
                reminder_due_at=reminder.due_at,
                reminder_priority=reminder.priority,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                extraction=extraction,
                user_id=user_id,
            )
        )

        return reminder.id, notification_id

    def _create_notification_for_reminder(
        self,
        reminder_id: int,
        reminder_title: str,
        reminder_due_at: datetime,
        reminder_priority: str,
        source_message_id: int,
        source_memory_id: int | None,
        extraction: MemoryExtractionResult | None,
        user_id: int,
    ) -> int | None:
        if self.notification_service is None:
            return None

        notification = (
            self.notification_service.create_notification(
                title=reminder_title,
                message=(
                    extraction.summary
                    if extraction is not None
                    else f"Reminder: {reminder_title}"
                ),
                notification_type="reminder",
                notification_channel="in_app",
                priority=reminder_priority,
                scheduled_for=reminder_due_at,
                expires_at=(
                    reminder_due_at + timedelta(days=1)
                ),
                source_message_id=source_message_id,
                source_reminder_id=reminder_id,
                source_memory_id=source_memory_id,
                notification_metadata={
                    "source": "chat_reminder",
                    "reminder_due_at": (
                        reminder_due_at.isoformat()
                    ),
                },
                user_id=user_id,
            )
        )

        return notification.id

    def _reminder_due_at(
        self,
        extraction: MemoryExtractionResult | None,
    ) -> datetime | None:
        if extraction is None:
            return None

        for key in (
            "due_at",
            "reminder_due_at",
            "normalized_due_at",
        ):
            value = extraction.metadata.get(key)

            if isinstance(value, datetime):
                return self._normalize_datetime(value)

            if isinstance(value, str):
                cleaned_value = value.strip()

                if not cleaned_value:
                    continue

                try:
                    parsed_value = datetime.fromisoformat(
                        cleaned_value.replace("Z", "+00:00")
                    )
                except ValueError:
                    continue

                return self._normalize_datetime(parsed_value)

        return None

    def _normalize_datetime(
        self,
        value: datetime,
    ) -> datetime:
        if value.tzinfo is None:
            return value

        return value.astimezone(UTC).replace(tzinfo=None)

    def _build_retrieval_query(
        self,
        user_message: str,
        user_id: int,
    ):
        from backend.app.schemas.retrieval import RetrievalQuery

        return RetrievalQuery(
            query=user_message,
            user_id=user_id,
            limit=5,
        )

    def _conversation_title_from_message(
        self,
        message: str,
    ) -> str:
        cleaned_message = message.strip()
        return cleaned_message[:80]

    def _task_title(
        self,
        extraction: MemoryExtractionResult | None,
        fallback: str,
    ) -> str:
        if extraction is None:
            return fallback or "New task"

        title = self._metadata_value(
            extraction=extraction,
            key="title",
            default="",
        )

        if title:
            return title

        return self._summary_to_title(
            summary=extraction.summary,
            prefixes=[
                "User needs to ",
                "User has to ",
                "User wants to ",
                "User should ",
            ],
            fallback="New task",
        )

    def _watchlist_title(
        self,
        extraction: MemoryExtractionResult | None,
        fallback: str,
    ) -> str:
        if extraction is None:
            return fallback or "New watchlist item"

        title = self._metadata_value(
            extraction=extraction,
            key="title",
            default="",
        )

        if title:
            return title

        supported_entity_types = {
            "movie",
            "book",
            "course",
            "article",
            "place",
            "object",
        }

        for entity in extraction.entities:
            if entity.type in supported_entity_types:
                return entity.text

        return self._summary_to_title(
            summary=extraction.summary,
            prefixes=[
                "User wants to watch ",
                "User wants to read ",
                "User wants to view ",
                "User wants to visit ",
                "User wants to learn ",
                "User wants to ",
            ],
            fallback="New watchlist item",
        )

    def _reminder_title(
        self,
        extraction: MemoryExtractionResult | None,
        fallback: str,
    ) -> str:
        if extraction is None:
            return fallback or "New reminder"

        title = self._metadata_value(
            extraction=extraction,
            key="title",
            default="",
        )

        if title:
            return title

        return self._summary_to_title(
            summary=extraction.summary,
            prefixes=[
                "User wants a reminder to ",
                "User wants to be reminded to ",
                "User needs a reminder to ",
                "User should be reminded to ",
                "User wants to ",
                "User needs to ",
            ],
            fallback="New reminder",
        )

    def _summary_to_title(
        self,
        summary: str,
        prefixes: list[str],
        fallback: str,
    ) -> str:
        title = summary.strip()

        for prefix in prefixes:
            if title.startswith(prefix):
                title = title.removeprefix(prefix).strip()
                break

        title = title.rstrip(".")

        return title or fallback

    def _metadata_value(
        self,
        extraction: MemoryExtractionResult | None,
        key: str,
        default: str,
    ) -> str:
        if extraction is None:
            return default

        value: Any = extraction.metadata.get(
            key,
            default,
        )

        if value is None:
            return default

        cleaned_value = str(value).strip()

        return cleaned_value or default