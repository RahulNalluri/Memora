from __future__ import annotations

import logging
import re
from collections.abc import Sequence

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.db.models import EmailMessage, OpportunityPreference
from backend.app.schemas.opportunity_preference import (
    OpportunityPreferenceRead,
    OpportunityPreferenceUpsertRequest,
)


logger = logging.getLogger(__name__)

AGE_GROUP_BOUNDS = {
    "under_18": (0, 17),
    "18_20": (18, 20),
    "21_24": (21, 24),
    "25_34": (25, 34),
    "35_44": (35, 44),
    "45_plus": (45, 120),
}
INTEREST_TERMS = {
    "internships": ("internship", "intern"),
    "jobs": ("job", "hiring", "vacancy", "career", "role"),
    "business": (
        "business",
        "startup",
        "founder",
        "entrepreneur",
        "funding",
        "investment",
    ),
    "hackathons": ("hackathon",),
    "scholarships": ("scholarship",),
    "fellowships": ("fellowship",),
    "apprenticeships": ("apprenticeship", "apprentice"),
    "competitions": ("competition", "coding challenge", "hiring challenge"),
    "offers": ("discount", "coupon", "cashback", "special offer", "sale"),
}
CAREER_STAGE_TERMS = {
    "student": ("student", "undergraduate", "college", "campus"),
    "recent_graduate": ("recent graduate", "graduate", "fresher"),
    "early_career": ("entry level", "entry-level", "junior", "0-2 years"),
    "experienced": ("experienced", "senior", "lead", "manager"),
    "career_switcher": ("career switch", "returnship", "reskilling"),
}
AGE_RANGE_PATTERN = re.compile(
    r"\b(?:age(?:d)?\s*)?(\d{1,2})\s*(?:-|to|\u2013)\s*(\d{1,2})\b",
    re.IGNORECASE,
)
MAX_AGE_PATTERN = re.compile(
    r"\b(?:under|below|up to|max(?:imum)? age)\s*(\d{1,2})\b",
    re.IGNORECASE,
)
MIN_AGE_PATTERN = re.compile(
    r"\b(?:above|over|minimum age)\s*(\d{1,2})\b",
    re.IGNORECASE,
)
SUBJECT_PREFIX_PATTERN = re.compile(
    r"^(?:(?:re|fw|fwd)\s*:\s*)+",
    re.IGNORECASE,
)
WHITESPACE_PATTERN = re.compile(r"\s+")


class OpportunityPreferenceServiceError(Exception):
    pass


class InvalidOpportunityPreferenceError(OpportunityPreferenceServiceError):
    pass


class OpportunityPreferenceService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = get_settings()

    def get_preference(
        self,
        *,
        user_id: int | None = None,
    ) -> OpportunityPreference | None:
        resolved_user_id = self._user_id(user_id)
        return self.db.scalar(
            select(OpportunityPreference).where(
                OpportunityPreference.user_id == resolved_user_id
            )
        )

    def upsert_preference(
        self,
        *,
        age_group: str | None = None,
        career_stage: str = "any",
        interests: list[str] | None = None,
        preferred_locations: list[str] | None = None,
        work_mode: str = "any",
        enabled: bool = True,
        user_id: int | None = None,
    ) -> OpportunityPreference:
        resolved_user_id = self._user_id(user_id)
        try:
            request = OpportunityPreferenceUpsertRequest(
                age_group=age_group,
                career_stage=career_stage,
                interests=interests or [],
                preferred_locations=preferred_locations or [],
                work_mode=work_mode,
                enabled=enabled,
            )
        except ValidationError as error:
            raise InvalidOpportunityPreferenceError(
                f"Invalid opportunity preferences: {error}"
            ) from error

        preference = self.get_preference(user_id=resolved_user_id)
        created = preference is None
        if preference is None:
            preference = OpportunityPreference(user_id=resolved_user_id)

        for field_name in (
            "age_group",
            "career_stage",
            "interests",
            "preferred_locations",
            "work_mode",
            "enabled",
        ):
            setattr(preference, field_name, getattr(request, field_name))

        try:
            self.db.add(preference)
            self.db.commit()
            self.db.refresh(preference)
        except IntegrityError as error:
            self.db.rollback()
            raise InvalidOpportunityPreferenceError(
                "Opportunity preferences violate a database constraint."
            ) from error
        except Exception:
            self.db.rollback()
            raise

        logger.info(
            "Opportunity preferences saved",
            extra={
                "preference_id": preference.id,
                "user_id": preference.user_id,
                "created": created,
                "enabled": preference.enabled,
            },
        )
        return preference

    def delete_preference(self, *, user_id: int | None = None) -> bool:
        preference = self.get_preference(user_id=user_id)
        if preference is None:
            return False

        self.db.delete(preference)
        self.db.commit()
        logger.info(
            "Opportunity preferences deleted",
            extra={"user_id": preference.user_id},
        )
        return True

    def rank_messages(
        self,
        messages: Sequence[EmailMessage],
        *,
        user_id: int | None = None,
    ) -> list[EmailMessage]:
        preference = self.get_preference(user_id=user_id)
        if preference is None or not preference.enabled:
            return list(messages)

        indexed_messages = list(enumerate(messages))
        indexed_messages.sort(
            key=lambda item: (
                -self.relevance_score(item[1], preference),
                item[0],
            )
        )
        return [message for _, message in indexed_messages]

    def select_daily_briefing_messages(
        self,
        messages: Sequence[EmailMessage],
        *,
        user_id: int | None = None,
    ) -> list[EmailMessage]:
        preference = self.get_preference(user_id=user_id)
        candidates = list(messages)

        if preference is not None and preference.enabled:
            if preference.interests:
                candidates = [
                    message
                    for message in candidates
                    if self.matching_interests(message, preference)
                ]

            candidates = [
                message
                for message in candidates
                if self._age_relevance_score(
                    text=self._searchable_text(message),
                    age_group=preference.age_group,
                )
                >= 0
            ]

        ranked = self._rank_with_preference(candidates, preference)
        return self._deduplicate_messages(ranked)

    def matching_interests(
        self,
        message: EmailMessage,
        preference: OpportunityPreference | None,
    ) -> list[str]:
        if preference is None or not preference.enabled:
            return []

        searchable_text = self._searchable_text(message)
        return [
            interest
            for interest in preference.interests or []
            if any(
                term in searchable_text
                for term in INTEREST_TERMS.get(interest, ())
            )
        ]

    def selection_reason(
        self,
        message: EmailMessage,
        preference: OpportunityPreference | None,
    ) -> str:
        matched_interests = self.matching_interests(message, preference)
        if matched_interests:
            labels = [interest.replace("_", " ") for interest in matched_interests]
            if len(labels) == 1:
                return f"Matches your {labels[0]} preference."
            return f"Matches your {', '.join(labels[:-1])} and {labels[-1]} preferences."

        if message.importance_reason:
            return message.importance_reason
        if message.is_action_required:
            return "This email asks you to take action."
        if message.importance_score >= 7:
            return "This email has a high importance score."
        return "This email is relevant to your morning briefing."

    def relevance_score(
        self,
        message: EmailMessage,
        preference: OpportunityPreference,
    ) -> int:
        searchable_text = self._searchable_text(message)
        score = 0

        for interest in preference.interests or []:
            if any(
                term in searchable_text
                for term in INTEREST_TERMS.get(interest, ())
            ):
                score += 5

        if preference.career_stage != "any" and any(
            term in searchable_text
            for term in CAREER_STAGE_TERMS.get(
                preference.career_stage,
                (),
            )
        ):
            score += 3

        if preference.work_mode != "any" and (
            preference.work_mode in searchable_text
        ):
            score += 2

        if any(
            location.casefold() in searchable_text
            for location in preference.preferred_locations or []
        ):
            score += 2

        score += self._age_relevance_score(
            text=searchable_text,
            age_group=preference.age_group,
        )
        return score

    def _rank_with_preference(
        self,
        messages: Sequence[EmailMessage],
        preference: OpportunityPreference | None,
    ) -> list[EmailMessage]:
        if preference is None or not preference.enabled:
            return list(messages)

        indexed_messages = list(enumerate(messages))
        indexed_messages.sort(
            key=lambda item: (
                -self.relevance_score(item[1], preference),
                item[0],
            )
        )
        return [message for _, message in indexed_messages]

    def _deduplicate_messages(
        self,
        messages: Sequence[EmailMessage],
    ) -> list[EmailMessage]:
        selected: list[EmailMessage] = []
        seen: set[tuple[str, ...]] = set()

        for message in messages:
            key = self._message_deduplication_key(message)
            if key in seen:
                continue
            seen.add(key)
            selected.append(message)

        return selected

    def _message_deduplication_key(
        self,
        message: EmailMessage,
    ) -> tuple[str, ...]:
        if message.thread_id:
            return (
                "thread",
                str(message.email_account_id),
                message.thread_id.strip().casefold(),
            )

        subject = SUBJECT_PREFIX_PATTERN.sub("", message.subject).casefold()
        normalized_subject = WHITESPACE_PATTERN.sub(" ", subject).strip()
        return (
            "subject",
            str(message.email_account_id),
            message.sender_email.strip().casefold(),
            normalized_subject,
        )

    def _searchable_text(self, message: EmailMessage) -> str:
        return " ".join(
            value
            for value in (
                message.subject,
                message.summary,
                message.snippet,
                message.importance_reason,
            )
            if value
        ).casefold()

    def to_read_model(
        self,
        preference: OpportunityPreference,
    ) -> OpportunityPreferenceRead:
        return OpportunityPreferenceRead.model_validate(preference)

    def _age_relevance_score(
        self,
        *,
        text: str,
        age_group: str | None,
    ) -> int:
        preferred_bounds = AGE_GROUP_BOUNDS.get(age_group or "")
        if preferred_bounds is None:
            return 0

        stated_bounds = self._stated_age_bounds(text)
        if stated_bounds is None:
            return 0

        preferred_min, preferred_max = preferred_bounds
        stated_min, stated_max = stated_bounds
        overlaps = preferred_min <= stated_max and stated_min <= preferred_max
        return 4 if overlaps else -4

    def _stated_age_bounds(self, text: str) -> tuple[int, int] | None:
        range_match = AGE_RANGE_PATTERN.search(text)
        if range_match:
            lower, upper = sorted(map(int, range_match.groups()))
            if 0 < lower <= 120 and 0 < upper <= 120:
                return lower, upper

        max_match = MAX_AGE_PATTERN.search(text)
        if max_match:
            upper = int(max_match.group(1))
            if 0 < upper <= 120:
                return 0, upper

        min_match = MIN_AGE_PATTERN.search(text)
        if min_match:
            lower = int(min_match.group(1))
            if 0 < lower <= 120:
                return lower, 120

        return None

    def _user_id(self, user_id: int | None) -> int:
        return user_id or self.settings.default_user_id
