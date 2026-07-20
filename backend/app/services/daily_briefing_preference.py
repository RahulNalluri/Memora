from __future__ import annotations

import logging
from datetime import datetime, time, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from backend.app.core.config import get_settings
from backend.app.core.datetime import (
    INDIA_TIMEZONE,
    to_utc,
    to_utc_naive,
    utc_now,
)
from backend.app.db.models import (
    DailyBriefingPreference,
    EmailAccount,
)
from backend.app.schemas.daily_briefing_preference import (
    DailyBriefingNotificationChannel,
    DailyBriefingPreferenceCreateRequest,
    DailyBriefingPreferenceRead,
    DailyBriefingPreferenceUpdateRequest,
    DailyBriefingScheduleType,
)


logger = logging.getLogger(__name__)


class DailyBriefingPreferenceServiceError(Exception):
    pass


class InvalidDailyBriefingPreferenceError(
    DailyBriefingPreferenceServiceError
):
    pass


class DailyBriefingPreferenceNotFoundError(
    DailyBriefingPreferenceServiceError
):
    pass


class DuplicateDailyBriefingPreferenceError(
    DailyBriefingPreferenceServiceError
):
    pass


class InvalidDailyBriefingEmailAccountError(
    DailyBriefingPreferenceServiceError
):
    pass


class DailyBriefingPreferenceService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def create_preference(
        self,
        *,
        delivery_time: time,
        timezone: str = "Asia/Kolkata",
        schedule_type: str | DailyBriefingScheduleType = "daily",
        enabled: bool = True,
        notification_channel: (
            str | DailyBriefingNotificationChannel
        ) = "in_app",
        selected_email_account_ids: list[int] | None = None,
        user_id: int | None = None,
        reference_time: datetime | None = None,
    ) -> DailyBriefingPreference:
        resolved_user_id = self._user_id(user_id)

        if self.get_preference(user_id=resolved_user_id) is not None:
            raise DuplicateDailyBriefingPreferenceError(
                "Daily briefing preferences already exist for this user."
            )

        try:
            request = DailyBriefingPreferenceCreateRequest(
                delivery_time=delivery_time,
                timezone=timezone,
                schedule_type=schedule_type,
                enabled=enabled,
                notification_channel=notification_channel,
                selected_email_account_ids=(
                    selected_email_account_ids or []
                ),
            )
        except ValidationError as error:
            raise InvalidDailyBriefingPreferenceError(
                f"Invalid daily briefing preferences: {error}"
            ) from error

        accounts = self._load_selected_accounts(
            account_ids=request.selected_email_account_ids,
            user_id=resolved_user_id,
        )
        preference = DailyBriefingPreference(
            user_id=resolved_user_id,
            delivery_time=request.delivery_time,
            timezone=request.timezone,
            schedule_type=request.schedule_type,
            enabled=request.enabled,
            notification_channel=request.notification_channel,
            next_run_at=(
                self.calculate_next_run(
                    delivery_time=request.delivery_time,
                    schedule_type=request.schedule_type,
                    reference_time=reference_time,
                )
                if request.enabled
                else None
            ),
            selected_email_accounts=accounts,
        )

        return self._save(preference, created=True)

    def get_preference(
        self,
        *,
        user_id: int | None = None,
    ) -> DailyBriefingPreference | None:
        resolved_user_id = self._user_id(user_id)
        statement = (
            select(DailyBriefingPreference)
            .options(
                selectinload(
                    DailyBriefingPreference.selected_email_accounts
                )
            )
            .where(
                DailyBriefingPreference.user_id == resolved_user_id
            )
        )
        return self.db.scalar(statement)

    def update_preference(
        self,
        *,
        delivery_time: time | None = None,
        timezone: str | None = None,
        schedule_type: str | DailyBriefingScheduleType | None = None,
        enabled: bool | None = None,
        notification_channel: (
            str | DailyBriefingNotificationChannel | None
        ) = None,
        selected_email_account_ids: list[int] | None = None,
        user_id: int | None = None,
        reference_time: datetime | None = None,
    ) -> DailyBriefingPreference:
        resolved_user_id = self._user_id(user_id)
        preference = self._get_required_preference(
            user_id=resolved_user_id
        )
        payload = {
            key: value
            for key, value in {
                "delivery_time": delivery_time,
                "timezone": timezone,
                "schedule_type": schedule_type,
                "enabled": enabled,
                "notification_channel": notification_channel,
                "selected_email_account_ids": (
                    selected_email_account_ids
                ),
            }.items()
            if value is not None
        }

        try:
            request = DailyBriefingPreferenceUpdateRequest(**payload)
        except ValidationError as error:
            raise InvalidDailyBriefingPreferenceError(
                f"Invalid daily briefing preferences: {error}"
            ) from error

        schedule_changed = bool(
            {
                "delivery_time",
                "timezone",
                "schedule_type",
                "enabled",
            }
            & request.model_fields_set
        )

        for field_name in (
            "delivery_time",
            "timezone",
            "schedule_type",
            "enabled",
            "notification_channel",
        ):
            if field_name in request.model_fields_set:
                setattr(preference, field_name, getattr(request, field_name))

        if "selected_email_account_ids" in request.model_fields_set:
            preference.selected_email_accounts = (
                self._load_selected_accounts(
                    account_ids=request.selected_email_account_ids or [],
                    user_id=resolved_user_id,
                )
            )

        if schedule_changed:
            preference.next_run_at = (
                self.calculate_next_run(
                    delivery_time=preference.delivery_time,
                    schedule_type=preference.schedule_type,
                    reference_time=reference_time,
                )
                if preference.enabled
                else None
            )

        return self._save(preference, created=False)

    def pause_preference(
        self,
        *,
        user_id: int | None = None,
    ) -> DailyBriefingPreference:
        preference = self._get_required_preference(
            user_id=self._user_id(user_id)
        )

        if not preference.enabled and preference.next_run_at is None:
            return preference

        preference.enabled = False
        preference.next_run_at = None
        return self._save(preference, created=False)

    def resume_preference(
        self,
        *,
        user_id: int | None = None,
        reference_time: datetime | None = None,
    ) -> DailyBriefingPreference:
        preference = self._get_required_preference(
            user_id=self._user_id(user_id)
        )
        preference.enabled = True
        preference.next_run_at = self.calculate_next_run(
            delivery_time=preference.delivery_time,
            schedule_type=preference.schedule_type,
            reference_time=reference_time,
        )
        return self._save(preference, created=False)

    def mark_generated(
        self,
        *,
        generated_at: datetime | None = None,
        user_id: int | None = None,
    ) -> DailyBriefingPreference:
        preference = self._get_required_preference(
            user_id=self._user_id(user_id)
        )
        resolved_generated_at = generated_at or utc_now()
        preference.last_generated_at = to_utc_naive(
            resolved_generated_at
        )
        preference.next_run_at = (
            self.calculate_next_run(
                delivery_time=preference.delivery_time,
                schedule_type=preference.schedule_type,
                reference_time=resolved_generated_at,
            )
            if preference.enabled
            else None
        )
        return self._save(preference, created=False)

    def list_due_preferences(
        self,
        *,
        execution_time: datetime | None = None,
        after_preference_id: int | None = None,
        limit: int = 100,
    ) -> list[DailyBriefingPreference]:
        normalized_limit = max(1, min(limit, 1000))
        due_at = to_utc_naive(execution_time or utc_now())
        statement = (
            select(DailyBriefingPreference)
            .options(
                selectinload(
                    DailyBriefingPreference.selected_email_accounts
                )
            )
            .where(
                DailyBriefingPreference.enabled.is_(True),
                DailyBriefingPreference.next_run_at.is_not(None),
                DailyBriefingPreference.next_run_at <= due_at,
            )
            .order_by(DailyBriefingPreference.id.asc())
            .limit(normalized_limit)
        )

        if after_preference_id is not None:
            statement = statement.where(
                DailyBriefingPreference.id > after_preference_id
            )

        return list(self.db.scalars(statement).all())

    def calculate_next_run(
        self,
        *,
        delivery_time: time,
        schedule_type: str | DailyBriefingScheduleType,
        reference_time: datetime | None = None,
    ) -> datetime:
        try:
            request = DailyBriefingPreferenceCreateRequest(
                delivery_time=delivery_time,
                timezone="Asia/Kolkata",
                schedule_type=schedule_type,
            )
        except ValidationError as error:
            raise InvalidDailyBriefingPreferenceError(
                f"Invalid daily briefing schedule: {error}"
            ) from error

        resolved_reference = to_utc(reference_time or utc_now())
        local_reference = resolved_reference.astimezone(INDIA_TIMEZONE)
        candidate_date = local_reference.date()

        while True:
            candidate = datetime.combine(
                candidate_date,
                request.delivery_time,
                tzinfo=INDIA_TIMEZONE,
            )
            is_weekday = candidate.weekday() < 5
            schedule_allows_date = (
                request.schedule_type
                == DailyBriefingScheduleType.DAILY.value
                or is_weekday
            )

            if schedule_allows_date and candidate > local_reference:
                return to_utc_naive(candidate)

            candidate_date += timedelta(days=1)

    def to_read_model(
        self,
        preference: DailyBriefingPreference,
    ) -> DailyBriefingPreferenceRead:
        return DailyBriefingPreferenceRead.model_validate(preference)

    def _load_selected_accounts(
        self,
        *,
        account_ids: list[int],
        user_id: int,
    ) -> list[EmailAccount]:
        if not account_ids:
            return []

        statement = select(EmailAccount).where(
            EmailAccount.id.in_(account_ids),
            EmailAccount.user_id == user_id,
        )
        accounts = list(self.db.scalars(statement).all())
        accounts_by_id = {account.id: account for account in accounts}

        if set(accounts_by_id) != set(account_ids):
            raise InvalidDailyBriefingEmailAccountError(
                "One or more selected Gmail accounts were not found "
                "for this user."
            )

        non_gmail_ids = [
            account.id
            for account in accounts
            if account.provider != "gmail"
        ]
        if non_gmail_ids:
            raise InvalidDailyBriefingEmailAccountError(
                "Daily briefings currently support Gmail accounts only."
            )

        inactive_ids = [
            account.id
            for account in accounts
            if account.status != "active"
        ]
        if inactive_ids:
            raise InvalidDailyBriefingEmailAccountError(
                "Selected Gmail accounts must be active."
            )

        return [accounts_by_id[account_id] for account_id in account_ids]

    def _get_required_preference(
        self,
        *,
        user_id: int,
    ) -> DailyBriefingPreference:
        preference = self.get_preference(user_id=user_id)

        if preference is None:
            raise DailyBriefingPreferenceNotFoundError(
                "Daily briefing preferences were not found for this user."
            )

        return preference

    def _save(
        self,
        preference: DailyBriefingPreference,
        *,
        created: bool,
    ) -> DailyBriefingPreference:
        try:
            self.db.add(preference)
            self.db.commit()
            self.db.refresh(preference)

            logger.info(
                "Daily briefing preferences saved",
                extra={
                    "preference_id": preference.id,
                    "user_id": preference.user_id,
                    "created": created,
                    "enabled": preference.enabled,
                    "next_run_at": (
                        preference.next_run_at.isoformat()
                        if preference.next_run_at is not None
                        else None
                    ),
                },
            )
            return preference
        except IntegrityError as error:
            self.db.rollback()

            if created:
                raise DuplicateDailyBriefingPreferenceError(
                    "Daily briefing preferences already exist for this user."
                ) from error

            raise InvalidDailyBriefingPreferenceError(
                "Daily briefing preferences violate a database constraint."
            ) from error
        except Exception:
            self.db.rollback()
            raise

    def _user_id(self, user_id: int | None) -> int:
        return (
            user_id
            if user_id is not None
            else self.settings.default_user_id
        )
