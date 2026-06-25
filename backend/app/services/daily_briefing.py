from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import DailyBriefing
from backend.app.schemas.daily_briefing import (
    DailyBriefingCreateRequest,
    DailyBriefingRead,
    DailyBriefingSection,
    DailyBriefingStatus,
)

logger = logging.getLogger(__name__)

ALLOWED_DAILY_BRIEFING_TRANSITIONS = {
    DailyBriefingStatus.DRAFT: {
        DailyBriefingStatus.GENERATED,
        DailyBriefingStatus.FAILED,
        DailyBriefingStatus.ARCHIVED,
    },
    DailyBriefingStatus.FAILED: {
        DailyBriefingStatus.GENERATED,
        DailyBriefingStatus.ARCHIVED,
    },
    DailyBriefingStatus.GENERATED: {
        DailyBriefingStatus.ARCHIVED,
    },
    DailyBriefingStatus.ARCHIVED: set(),
}


class DailyBriefingServiceError(Exception):
    pass


class InvalidDailyBriefingDataError(DailyBriefingServiceError):
    pass


class InvalidDailyBriefingStatusError(DailyBriefingServiceError):
    pass


class InvalidDailyBriefingTransitionError(DailyBriefingServiceError):
    pass


class DailyBriefingNotFoundError(DailyBriefingServiceError):
    pass


class DuplicateDailyBriefingError(DailyBriefingServiceError):
    pass


class DailyBriefingService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_draft(
        self,
        *,
        briefing_date: date,
        title: str = "Daily Briefing",
        sections: list[DailyBriefingSection] | None = None,
        source_counts: dict[str, int] | None = None,
        briefing_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> DailyBriefing:
        resolved_user_id = user_id or self.settings.default_user_id

        if self.get_by_date(
            briefing_date=briefing_date,
            user_id=resolved_user_id,
            include_archived=True,
        ) is not None:
            raise DuplicateDailyBriefingError(
                f"Daily briefing already exists for {briefing_date.isoformat()}."
            )

        try:
            request = DailyBriefingCreateRequest(
                briefing_date=briefing_date,
                title=title,
                sections=sections or [],
                status=DailyBriefingStatus.DRAFT,
                source_counts=source_counts or {},
                briefing_metadata=briefing_metadata or {},
            )
        except ValidationError as error:
            raise InvalidDailyBriefingDataError(
                f"Invalid daily briefing data: {error}"
            ) from error

        briefing = DailyBriefing(
            user_id=resolved_user_id,
            briefing_date=request.briefing_date,
            title=request.title,
            status=DailyBriefingStatus.DRAFT.value,
            sections=self._serialize_sections(request.sections),
            generated_text=None,
            source_counts=dict(request.source_counts),
            briefing_metadata=dict(request.briefing_metadata),
            generated_at=None,
            archived_at=None,
            error_message=None,
        )

        return self._save_new_briefing(briefing)

    def get_briefing(
        self,
        *,
        briefing_id: int,
        user_id: int | None = None,
        include_archived: bool = False,
    ) -> DailyBriefing | None:
        resolved_user_id = user_id or self.settings.default_user_id

        query = self.db.query(DailyBriefing).filter(
            DailyBriefing.id == briefing_id,
            DailyBriefing.user_id == resolved_user_id,
        )

        if not include_archived:
            query = query.filter(
                DailyBriefing.status != DailyBriefingStatus.ARCHIVED.value
            )

        return query.first()

    def get_by_date(
        self,
        *,
        briefing_date: date,
        user_id: int | None = None,
        include_archived: bool = False,
    ) -> DailyBriefing | None:
        resolved_user_id = user_id or self.settings.default_user_id

        query = self.db.query(DailyBriefing).filter(
            DailyBriefing.user_id == resolved_user_id,
            DailyBriefing.briefing_date == briefing_date,
        )

        if not include_archived:
            query = query.filter(
                DailyBriefing.status != DailyBriefingStatus.ARCHIVED.value
            )

        return query.first()

    def list_briefings(
        self,
        *,
        status: str | DailyBriefingStatus | None = None,
        include_archived: bool = False,
        limit: int = 30,
        user_id: int | None = None,
    ) -> list[DailyBriefing]:
        resolved_user_id = user_id or self.settings.default_user_id
        normalized_limit = self._normalize_limit(limit)

        query = self.db.query(DailyBriefing).filter(
            DailyBriefing.user_id == resolved_user_id
        )

        if status is not None:
            normalized_status = self._normalize_status(status)
            query = query.filter(DailyBriefing.status == normalized_status.value)
        elif not include_archived:
            query = query.filter(
                DailyBriefing.status != DailyBriefingStatus.ARCHIVED.value
            )

        return (
            query.order_by(
                DailyBriefing.briefing_date.desc(),
                DailyBriefing.id.desc(),
            )
            .limit(normalized_limit)
            .all()
        )

    def mark_generated(
        self,
        *,
        briefing_id: int,
        generated_text: str,
        sections: list[DailyBriefingSection] | None = None,
        source_counts: dict[str, int] | None = None,
        briefing_metadata: dict[str, Any] | None = None,
        user_id: int | None = None,
    ) -> DailyBriefing:
        briefing = self._get_required_briefing(
            briefing_id=briefing_id,
            user_id=user_id,
            include_archived=True,
        )
        self._validate_transition(
            current_status=briefing.status,
            next_status=DailyBriefingStatus.GENERATED,
        )

        cleaned_text = self._normalize_required_text(
            generated_text,
            field_name="generated_text",
        )
        now = self._utc_now()

        briefing.status = DailyBriefingStatus.GENERATED.value
        briefing.generated_text = cleaned_text
        briefing.generated_at = now
        briefing.error_message = None
        briefing.archived_at = None

        if sections is not None:
            briefing.sections = self._serialize_sections(sections)

        if source_counts is not None:
            briefing.source_counts = self._validate_source_counts(
                source_counts
            )

        if briefing_metadata is not None:
            briefing.briefing_metadata = dict(briefing_metadata)

        return self._commit_briefing(briefing)

    def mark_failed(
        self,
        *,
        briefing_id: int,
        error_message: str,
        user_id: int | None = None,
    ) -> DailyBriefing:
        briefing = self._get_required_briefing(
            briefing_id=briefing_id,
            user_id=user_id,
            include_archived=True,
        )
        self._validate_transition(
            current_status=briefing.status,
            next_status=DailyBriefingStatus.FAILED,
        )

        briefing.status = DailyBriefingStatus.FAILED.value
        briefing.error_message = self._normalize_required_text(
            error_message,
            field_name="error_message",
        )
        briefing.generated_text = None
        briefing.generated_at = None
        briefing.archived_at = None

        return self._commit_briefing(briefing)

    def archive_briefing(
        self,
        *,
        briefing_id: int,
        user_id: int | None = None,
    ) -> DailyBriefing:
        briefing = self._get_required_briefing(
            briefing_id=briefing_id,
            user_id=user_id,
            include_archived=True,
        )

        if briefing.status == DailyBriefingStatus.ARCHIVED.value:
            return briefing

        self._validate_transition(
            current_status=briefing.status,
            next_status=DailyBriefingStatus.ARCHIVED,
        )

        briefing.status = DailyBriefingStatus.ARCHIVED.value
        briefing.archived_at = self._utc_now()

        return self._commit_briefing(briefing)

    def to_read_model(self, briefing: DailyBriefing) -> DailyBriefingRead:
        return DailyBriefingRead.model_validate(briefing)

    def _save_new_briefing(
        self,
        briefing: DailyBriefing,
    ) -> DailyBriefing:
        try:
            self.db.add(briefing)
            self.db.commit()
            self.db.refresh(briefing)

            logger.info(
                "Daily briefing created",
                extra={
                    "briefing_id": briefing.id,
                    "briefing_date": briefing.briefing_date.isoformat(),
                    "user_id": briefing.user_id,
                },
            )

            return briefing

        except IntegrityError as error:
            self.db.rollback()

            if self._is_duplicate_error(error):
                raise DuplicateDailyBriefingError(
                    "Daily briefing already exists for this date."
                ) from error

            raise InvalidDailyBriefingDataError(
                "Daily briefing could not be saved because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def _commit_briefing(
        self,
        briefing: DailyBriefing,
    ) -> DailyBriefing:
        try:
            self.db.commit()
            self.db.refresh(briefing)

            logger.info(
                "Daily briefing updated",
                extra={
                    "briefing_id": briefing.id,
                    "status": briefing.status,
                    "user_id": briefing.user_id,
                },
            )

            return briefing

        except IntegrityError as error:
            self.db.rollback()

            raise InvalidDailyBriefingDataError(
                "Daily briefing could not be updated because a database "
                "constraint was violated."
            ) from error

        except Exception:
            self.db.rollback()
            raise

    def _get_required_briefing(
        self,
        *,
        briefing_id: int,
        user_id: int | None,
        include_archived: bool,
    ) -> DailyBriefing:
        briefing = self.get_briefing(
            briefing_id=briefing_id,
            user_id=user_id,
            include_archived=include_archived,
        )

        if briefing is None:
            raise DailyBriefingNotFoundError(
                f"Daily briefing not found: {briefing_id}"
            )

        return briefing

    def _serialize_sections(
        self,
        sections: list[DailyBriefingSection],
    ) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []

        for section in sections:
            if not isinstance(section, DailyBriefingSection):
                try:
                    section = DailyBriefingSection.model_validate(section)
                except ValidationError as error:
                    raise InvalidDailyBriefingDataError(
                        f"Invalid daily briefing section: {error}"
                    ) from error

            serialized.append(section.model_dump(mode="json"))

        return serialized

    def _validate_source_counts(
        self,
        source_counts: dict[str, int],
    ) -> dict[str, int]:
        try:
            request = DailyBriefingCreateRequest(
                briefing_date=date.today(),
                source_counts=source_counts,
            )
        except ValidationError as error:
            raise InvalidDailyBriefingDataError(
                f"Invalid source counts: {error}"
            ) from error

        return dict(request.source_counts)

    def _normalize_status(
        self,
        value: str | DailyBriefingStatus,
    ) -> DailyBriefingStatus:
        if isinstance(value, DailyBriefingStatus):
            return value

        normalized = value.strip().lower()

        try:
            return DailyBriefingStatus(normalized)
        except ValueError as error:
            raise InvalidDailyBriefingStatusError(
                f"Invalid daily briefing status: {value}"
            ) from error

    def _validate_transition(
        self,
        *,
        current_status: str,
        next_status: DailyBriefingStatus,
    ) -> None:
        normalized_current = self._normalize_status(current_status)

        if normalized_current == next_status:
            return

        allowed_next_statuses = ALLOWED_DAILY_BRIEFING_TRANSITIONS[
            normalized_current
        ]

        if next_status not in allowed_next_statuses:
            raise InvalidDailyBriefingTransitionError(
                f"Cannot transition daily briefing from "
                f"{normalized_current.value} to {next_status.value}."
            )

    def _normalize_limit(
        self,
        value: int,
    ) -> int:
        if value < 1:
            return 1

        if value > 100:
            return 100

        return value

    def _normalize_required_text(
        self,
        value: str,
        *,
        field_name: str,
    ) -> str:
        cleaned = value.strip()

        if not cleaned:
            raise InvalidDailyBriefingDataError(
                f"Daily briefing {field_name} cannot be empty."
            )

        return cleaned

    def _is_duplicate_error(
        self,
        error: IntegrityError,
    ) -> bool:
        message = str(error.orig).lower()

        return (
            "uq_daily_briefings_user_date" in message
            or (
                "unique constraint failed" in message
                and "daily_briefings.user_id" in message
                and "daily_briefings.briefing_date" in message
            )
        )

    def _utc_now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)