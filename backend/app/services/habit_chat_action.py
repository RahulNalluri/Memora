from __future__ import annotations

import logging
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from backend.app.schemas.habit import HabitCreateRequest
from backend.app.schemas.memory_extraction import MemoryExtractionResult
from backend.app.services.habit import HabitService

logger = logging.getLogger(__name__)

DEFAULT_CLARIFICATION_QUESTION = (
    "Please clarify how often you want to perform this habit."
)

HABIT_METADATA_FIELDS = {
    "title",
    "description",
    "frequency",
    "schedule_mode",
    "target_count",
    "days_of_week",
    "day_of_month",
    "monthly_overflow_policy",
    "start_date",
    "end_date",
    "timezone",
    "reminder_times",
}

REQUIRED_HABIT_METADATA_FIELDS = {
    "title",
    "frequency",
    "schedule_mode",
    "target_count",
}


class HabitChatActionServiceError(Exception):
    pass


class InvalidHabitChatExtractionError(
    HabitChatActionServiceError
):
    pass


class InvalidHabitChatTimezoneError(
    HabitChatActionServiceError
):
    pass


@dataclass(frozen=True, slots=True)
class HabitChatActionResult:
    created_habit_id: int | None = None
    clarification_question: str | None = None

    def __post_init__(self) -> None:
        has_habit = self.created_habit_id is not None
        has_clarification = self.clarification_question is not None

        if has_habit == has_clarification:
            raise ValueError(
                "Habit chat result must contain either a created habit "
                "or a clarification question."
            )

    @property
    def created(self) -> bool:
        return self.created_habit_id is not None


class HabitChatActionService:
    def __init__(
        self,
        *,
        habit_service: HabitService,
        default_timezone: str = "UTC",
    ) -> None:
        self.habit_service = habit_service
        self.default_timezone = self._validate_default_timezone(
            default_timezone
        )

    def create_from_extraction(
        self,
        *,
        extraction: MemoryExtractionResult | None,
        source_message_id: int,
        source_memory_id: int | None,
        user_id: int,
    ) -> HabitChatActionResult:
        if extraction is None:
            return self._clarification_result()

        if extraction.memory_type != "habit":
            raise InvalidHabitChatExtractionError(
                "Habit creation requires a habit memory extraction."
            )

        metadata = dict(extraction.metadata or {})
        clarification_question = self._clarification_question(
            metadata.get("clarification_question")
        )

        if metadata.get("habit_creation_ready") is not True:
            return self._clarification_result(
                clarification_question
            )

        missing_fields = sorted(
            field_name
            for field_name in REQUIRED_HABIT_METADATA_FIELDS
            if (
                field_name not in metadata
                or metadata[field_name] is None
                or metadata[field_name] == ""
            )
        )

        if missing_fields:
            logger.warning(
                "Habit extraction missing required metadata",
                extra={
                    "missing_fields": missing_fields,
                    "user_id": user_id,
                },
            )
            return self._clarification_result(
                clarification_question
            )

        request_data = {
            field_name: metadata[field_name]
            for field_name in HABIT_METADATA_FIELDS
            if (
                field_name in metadata
                and metadata[field_name] is not None
            )
        }

        request_data.setdefault(
            "description",
            extraction.summary,
        )
        request_data["timezone"] = (
            request_data.get("timezone")
            or self.default_timezone
        )
        request_data["source_message_id"] = source_message_id
        request_data["source_memory_id"] = source_memory_id
        request_data["habit_metadata"] = {
            "source": "chat",
            "extraction_intent": extraction.intent,
            "extraction_confidence": extraction.confidence_score,
        }

        try:
            request = HabitCreateRequest(**request_data)
        except ValidationError as error:
            validation_errors = error.errors()
            first_error_message = (
                validation_errors[0].get(
                    "msg",
                    "Unknown validation error",
                )
                if validation_errors
                else "Unknown validation error"
            )

            logger.warning(
                "Habit extraction failed deterministic validation",
                extra={
                    "user_id": user_id,
                    "validation_error_count": error.error_count(),
                    "first_validation_error": first_error_message,
                },
            )

            return self._clarification_result(
                clarification_question
            )

        habit = self.habit_service.create_habit(
            title=request.title,
            description=request.description,
            frequency=request.frequency,
            schedule_mode=request.schedule_mode,
            target_count=request.target_count,
            days_of_week=request.days_of_week,
            day_of_month=request.day_of_month,
            monthly_overflow_policy=request.monthly_overflow_policy,
            start_date=request.start_date,
            end_date=request.end_date,
            timezone=request.timezone,
            reminder_times=request.reminder_times,
            source_message_id=request.source_message_id,
            source_memory_id=request.source_memory_id,
            habit_metadata=request.habit_metadata,
            user_id=user_id,
        )

        logger.info(
            "Habit created from chat extraction",
            extra={
                "habit_id": habit.id,
                "user_id": user_id,
                "source_message_id": source_message_id,
                "source_memory_id": source_memory_id,
            },
        )

        return HabitChatActionResult(
            created_habit_id=habit.id,
        )

    def _clarification_result(
        self,
        question: str | None = None,
    ) -> HabitChatActionResult:
        return HabitChatActionResult(
            clarification_question=(
                question or DEFAULT_CLARIFICATION_QUESTION
            ),
        )

    def _clarification_question(
        self,
        value: object,
    ) -> str | None:
        if not isinstance(value, str):
            return None

        question = value.strip()

        if not question:
            return None

        return question[:500]

    def _validate_default_timezone(
        self,
        value: str,
    ) -> str:
        timezone_name = value.strip()

        try:
            ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError as error:
            raise InvalidHabitChatTimezoneError(
                f"Unknown habit chat default timezone: {timezone_name}"
            ) from error

        return timezone_name