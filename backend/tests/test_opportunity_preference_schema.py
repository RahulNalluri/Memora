from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from backend.app.schemas.opportunity_preference import (
    OpportunityPreferenceRead,
    OpportunityPreferenceUpsertRequest,
)


def test_preference_normalizes_lists_and_locations() -> None:
    request = OpportunityPreferenceUpsertRequest(
        age_group=" 21_24 ",
        career_stage=" STUDENT ",
        interests=["JOBS", "jobs", "internships"],
        preferred_locations=[" Hyderabad ", "hyderabad", "Remote India"],
        work_mode=" REMOTE ",
    )

    assert request.age_group == "21_24"
    assert request.career_stage == "student"
    assert request.interests == ["jobs", "internships"]
    assert request.preferred_locations == ["Hyderabad", "Remote India"]
    assert request.work_mode == "remote"


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("age_group", "teenager"),
        ("career_stage", "beginner"),
        ("work_mode", "home"),
        ("interests", ["random"]),
    ],
)
def test_preference_rejects_invalid_values(field_name: str, value) -> None:
    with pytest.raises(ValidationError):
        OpportunityPreferenceUpsertRequest(**{field_name: value})


def test_read_model_presents_timestamps_in_ist() -> None:
    value = OpportunityPreferenceRead(
        id=1,
        user_id=1,
        age_group="21_24",
        career_stage="student",
        interests=["internships"],
        preferred_locations=[],
        work_mode="any",
        enabled=True,
        created_at=datetime(2026, 7, 24, tzinfo=timezone.utc),
        updated_at=datetime(2026, 7, 24, tzinfo=timezone.utc),
    )

    assert value.created_at.utcoffset() == timedelta(hours=5, minutes=30)

