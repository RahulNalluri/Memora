from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.schemas.daily_briefing import (
    DailyBriefingSection,
    DailyBriefingSourceItem,
)
from backend.app.services.daily_briefing import (
    DailyBriefingNotFoundError,
    DailyBriefingService,
    DuplicateDailyBriefingError,
    InvalidDailyBriefingDataError,
    InvalidDailyBriefingStatusError,
    InvalidDailyBriefingTransitionError,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)

    testing_session = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    db = testing_session()
    seed_default_user(db)

    try:
        yield db
    finally:
        db.close()


def sample_sections() -> list[DailyBriefingSection]:
    return [
        DailyBriefingSection(
            section_type="tasks",
            title="Tasks",
            items=[
                DailyBriefingSourceItem(
                    source_type="tasks",
                    source_id=1,
                    title="Finish report",
                    priority="high",
                )
            ],
        )
    ]


def test_create_draft_briefing(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)

    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        sections=sample_sections(),
        source_counts={"tasks": 1},
        user_id=1,
    )

    assert briefing.id is not None
    assert briefing.status == "draft"
    assert briefing.sections[0]["section_type"] == "tasks"
    assert briefing.source_counts == {"tasks": 1}


def test_create_draft_rejects_duplicate_date(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)

    service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    with pytest.raises(DuplicateDailyBriefingError):
        service.create_draft(
            briefing_date=date(2026, 6, 25),
            user_id=1,
        )


def test_get_by_date_is_scoped_by_user(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    assert service.get_by_date(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    ).id == briefing.id

    assert service.get_by_date(
        briefing_date=date(2026, 6, 25),
        user_id=2,
    ) is None


def test_list_briefings_returns_newest_first(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)

    older = service.create_draft(
        briefing_date=date(2026, 6, 24),
        user_id=1,
    )
    newer = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    briefings = service.list_briefings(user_id=1)

    assert [briefing.id for briefing in briefings] == [
        newer.id,
        older.id,
    ]


def test_list_briefings_filters_status(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    draft = service.create_draft(
        briefing_date=date(2026, 6, 24),
        user_id=1,
    )
    generated = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    service.mark_generated(
        briefing_id=generated.id,
        generated_text="You have one task today.",
        user_id=1,
    )

    briefings = service.list_briefings(
        status="generated",
        user_id=1,
    )

    assert [briefing.id for briefing in briefings] == [
        generated.id
    ]
    assert draft.status == "draft"


def test_list_briefings_rejects_invalid_status(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)

    with pytest.raises(InvalidDailyBriefingStatusError):
        service.list_briefings(
            status="deleted",
            user_id=1,
        )


def test_mark_generated_updates_status_and_text(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    updated = service.mark_generated(
        briefing_id=briefing.id,
        generated_text=" You have one task today. ",
        sections=sample_sections(),
        source_counts={"tasks": 1},
        user_id=1,
    )

    assert updated.status == "generated"
    assert updated.generated_text == "You have one task today."
    assert updated.generated_at is not None
    assert updated.error_message is None
    assert updated.sections[0]["section_type"] == "tasks"


def test_mark_generated_rejects_empty_text(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    with pytest.raises(InvalidDailyBriefingDataError):
        service.mark_generated(
            briefing_id=briefing.id,
            generated_text=" ",
            user_id=1,
        )


def test_mark_failed_sets_error_message(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    failed = service.mark_failed(
        briefing_id=briefing.id,
        error_message=" LLM failed ",
        user_id=1,
    )

    assert failed.status == "failed"
    assert failed.error_message == "LLM failed"


def test_archive_briefing_hides_from_default_reads(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    archived = service.archive_briefing(
        briefing_id=briefing.id,
        user_id=1,
    )

    assert archived.status == "archived"
    assert archived.archived_at is not None
    assert service.get_briefing(
        briefing_id=briefing.id,
        user_id=1,
    ) is None
    assert service.get_briefing(
        briefing_id=briefing.id,
        user_id=1,
        include_archived=True,
    ) is not None


def test_archived_briefing_cannot_be_marked_generated(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    service.archive_briefing(
        briefing_id=briefing.id,
        user_id=1,
    )

    with pytest.raises(InvalidDailyBriefingTransitionError):
        service.mark_generated(
            briefing_id=briefing.id,
            generated_text="Done",
            user_id=1,
        )


def test_missing_briefing_raises_error(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)

    with pytest.raises(DailyBriefingNotFoundError):
        service.mark_failed(
            briefing_id=999,
            error_message="Missing",
            user_id=1,
        )


def test_to_read_model_returns_valid_schema(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    generated = service.mark_generated(
        briefing_id=briefing.id,
        generated_text="Briefing ready.",
        user_id=1,
    )

    read_model = service.to_read_model(generated)

    assert read_model.id == generated.id
    assert read_model.status == "generated"
    assert read_model.generated_at is not None
    

def test_mark_failed_sets_clean_failed_state(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    failed = service.mark_failed(
        briefing_id=briefing.id,
        error_message=" LLM failed ",
        user_id=1,
    )

    assert failed.status == "failed"
    assert failed.generated_text is None
    assert failed.generated_at is None
    assert failed.archived_at is None
    assert failed.error_message == "LLM failed"


def test_generated_briefing_cannot_be_marked_failed(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    generated = service.mark_generated(
        briefing_id=briefing.id,
        generated_text="Briefing ready.",
        user_id=1,
    )

    with pytest.raises(InvalidDailyBriefingTransitionError):
        service.mark_failed(
            briefing_id=generated.id,
            error_message="Too late",
            user_id=1,
        )


def test_failed_briefing_can_be_marked_generated_after_retry(
    db_session: Session,
) -> None:
    service = DailyBriefingService(db=db_session)
    briefing = service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    failed = service.mark_failed(
        briefing_id=briefing.id,
        error_message="LLM failed",
        user_id=1,
    )

    generated = service.mark_generated(
        briefing_id=failed.id,
        generated_text="Retry succeeded.",
        user_id=1,
    )

    assert generated.status == "generated"
    assert generated.generated_text == "Retry succeeded."
    assert generated.error_message is None