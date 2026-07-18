import re
from datetime import UTC, datetime, time, timedelta
from typing import Any

from backend.app.schemas.chat import ChatRequest, ChatResponse
from backend.app.schemas.discovery import DiscoveryResult
from backend.app.schemas.document import DocumentSearchQuery
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.action_messages import (
    BIRTHDAY_SAVED_MESSAGE,
    DOCUMENT_SAVED_MESSAGE,
    HABIT_ADDED_MESSAGE,
    REMINDER_SCHEDULED_MESSAGE,
    TASK_ADDED_MESSAGE,
    WATCHLIST_ADDED_MESSAGE,
    document_found_message,
)
from backend.app.services.birthday import (
    BirthdayService,
    DuplicateBirthdayError,
    InvalidBirthdayDataError,
)
from backend.app.services.context_builder import ContextBuilder
from backend.app.services.conversation import ConversationService
from backend.app.services.discovery import DiscoveryService
from backend.app.services.document import (
    DocumentService,
    DocumentServiceError,
    DuplicateDocumentError,
    InvalidDocumentDataError,
)
from backend.app.services.document_indexing import (
    DocumentIndexingService,
    DocumentIndexingServiceError,
)
from backend.app.services.document_retrieval import (
    DocumentRetrievalResult,
    DocumentRetrievalService,
)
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
        birthday_service: BirthdayService | None = None,
        document_service: DocumentService | None = None,
        document_indexing_service: DocumentIndexingService | None = None,
        document_retrieval_service: DocumentRetrievalService | None = None,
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
        self.birthday_service = birthday_service
        self.document_service = document_service
        self.document_indexing_service = document_indexing_service
        self.document_retrieval_service = document_retrieval_service
        self.memory_indexing_service = memory_indexing_service

    def handle_message(
        self,
        request: ChatRequest,
        current_datetime: datetime,
    ) -> ChatResponse:
        conversation = self._get_or_create_conversation(
            request=request
        )
        pending_reminder = self._latest_pending_reminder(
            conversation_id=conversation.id,
            user_id=request.user_id,
        )
        continuing_pending_reminder = (
            pending_reminder is not None
            and self._looks_like_reminder_schedule_answer(request.message)
        )
        effective_user_message = request.message

        if continuing_pending_reminder:
            effective_user_message = self._merge_pending_reminder_message(
                pending_reminder=pending_reminder,
                answer=request.message,
            )

        user_message = self.conversation_service.save_message(
            conversation_id=conversation.id,
            role="user",
            content=request.message,
            user_id=request.user_id,
        )

        if continuing_pending_reminder:
            discovery = self._pending_reminder_discovery()
        else:
            discovery = self.discovery_service.discover(
                user_message=request.message,
                current_datetime=current_datetime,
            )

        extraction = self._extract_memory_if_needed(
            user_message=effective_user_message,
            discovery=discovery,
            current_datetime=current_datetime,
        )
        if continuing_pending_reminder and extraction is not None:
            extraction_metadata = dict(extraction.metadata or {})
            extraction_metadata["title"] = pending_reminder["title"]
            extraction = extraction.model_copy(
                update={"metadata": extraction_metadata}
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
        reminder_clarification_question = (
            self._reminder_clarification_question(
                discovery=discovery,
                extraction=extraction,
                created_reminder_id=created_reminder_id,
            )
        )

        created_birthday_id, birthday_action_message = (
            self._create_birthday_if_needed(
                discovery=discovery,
                extraction=extraction,
                source_message_id=user_message.id,
                source_memory_id=saved_memory_id,
                user_id=request.user_id,
            )
        )

        created_document_id, document_action_message = (
            self._create_document_if_needed(
                request=request,
                discovery=discovery,
                extraction=extraction,
                source_message_id=user_message.id,
                source_memory_id=saved_memory_id,
                user_id=request.user_id,
            )
        )
        document_list_response = self._list_documents_if_needed(
            discovery=discovery,
            user_message=request.message,
            current_datetime=current_datetime,
            user_id=request.user_id,
        )
        returned_document = None

        if document_list_response is None:
            returned_document = self._retrieve_document_if_needed(
                discovery=discovery,
                user_message=request.message,
                user_id=request.user_id,
            )

        retrieval_results = []
        retrieved_context = (
            self.context_builder.build_memory_context([])
        )

        if (
            discovery.requires_retrieval
            and discovery.primary_intent != "document_question"
        ):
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
        elif reminder_clarification_question is not None:
            assistant_response = reminder_clarification_question
        elif created_task_id is not None:
            assistant_response = TASK_ADDED_MESSAGE
        elif created_watchlist_item_id is not None:
            assistant_response = WATCHLIST_ADDED_MESSAGE
        elif created_reminder_id is not None:
            assistant_response = REMINDER_SCHEDULED_MESSAGE
        elif created_habit_id is not None:
            assistant_response = HABIT_ADDED_MESSAGE
        elif created_birthday_id is not None:
            assistant_response = BIRTHDAY_SAVED_MESSAGE
        elif birthday_action_message is not None:
            assistant_response = birthday_action_message
        elif created_document_id is not None:
            assistant_response = DOCUMENT_SAVED_MESSAGE
        elif document_action_message is not None:
            assistant_response = document_action_message
        elif document_list_response is not None:
            assistant_response = document_list_response
        elif returned_document is not None:
            assistant_response = document_found_message(
                returned_document.document.title
            )
        elif discovery.primary_intent == "document_question":
            assistant_response = (
                "I could not find a matching document yet."
            )
        else:
            assistant_response = (
                self.response_generation_service.generate_response(
                    user_message=request.message,
                    retrieved_context=retrieved_context,
                    current_datetime=current_datetime,
                )
            )

        assistant_message_metadata = {
            "primary_intent": discovery.primary_intent,
            "saved_memory_id": saved_memory_id,
            "created_task_id": created_task_id,
            "created_watchlist_item_id": created_watchlist_item_id,
            "created_reminder_id": created_reminder_id,
            "created_notification_id": created_notification_id,
            "created_habit_id": created_habit_id,
            "created_birthday_id": created_birthday_id,
        }

        if reminder_clarification_question is not None and extraction is not None:
            assistant_message_metadata["pending_reminder"] = {
                "original_request": effective_user_message,
                "title": self._metadata_value(
                    extraction=extraction,
                    key="title",
                    default="Reminder",
                ),
                "missing_fields": list(
                    extraction.metadata.get("missing_fields", [])
                ),
            }

        if created_document_id is not None:
            assistant_message_metadata["created_document_id"] = (
                created_document_id
            )

        if returned_document is not None:
            assistant_message_metadata["returned_document_id"] = (
                returned_document.document.id
            )

        assistant_message = self.conversation_service.save_message(
            conversation_id=conversation.id,
            role="assistant",
            content=assistant_response,
            user_id=request.user_id,
            message_metadata=assistant_message_metadata,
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
            created_birthday_id=created_birthday_id,
            created_document_id=created_document_id,
            returned_document_id=(
                returned_document.document.id
                if returned_document is not None
                else None
            ),
            returned_document_title=(
                returned_document.document.title
                if returned_document is not None
                else None
            ),
            returned_document_file_name=(
                returned_document.document.file_name
                if returned_document is not None
                else None
            ),
            returned_document_file_path=(
                returned_document.document.file_path
                if returned_document is not None
                else None
            ),
            returned_document_mime_type=(
                returned_document.document.mime_type
                if returned_document is not None
                else None
            ),
            returned_document_sources=(
                returned_document.sources
                if returned_document is not None
                else []
            ),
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

        if (
            extraction.intent == "create_reminder"
            and extraction.metadata.get("reminder_creation_ready") is False
        ):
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
            due_date=self._task_due_date(extraction),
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

    def _reminder_clarification_question(
        self,
        *,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        created_reminder_id: int | None,
    ) -> str | None:
        if (
            discovery.primary_intent != "create_reminder"
            or created_reminder_id is not None
            or extraction is None
        ):
            return None

        value = extraction.metadata.get("clarification_question")

        if not isinstance(value, str) or not value.strip():
            return "When should I remind you?"

        return value.strip()

    def _task_due_date(
        self,
        extraction: MemoryExtractionResult | None,
    ) -> datetime | None:
        if extraction is None:
            return None

        value = extraction.metadata.get("due_date")

        if isinstance(value, datetime):
            return self._normalize_datetime(value)

        if not isinstance(value, str) or not value.strip():
            return None

        try:
            parsed = datetime.fromisoformat(
                value.strip().replace("Z", "+00:00")
            )
        except ValueError:
            return None

        return self._normalize_datetime(parsed)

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

    def _create_birthday_if_needed(
        self,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> tuple[int | None, str | None]:
        if discovery.primary_intent != "create_birthday":
            return None, None

        if self.birthday_service is None or extraction is None:
            return None, None

        metadata = dict(extraction.metadata or {})
        name = self._metadata_value(
            extraction=extraction,
            key="name",
            default="",
        )
        birth_month = self._metadata_int(
            metadata=metadata,
            key="birth_month",
        )
        birth_day = self._metadata_int(
            metadata=metadata,
            key="birth_day",
        )

        if not name or birth_month is None or birth_day is None:
            return (
                None,
                "Please include the person's name and birthday date.",
            )

        try:
            birthday = self.birthday_service.create_birthday(
                name=name,
                birth_month=birth_month,
                birth_day=birth_day,
                birth_year=self._metadata_int(
                    metadata=metadata,
                    key="birth_year",
                ),
                relationship=self._optional_metadata_string(
                    metadata=metadata,
                    key="relationship",
                ),
                email=self._optional_metadata_string(
                    metadata=metadata,
                    key="email",
                ),
                phone=self._optional_metadata_string(
                    metadata=metadata,
                    key="phone",
                ),
                notes=extraction.summary,
                timezone=self._optional_metadata_string(
                    metadata=metadata,
                    key="timezone",
                )
                or "UTC",
                reminder_days_before=self._metadata_int_list(
                    metadata=metadata,
                    key="reminder_days_before",
                ),
                reminder_time=self._metadata_time(
                    metadata=metadata,
                    key="reminder_time",
                ),
                leap_day_policy=self._optional_metadata_string(
                    metadata=metadata,
                    key="leap_day_policy",
                )
                or "february_28",
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                birthday_metadata=metadata,
                user_id=user_id,
            )
        except DuplicateBirthdayError:
            return None, "That birthday is already saved."
        except InvalidBirthdayDataError:
            return (
                None,
                "I could not save that birthday. Please include a valid name and date.",
            )

        return birthday.id, None

    def _create_document_if_needed(
        self,
        request: ChatRequest,
        discovery: DiscoveryResult,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> tuple[int | None, str | None]:
        if discovery.primary_intent != "document_upload":
            return None, None

        if request.document_attachment is None:
            return (
                None,
                "Please attach the document you want me to save.",
            )

        if self.document_service is None:
            return (
                None,
                "Document saving is not available right now.",
            )

        attachment = request.document_attachment
        metadata = dict(extraction.metadata or {}) if extraction else {}
        attachment_metadata = dict(
            attachment.document_metadata or {}
        )
        document_metadata = {
            **metadata,
            **attachment_metadata,
            "source": "chat_document_upload",
            "source_message": request.message,
        }

        title = (
            attachment.title
            or self._metadata_string(metadata, "title")
            or self._document_title_from_file_name(
                attachment.file_name
            )
        )
        document_type = (
            attachment.document_type
            or self._metadata_string(metadata, "document_type")
            or "other"
        )
        sensitivity = (
            attachment.sensitivity
            or self._metadata_string(metadata, "sensitivity")
            or "medium"
        )
        owner_name = attachment.owner_name or self._metadata_string(
            metadata,
            "owner_name",
        )
        keywords = self._merge_keywords(
            attachment.keywords,
            extraction.keywords if extraction else [],
        )

        try:
            document = self.document_service.create_document(
                title=title,
                document_type=document_type,
                owner_name=owner_name,
                file_name=attachment.file_name,
                file_extension=self._file_extension(
                    attachment.file_name
                ),
                file_path=attachment.file_path,
                mime_type=attachment.mime_type,
                file_size=attachment.file_size,
                checksum=attachment.checksum,
                storage_provider=attachment.storage_provider,
                sensitivity=sensitivity,
                processing_status="pending",
                summary=(
                    attachment.summary
                    or (extraction.summary if extraction else None)
                ),
                extracted_text=attachment.extracted_text,
                keywords=keywords,
                source_message_id=source_message_id,
                source_memory_id=source_memory_id,
                document_metadata=document_metadata,
                user_id=user_id,
            )
        except DuplicateDocumentError:
            return None, "That document is already saved."
        except (InvalidDocumentDataError, DocumentServiceError):
            return (
                None,
                "I could not save that document. Please check the file details and try again.",
            )

        if self.document_indexing_service is not None:
            try:
                self.document_indexing_service.index_document(
                    document_id=document.id,
                    user_id=user_id,
                )
            except DocumentIndexingServiceError:
                pass

        return document.id, None

    def _retrieve_document_if_needed(
        self,
        *,
        discovery: DiscoveryResult,
        user_message: str,
        user_id: int,
    ) -> DocumentRetrievalResult | None:
        if discovery.primary_intent != "document_question":
            return None

        if self.document_service is not None:
            document = self.document_service.find_best_match(
                query=user_message,
                user_id=user_id,
            )

            if document is not None:
                return DocumentRetrievalResult(
                    document=document,
                    score=1.0,
                    sources=["metadata"],
                    matched_terms=[user_message],
                )

        if self.document_retrieval_service is not None:
            return self.document_retrieval_service.find_best_match(
                query=user_message,
                user_id=user_id,
            )

        if self.document_service is None:
            return None

        document = self.document_service.find_best_match(
            query=user_message,
            user_id=user_id,
        )

        if document is None:
            return None

        return DocumentRetrievalResult(
            document=document,
            score=1.0,
            sources=["metadata"],
            matched_terms=[user_message],
        )

    def _list_documents_if_needed(
        self,
        *,
        discovery: DiscoveryResult,
        user_message: str,
        current_datetime: datetime,
        user_id: int,
    ) -> str | None:
        if discovery.primary_intent != "document_question":
            return None

        if self.document_service is None:
            return None

        if not self._is_document_list_request(user_message):
            return None

        created_after, created_before, label = self._document_upload_window(
            user_message=user_message,
            current_datetime=current_datetime,
        )
        documents = self.document_service.list_documents(
            query=DocumentSearchQuery(
                status="active",
                created_after=created_after,
                created_before=created_before,
                limit=20,
            ),
            user_id=user_id,
        )

        if not documents:
            return f"I could not find any documents uploaded {label}."

        lines = [
            f"Documents uploaded {label}:",
            *[
                (
                    f"{index}. {document.title} "
                    f"({document.document_type.replace('_', ' ')})"
                )
                for index, document in enumerate(documents, start=1)
            ],
        ]

        if len(documents) == 20:
            lines.append("Showing the latest 20 documents.")

        return "\n".join(lines)

    def _latest_pending_reminder(
        self,
        *,
        conversation_id: int,
        user_id: int,
    ) -> dict[str, Any] | None:
        messages = self.conversation_service.list_messages(
            conversation_id=conversation_id,
            user_id=user_id,
        )

        for message in reversed(messages):
            if message.role != "assistant":
                continue

            metadata = message.message_metadata or {}
            pending = metadata.get("pending_reminder")

            if not isinstance(pending, dict):
                return None

            original_request = pending.get("original_request")
            title = pending.get("title")

            if not isinstance(original_request, str) or not original_request.strip():
                return None

            if not isinstance(title, str) or not title.strip():
                return None

            return {
                "original_request": original_request.strip(),
                "title": title.strip(),
            }

        return None

    def _looks_like_reminder_schedule_answer(self, message: str) -> bool:
        normalized = " ".join(message.casefold().split())
        return bool(
            re.search(
                r"\b(?:today|tomorrow|tonight|morning|afternoon|"
                r"evening|night|noon|midnight)\b",
                normalized,
            )
            or re.search(
                r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b",
                normalized,
            )
            or re.search(
                r"\b\d{1,2}(?:st|nd|rd|th)?\s+"
                r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|"
                r"may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
                r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
                r"dec(?:ember)?)\b",
                normalized,
            )
        )

    def _merge_pending_reminder_message(
        self,
        *,
        pending_reminder: dict[str, Any],
        answer: str,
    ) -> str:
        original = str(pending_reminder["original_request"]).strip()
        cleaned_answer = " ".join(answer.strip().split())

        if re.fullmatch(
            r"\d{1,2}(?::\d{2})?\s*(?:am|pm)",
            cleaned_answer,
            flags=re.IGNORECASE,
        ):
            cleaned_answer = f"at {cleaned_answer}"

        return f"{original} {cleaned_answer}".strip()

    def _pending_reminder_discovery(self) -> DiscoveryResult:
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
            entities=[],
            keywords=["reminder"],
            sensitive_data_detected=False,
            sensitive_data_types=[],
            should_store=True,
            reasoning="User is completing a pending reminder schedule.",
        )

    def _is_document_list_request(self, user_message: str) -> bool:
        normalized = user_message.casefold()

        has_document_term = re.search(
            r"\b(document|documents|doc|docs|file|files|pdf|pdfs)\b",
            normalized,
        )
        has_list_term = re.search(
            r"\b(list|show|send|give|what|which|uploaded|uploads)\b",
            normalized,
        )
        has_range_term = re.search(
            r"\b(today|yesterday|this week|last week|this month|last month|week|month)\b",
            normalized,
        )

        return bool(has_document_term and has_list_term and has_range_term)

    def _document_upload_window(
        self,
        *,
        user_message: str,
        current_datetime: datetime,
    ) -> tuple[datetime, datetime, str]:
        normalized = user_message.casefold()
        now = self._ensure_utc_aware(current_datetime)
        today = now.date()

        if "yesterday" in normalized:
            start_date = today - timedelta(days=1)
            end_date = today
            label = "yesterday"
        elif "last week" in normalized:
            this_week_start = today - timedelta(days=today.weekday())
            start_date = this_week_start - timedelta(days=7)
            end_date = this_week_start
            label = "last week"
        elif "last month" in normalized:
            this_month_start = today.replace(day=1)
            last_month_end = this_month_start

            if this_month_start.month == 1:
                start_date = this_month_start.replace(
                    year=this_month_start.year - 1,
                    month=12,
                    day=1,
                )
            else:
                start_date = this_month_start.replace(
                    month=this_month_start.month - 1,
                    day=1,
                )

            end_date = last_month_end
            label = "last month"
        elif "this month" in normalized or "month" in normalized:
            start_date = today.replace(day=1)
            if start_date.month == 12:
                end_date = start_date.replace(
                    year=start_date.year + 1,
                    month=1,
                    day=1,
                )
            else:
                end_date = start_date.replace(
                    month=start_date.month + 1,
                    day=1,
                )
            label = "this month"
        elif "today" in normalized:
            start_date = today
            end_date = today + timedelta(days=1)
            label = "today"
        else:
            start_date = today - timedelta(days=today.weekday())
            end_date = start_date + timedelta(days=7)
            label = "this week"

        return (
            datetime.combine(start_date, time.min, tzinfo=UTC),
            datetime.combine(end_date, time.min, tzinfo=UTC),
            label,
        )

    def _ensure_utc_aware(self, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            return value.replace(tzinfo=UTC)

        return value.astimezone(UTC)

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

        if (
            extraction.intent == "create_reminder"
            and extraction.metadata.get("reminder_creation_ready") is False
        ):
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
            return self._clean_task_title(
                title=title,
                extraction=extraction,
            )

        return self._clean_task_title(
            title=self._summary_to_title(
                summary=extraction.summary,
                prefixes=[
                    "User needs to ",
                    "User has to ",
                    "User wants to ",
                    "User should ",
                ],
                fallback="New task",
            ),
            extraction=extraction,
        )

    def _clean_task_title(
        self,
        *,
        title: str,
        extraction: MemoryExtractionResult,
    ) -> str:
        cleaned = " ".join(title.strip().split()).strip(" .,-")
        cleaned = re.sub(
            r"^(?:please\s+)?(?:create|add|make|set)\s+"
            r"(?:(?:me\s+)?(?:a|an)\s+)?(?:new\s+)?task\s+"
            r"(?:to|for)\s+",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"^(?:please\s+)?(?:create|add|make|set)\s+"
            r"(?:(?:me\s+)?(?:a|an)\s+)?",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )

        due_text = self._metadata_value(
            extraction=extraction,
            key="due_text",
            default="",
        )
        if due_text:
            cleaned = re.sub(
                rf"\s+(?:for|by|on|at)?\s*{re.escape(due_text)}$",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )

        cleaned = re.sub(
            r"\s+(?:today|tomorrow|tonight)"
            r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?$",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"\s+task(?:\s+(?:for|by|on)\s+.+)?$",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = cleaned.strip(" .,-")

        if not cleaned:
            return "New task"

        return f"{cleaned[0].upper()}{cleaned[1:]}"[:120]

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

    def _metadata_string(
        self,
        metadata: dict[str, Any],
        key: str,
    ) -> str | None:
        value = metadata.get(key)

        if value is None:
            return None

        cleaned_value = str(value).strip()
        return cleaned_value or None

    def _document_title_from_file_name(
        self,
        file_name: str,
    ) -> str:
        title = file_name.rsplit("/", maxsplit=1)[-1]
        title = title.rsplit("\\", maxsplit=1)[-1]
        title = title.rsplit(".", maxsplit=1)[0]
        title = title.replace("-", " ").replace("_", " ")
        title = " ".join(title.split()).strip()

        return title.title() if title else "Document"

    def _file_extension(
        self,
        file_name: str,
    ) -> str | None:
        if "." not in file_name:
            return None

        extension = file_name.rsplit(".", maxsplit=1)[-1]
        extension = extension.strip().lower()

        return extension or None

    def _merge_keywords(
        self,
        *keyword_groups: list[str],
    ) -> list[str]:
        keywords: list[str] = []

        for group in keyword_groups:
            for value in group:
                keyword = " ".join(str(value).lower().split())

                if keyword and keyword not in keywords:
                    keywords.append(keyword)

                if len(keywords) >= 50:
                    return keywords

        return keywords

    def _optional_metadata_string(
        self,
        *,
        metadata: dict[str, Any],
        key: str,
    ) -> str | None:
        value = metadata.get(key)

        if value is None:
            return None

        cleaned_value = str(value).strip()
        return cleaned_value or None

    def _metadata_int(
        self,
        *,
        metadata: dict[str, Any],
        key: str,
    ) -> int | None:
        value = metadata.get(key)

        if value is None:
            return None

        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _metadata_int_list(
        self,
        *,
        metadata: dict[str, Any],
        key: str,
    ) -> list[int] | None:
        value = metadata.get(key)

        if not isinstance(value, list):
            return None

        normalized_values: list[int] = []

        for item in value:
            try:
                normalized_values.append(int(item))
            except (TypeError, ValueError):
                continue

        return normalized_values or None

    def _metadata_time(
        self,
        *,
        metadata: dict[str, Any],
        key: str,
    ):
        from datetime import time

        value = metadata.get(key)

        if isinstance(value, time):
            return value

        if not isinstance(value, str):
            return time(9, 0)

        parts = value.split(":")

        if len(parts) < 2:
            return time(9, 0)

        try:
            return time(
                hour=int(parts[0]),
                minute=int(parts[1]),
            )
        except ValueError:
            return time(9, 0)
