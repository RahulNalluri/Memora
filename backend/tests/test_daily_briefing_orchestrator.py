from datetime import date, datetime, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import DailyBriefing, EmailAccount, Notification
from backend.app.schemas.daily_briefing import (
    DailyBriefingSection,
    DailyBriefingSourceItem,
)
from backend.app.services.daily_briefing import DailyBriefingService
from backend.app.services.daily_briefing_orchestrator import (
    DailyBriefingOrchestratorService,
)
from backend.app.services.daily_briefing_email_refresh import (
    DailyBriefingEmailRefreshResult,
)
from backend.app.services.daily_briefing_preference import (
    DailyBriefingPreferenceService,
)


class FakeContextService:
    def __init__(self) -> None:
        self.calls = 0
        self.last_kwargs = None

    def build_context(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        return [
            DailyBriefingSection(
                section_type="tasks",
                title="Pending Work",
                items=[
                    DailyBriefingSourceItem(
                        source_type="tasks",
                        source_id=1,
                        title="Finish report",
                        priority="high",
                    )
                ],
                summary="1 pending task.",
            )
        ]

    def source_counts(self, sections):
        return {
            str(section.section_type): len(section.items)
            for section in sections
        }


class FakeGenerationService:
    def __init__(self, text: str = "Briefing ready.") -> None:
        self.text = text
        self.calls = 0

    def generate_briefing_text(self, **kwargs):
        self.calls += 1
        return self.text


class FailingGenerationService:
    def generate_briefing_text(self, **kwargs):
        raise RuntimeError("LLM failed")


class FakeEmailRefreshService:
    def __init__(self) -> None:
        self.calls = []

    def refresh_accounts(self, **kwargs):
        self.calls.append(kwargs)
        account_ids = kwargs["email_account_ids"]
        return DailyBriefingEmailRefreshResult(
            attempted_account_ids=account_ids,
            refreshed_account_ids=account_ids,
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


def test_orchestrator_generates_briefing_and_notification(
    db_session: Session,
) -> None:
    context_service = FakeContextService()
    generation_service = FakeGenerationService(
        text="You have one high-priority task today."
    )
    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=context_service,
        generation_service=generation_service,
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert result.created_new_briefing is True
    assert result.reused_existing_briefing is False
    assert result.briefing.status == "generated"
    assert result.briefing.generated_text == (
        "You have one high-priority task today."
    )
    assert result.briefing.source_counts == {"tasks": 1}
    assert result.notification is not None
    assert result.notification.notification_type == "daily_briefing"
    assert result.notification.title == "Daily briefing is ready"
    assert result.notification.message == (
        "Your daily briefing for 2026-06-25 is ready."
    )
    assert context_service.calls == 1
    assert generation_service.calls == 1


def test_orchestrator_uses_preference_email_account_selection(
    db_session: Session,
) -> None:
    account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="briefing@example.com",
        status="active",
    )
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)
    DailyBriefingPreferenceService(db_session).create_preference(
        delivery_time=time(7, 0),
        selected_email_account_ids=[account.id],
        user_id=1,
    )
    context_service = FakeContextService()
    email_refresh_service = FakeEmailRefreshService()
    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=context_service,
        email_refresh_service=email_refresh_service,
        generation_service=FakeGenerationService(),
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        timezone="Asia/Kolkata",
    )

    assert context_service.last_kwargs is not None
    assert context_service.last_kwargs["email_account_ids"] == [account.id]
    assert email_refresh_service.calls == [
        {"email_account_ids": [account.id], "user_id": 1}
    ]
    assert result.briefing.briefing_metadata["email_refresh"] == {
        "attempted_account_ids": [account.id],
        "refreshed_account_ids": [account.id],
        "failed_account_ids": [],
    }


def test_orchestrator_maps_push_preference_to_browser_notification(
    db_session: Session,
) -> None:
    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=FakeContextService(),
        generation_service=FakeGenerationService(),
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        notification_channel="push",
        user_id=1,
    )

    assert result.notification is not None
    assert result.notification.notification_channel == "browser"
    assert result.notification.notification_metadata[
        "requested_channel"
    ] == "push"


def test_orchestrator_reuses_existing_generated_briefing(
    db_session: Session,
) -> None:
    briefing_service = DailyBriefingService(db=db_session)
    briefing = briefing_service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    generated = briefing_service.mark_generated(
        briefing_id=briefing.id,
        generated_text="Already ready.",
        user_id=1,
    )

    context_service = FakeContextService()
    generation_service = FakeGenerationService()

    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=context_service,
        generation_service=generation_service,
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    assert result.briefing.id == generated.id
    assert result.reused_existing_briefing is True
    assert result.created_new_briefing is False
    assert result.notification is None
    assert context_service.calls == 0
    assert generation_service.calls == 0


def test_orchestrator_force_regenerates_existing_failed_briefing(
    db_session: Session,
) -> None:
    briefing_service = DailyBriefingService(db=db_session)
    briefing = briefing_service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    failed = briefing_service.mark_failed(
        briefing_id=briefing.id,
        error_message="LLM failed",
        user_id=1,
    )

    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=FakeContextService(),
        generation_service=FakeGenerationService("Retry worked."),
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        force_regenerate=True,
    )

    assert result.briefing.id == failed.id
    assert result.briefing.status == "generated"
    assert result.briefing.generated_text == "Retry worked."
    assert result.notification is not None


def test_orchestrator_marks_briefing_failed_when_generation_fails(
    db_session: Session,
) -> None:
    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=FakeContextService(),
        generation_service=FailingGenerationService(),
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    assert result.created_new_briefing is True
    assert result.briefing.status == "failed"
    assert result.briefing.error_message == "LLM failed"
    assert result.notification is None


def test_orchestrator_force_regenerates_existing_generated_briefing(
    db_session: Session,
) -> None:
    briefing_service = DailyBriefingService(db=db_session)
    briefing = briefing_service.create_draft(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    briefing_service.mark_generated(
        briefing_id=briefing.id,
        generated_text="Old briefing.",
        user_id=1,
    )

    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=FakeContextService(),
        generation_service=FakeGenerationService("New briefing."),
    )

    result = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
        force_regenerate=True,
    )

    assert result.briefing.status == "generated"
    assert result.briefing.generated_text == "New briefing."
    assert result.notification is not None


def test_orchestrator_scopes_briefings_by_user(
    db_session: Session,
) -> None:
    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=FakeContextService(),
        generation_service=FakeGenerationService(),
    )

    first = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    second = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=2,
    )

    assert first.briefing.user_id == 1
    assert second.briefing.user_id == 2
    assert first.briefing.id != second.briefing.id


def test_orchestrator_creates_only_one_notification_when_reused(
    db_session: Session,
) -> None:
    service = DailyBriefingOrchestratorService(
        db=db_session,
        context_service=FakeContextService(),
        generation_service=FakeGenerationService(),
    )

    first = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )
    second = service.generate_daily_briefing(
        briefing_date=date(2026, 6, 25),
        user_id=1,
    )

    notifications = (
        db_session.query(Notification)
        .filter(Notification.notification_type == "daily_briefing")
        .all()
    )

    assert first.notification is not None
    assert second.notification is None
    assert len(notifications) == 1
