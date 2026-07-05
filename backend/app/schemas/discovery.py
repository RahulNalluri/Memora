from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PrimaryIntent(StrEnum):
    GREETING = "greeting"
    SMALL_TALK = "small_talk"

    SAVE_MEMORY = "save_memory"
    ASK_MEMORY = "ask_memory"

    CREATE_TASK = "create_task"
    UPDATE_TASK = "update_task"
    LIST_TASKS = "list_tasks"

    CREATE_WATCHLIST_ITEM = "create_watchlist_item"
    UPDATE_WATCHLIST_ITEM = "update_watchlist_item"
    LIST_WATCHLIST_ITEMS = "list_watchlist_items"

    CREATE_REMINDER = "create_reminder"
    UPDATE_REMINDER = "update_reminder"
    LIST_REMINDERS = "list_reminders"

    CREATE_HABIT = "create_habit"
    UPDATE_HABIT = "update_habit"
    LOG_HABIT = "log_habit"
    LIST_HABITS = "list_habits"

    CREATE_BIRTHDAY = "create_birthday"
    ASK_BIRTHDAY = "ask_birthday"

    CREATE_CONTACT = "create_contact"
    ASK_CONTACT = "ask_contact"

    DOCUMENT_UPLOAD = "document_upload"
    DOCUMENT_QUESTION = "document_question"

    EMAIL_QUESTION = "email_question"
    DAILY_BRIEFING = "daily_briefing"

    GOAL_TRACKING = "goal_tracking"
    PREFERENCE_UPDATE = "preference_update"
    GENERAL_QUESTION = "general_question"
    UNKNOWN = "unknown"


class MemoryType(StrEnum):
    GENERAL_MEMORY = "general_memory"
    CONTACT = "contact"
    BIRTHDAY = "birthday"
    REMINDER = "reminder"
    TASK = "task"
    HABIT = "habit"
    GOAL = "goal"
    EVENT = "event"
    PROJECT = "project"
    WATCHLIST = "watchlist"
    PREFERENCE = "preference"
    DOCUMENT = "document"
    CONVERSATION = "conversation"


class RetrievalTarget(StrEnum):
    MEMORIES = "memories"
    TASKS = "tasks"
    WATCHLIST = "watchlist"
    REMINDERS = "reminders"
    HABITS = "habits"
    BIRTHDAYS = "birthdays"
    CONTACTS = "contacts"
    DOCUMENTS = "documents"
    EMAILS = "emails"
    DAILY_BRIEFINGS = "daily_briefings"


class ActionType(StrEnum):
    CREATE_MEMORY = "create_memory"

    CREATE_TASK = "create_task"
    UPDATE_TASK = "update_task"
    LIST_TASKS = "list_tasks"

    CREATE_WATCHLIST_ITEM = "create_watchlist_item"
    UPDATE_WATCHLIST_ITEM = "update_watchlist_item"
    LIST_WATCHLIST_ITEMS = "list_watchlist_items"

    CREATE_REMINDER = "create_reminder"
    UPDATE_REMINDER = "update_reminder"
    LIST_REMINDERS = "list_reminders"

    CREATE_HABIT = "create_habit"
    UPDATE_HABIT = "update_habit"
    LOG_HABIT = "log_habit"
    LIST_HABITS = "list_habits"

    CREATE_BIRTHDAY = "create_birthday"
    CREATE_CONTACT = "create_contact"

    SAVE_DOCUMENT = "save_document"
    SEARCH_MEMORY = "search_memory"
    SEARCH_DOCUMENTS = "search_documents"
    SEARCH_EMAILS = "search_emails"

    GENERATE_DAILY_BRIEFING = "generate_daily_briefing"
    ANSWER_QUESTION = "answer_question"
    NONE = "none"


class SensitiveDataType(StrEnum):
    PASSWORD = "password"
    OTP = "otp"
    API_KEY = "api_key"
    AUTH_TOKEN = "auth_token"
    BANK_INFO = "bank_info"
    CREDIT_CARD = "credit_card"
    GOVERNMENT_ID = "government_id"
    PRIVATE_HEALTH_INFO = "private_health_info"
    UNKNOWN_SENSITIVE = "unknown_sensitive"


ACTION_REQUIRED_INTENTS = {
    PrimaryIntent.CREATE_TASK,
    PrimaryIntent.UPDATE_TASK,
    PrimaryIntent.LIST_TASKS,
    PrimaryIntent.CREATE_WATCHLIST_ITEM,
    PrimaryIntent.UPDATE_WATCHLIST_ITEM,
    PrimaryIntent.LIST_WATCHLIST_ITEMS,
    PrimaryIntent.CREATE_REMINDER,
    PrimaryIntent.UPDATE_REMINDER,
    PrimaryIntent.LIST_REMINDERS,
    PrimaryIntent.CREATE_HABIT,
    PrimaryIntent.UPDATE_HABIT,
    PrimaryIntent.LOG_HABIT,
    PrimaryIntent.LIST_HABITS,
    PrimaryIntent.CREATE_BIRTHDAY,
    PrimaryIntent.ASK_BIRTHDAY,
    PrimaryIntent.CREATE_CONTACT,
    PrimaryIntent.ASK_CONTACT,
    PrimaryIntent.DOCUMENT_UPLOAD,
    PrimaryIntent.DOCUMENT_QUESTION,
    PrimaryIntent.EMAIL_QUESTION,
    PrimaryIntent.DAILY_BRIEFING,
    PrimaryIntent.ASK_MEMORY,
}

NON_STORABLE_INTENTS = {
    PrimaryIntent.GREETING,
    PrimaryIntent.SMALL_TALK,
    PrimaryIntent.UNKNOWN,
}

RETRIEVAL_INTENT_TARGETS = {
    PrimaryIntent.ASK_MEMORY: [RetrievalTarget.MEMORIES],
    PrimaryIntent.LIST_TASKS: [RetrievalTarget.TASKS],
    PrimaryIntent.LIST_WATCHLIST_ITEMS: [RetrievalTarget.WATCHLIST],
    PrimaryIntent.LIST_REMINDERS: [RetrievalTarget.REMINDERS],
    PrimaryIntent.LIST_HABITS: [RetrievalTarget.HABITS],
    PrimaryIntent.ASK_BIRTHDAY: [RetrievalTarget.BIRTHDAYS],
    PrimaryIntent.ASK_CONTACT: [RetrievalTarget.CONTACTS],
    PrimaryIntent.DOCUMENT_QUESTION: [RetrievalTarget.DOCUMENTS],
    PrimaryIntent.EMAIL_QUESTION: [RetrievalTarget.EMAILS],
    PrimaryIntent.DAILY_BRIEFING: [
        RetrievalTarget.TASKS,
        RetrievalTarget.REMINDERS,
        RetrievalTarget.HABITS,
        RetrievalTarget.BIRTHDAYS,
        RetrievalTarget.EMAILS,
    ],
}

DEFAULT_ACTION_BY_INTENT = {
    PrimaryIntent.SAVE_MEMORY: ActionType.CREATE_MEMORY,
    PrimaryIntent.ASK_MEMORY: ActionType.SEARCH_MEMORY,
    PrimaryIntent.CREATE_TASK: ActionType.CREATE_TASK,
    PrimaryIntent.UPDATE_TASK: ActionType.UPDATE_TASK,
    PrimaryIntent.LIST_TASKS: ActionType.LIST_TASKS,
    PrimaryIntent.CREATE_WATCHLIST_ITEM: ActionType.CREATE_WATCHLIST_ITEM,
    PrimaryIntent.UPDATE_WATCHLIST_ITEM: ActionType.UPDATE_WATCHLIST_ITEM,
    PrimaryIntent.LIST_WATCHLIST_ITEMS: ActionType.LIST_WATCHLIST_ITEMS,
    PrimaryIntent.CREATE_REMINDER: ActionType.CREATE_REMINDER,
    PrimaryIntent.UPDATE_REMINDER: ActionType.UPDATE_REMINDER,
    PrimaryIntent.LIST_REMINDERS: ActionType.LIST_REMINDERS,
    PrimaryIntent.CREATE_HABIT: ActionType.CREATE_HABIT,
    PrimaryIntent.UPDATE_HABIT: ActionType.UPDATE_HABIT,
    PrimaryIntent.LOG_HABIT: ActionType.LOG_HABIT,
    PrimaryIntent.LIST_HABITS: ActionType.LIST_HABITS,
    PrimaryIntent.CREATE_BIRTHDAY: ActionType.CREATE_BIRTHDAY,
    PrimaryIntent.CREATE_CONTACT: ActionType.CREATE_CONTACT,
    PrimaryIntent.DOCUMENT_UPLOAD: ActionType.SAVE_DOCUMENT,
    PrimaryIntent.DOCUMENT_QUESTION: ActionType.SEARCH_DOCUMENTS,
    PrimaryIntent.EMAIL_QUESTION: ActionType.SEARCH_EMAILS,
    PrimaryIntent.DAILY_BRIEFING: ActionType.GENERATE_DAILY_BRIEFING,
    PrimaryIntent.GENERAL_QUESTION: ActionType.ANSWER_QUESTION,
}


class DiscoveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    primary_intent: PrimaryIntent
    secondary_intents: list[PrimaryIntent] = Field(default_factory=list)

    memory_candidate: bool = False
    memory_type: MemoryType | None = None
    importance_score: int = Field(default=0, ge=0, le=10)

    requires_retrieval: bool = False
    retrieval_targets: list[RetrievalTarget] = Field(default_factory=list)

    requires_llm_response: bool = True

    requires_action: bool = False
    action_type: ActionType | None = None

    entities: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)

    sensitive_data_detected: bool = False
    sensitive_data_types: list[SensitiveDataType] = Field(default_factory=list)

    should_store: bool = False

    reasoning: str = Field(default="", max_length=500)

    @field_validator("entities", mode="before")
    @classmethod
    def normalize_entities(cls, values: Any) -> list[str]:
        if values is None:
            return []

        if not isinstance(values, list):
            return values

        normalized_entities = []

        for value in values:
            if isinstance(value, str):
                cleaned_value = value.strip()
            elif isinstance(value, dict):
                raw_value = (
                    value.get("value")
                    or value.get("text")
                    or value.get("normalized_value")
                    or value.get("name")
                )
                cleaned_value = str(raw_value).strip() if raw_value is not None else ""
            else:
                cleaned_value = str(value).strip()

            if cleaned_value:
                normalized_entities.append(cleaned_value)

        return normalized_entities

    @field_validator(
        "secondary_intents",
        "retrieval_targets",
        "entities",
        "keywords",
        "sensitive_data_types",
    )
    @classmethod
    def deduplicate_lists(cls, values: list) -> list:
        normalized_values = []

        for value in values:
            if isinstance(value, str):
                value = value.strip()

                if not value:
                    continue

            if value not in normalized_values:
                normalized_values.append(value)

        return normalized_values

    @model_validator(mode="after")
    def enforce_discovery_contract(self) -> "DiscoveryResult":
        primary_intent = PrimaryIntent(self.primary_intent)

        if primary_intent in NON_STORABLE_INTENTS:
            self.memory_candidate = False
            self.memory_type = None
            self.importance_score = 0
            self.should_store = False

        if self.sensitive_data_detected:
            self.should_store = False

        if self.importance_score < 4:
            self.should_store = False

        if self.should_store and self.memory_type is None:
            raise ValueError("memory_type is required when should_store is true")

        if primary_intent in ACTION_REQUIRED_INTENTS:
            self.requires_action = True

        if self.action_type is None:
            self.action_type = DEFAULT_ACTION_BY_INTENT.get(primary_intent)

        expected_targets = RETRIEVAL_INTENT_TARGETS.get(primary_intent)
        if expected_targets:
            self.requires_retrieval = True
            self.retrieval_targets = list(
                dict.fromkeys([*self.retrieval_targets, *expected_targets])
            )

        if self.requires_retrieval and not self.retrieval_targets:
            raise ValueError(
                "retrieval_targets are required when requires_retrieval is true"
            )

        if self.requires_action and self.action_type is None:
            raise ValueError("action_type is required when requires_action is true")

        return self
