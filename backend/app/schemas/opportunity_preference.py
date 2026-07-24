from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.core.datetime import to_india_time


class OpportunityAgeGroup(StrEnum):
    UNDER_18 = "under_18"
    AGE_18_20 = "18_20"
    AGE_21_24 = "21_24"
    AGE_25_34 = "25_34"
    AGE_35_44 = "35_44"
    AGE_45_PLUS = "45_plus"
    PREFER_NOT_TO_SAY = "prefer_not_to_say"


class OpportunityCareerStage(StrEnum):
    STUDENT = "student"
    RECENT_GRADUATE = "recent_graduate"
    EARLY_CAREER = "early_career"
    EXPERIENCED = "experienced"
    CAREER_SWITCHER = "career_switcher"
    ANY = "any"


class OpportunityInterest(StrEnum):
    INTERNSHIPS = "internships"
    JOBS = "jobs"
    BUSINESS = "business"
    HACKATHONS = "hackathons"
    SCHOLARSHIPS = "scholarships"
    FELLOWSHIPS = "fellowships"
    APPRENTICESHIPS = "apprenticeships"
    COMPETITIONS = "competitions"
    OFFERS = "offers"


class OpportunityWorkMode(StrEnum):
    ANY = "any"
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"


class OpportunityPreferenceUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)

    age_group: OpportunityAgeGroup | None = None
    career_stage: OpportunityCareerStage = OpportunityCareerStage.ANY
    interests: list[OpportunityInterest] = Field(default_factory=list)
    preferred_locations: list[str] = Field(default_factory=list, max_length=10)
    work_mode: OpportunityWorkMode = OpportunityWorkMode.ANY
    enabled: bool = True

    @field_validator("age_group", "career_stage", "work_mode", mode="before")
    @classmethod
    def normalize_enum_text(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("interests", mode="before")
    @classmethod
    def normalize_interests(cls, value):
        if not isinstance(value, list):
            return value
        return list(
            dict.fromkeys(
                item.strip().lower() if isinstance(item, str) else item
                for item in value
            )
        )

    @field_validator("preferred_locations")
    @classmethod
    def normalize_locations(cls, value: list[str]) -> list[str]:
        normalized = []
        for location in value:
            cleaned = " ".join(location.strip().split())
            if not cleaned:
                raise ValueError("Preferred locations cannot be empty.")
            if len(cleaned) > 80:
                raise ValueError(
                    "Preferred locations cannot exceed 80 characters."
                )
            if cleaned.casefold() not in {
                item.casefold() for item in normalized
            }:
                normalized.append(cleaned)
        return normalized


class OpportunityPreferenceRead(OpportunityPreferenceUpsertRequest):
    model_config = ConfigDict(
        from_attributes=True,
        extra="forbid",
        use_enum_values=True,
    )

    id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def present_timestamps_in_ist(cls, value: datetime) -> datetime:
        return to_india_time(value)
