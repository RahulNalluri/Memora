from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import EmailAccount, EmailMessage, User
from backend.app.services.email import EmailService
from backend.app.services.opportunity_preference import (
    OpportunityPreferenceService,
)


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(bind=engine)
    db = factory()
    seed_default_user(db)
    db.add(
        User(
            id=2,
            email="user2@memora.local",
            display_name="User Two",
            role="user",
        )
    )
    db.commit()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def test_upsert_is_scoped_by_user(db_session: Session) -> None:
    service = OpportunityPreferenceService(db_session)
    first = service.upsert_preference(
        age_group="21_24",
        interests=["internships"],
        user_id=1,
    )
    second = service.upsert_preference(
        age_group="25_34",
        interests=["jobs"],
        user_id=2,
    )

    assert first.user_id == 1
    assert second.user_id == 2
    assert service.get_preference(user_id=1).age_group == "21_24"
    assert service.get_preference(user_id=2).age_group == "25_34"


def test_upsert_updates_existing_row(db_session: Session) -> None:
    service = OpportunityPreferenceService(db_session)
    created = service.upsert_preference(interests=["internships"], user_id=1)
    updated = service.upsert_preference(
        interests=["jobs", "hackathons"],
        work_mode="remote",
        user_id=1,
    )

    assert updated.id == created.id
    assert updated.interests == ["jobs", "hackathons"]
    assert updated.work_mode == "remote"


def test_age_range_only_changes_ranking_when_email_states_eligibility(
    db_session: Session,
) -> None:
    service = OpportunityPreferenceService(db_session)
    preference = service.upsert_preference(age_group="21_24", user_id=1)
    matching = EmailMessage(
        subject="Graduate role for candidates aged 21\u201324",
        sender_email="careers@example.com",
        received_at=datetime.now(UTC),
    )
    mismatching = EmailMessage(
        subject="Program for applicants under 18",
        sender_email="school@example.com",
        received_at=datetime.now(UTC),
    )
    unspecified = EmailMessage(
        subject="Open internship opportunity",
        sender_email="jobs@example.com",
        received_at=datetime.now(UTC),
    )

    assert service.relevance_score(matching, preference) == 4
    assert service.relevance_score(mismatching, preference) == -4
    assert service.relevance_score(unspecified, preference) == 0


def test_email_service_ranks_preferred_interest_first(db_session: Session) -> None:
    account = EmailAccount(
        user_id=1,
        provider="gmail",
        email_address="user@example.com",
        status="active",
    )
    db_session.add(account)
    db_session.commit()
    email_service = EmailService(db_session)
    email_service.create_message(
        email_account_id=account.id,
        external_message_id="job",
        subject="Entry-level software job",
        sender_email="jobs@example.com",
        received_at=datetime(2026, 7, 24, 8, tzinfo=UTC),
        category="work",
        status="unread",
        importance_score=7,
        user_id=1,
    )
    hackathon = email_service.create_message(
        email_account_id=account.id,
        external_message_id="hackathon",
        subject="National student hackathon",
        sender_email="events@example.com",
        received_at=datetime(2026, 7, 24, 7, tzinfo=UTC),
        category="work",
        status="unread",
        importance_score=7,
        user_id=1,
    )
    OpportunityPreferenceService(db_session).upsert_preference(
        interests=["hackathons"],
        user_id=1,
    )

    messages = email_service.list_daily_briefing_messages(limit=2, user_id=1)

    assert messages[0].id == hackathon.id


def test_business_interest_recognizes_startup_opportunities(
    db_session: Session,
) -> None:
    service = OpportunityPreferenceService(db_session)
    preference = service.upsert_preference(
        interests=["business"],
        user_id=1,
    )
    message = EmailMessage(
        subject="Startup founder funding opportunity",
        sender_email="founders@example.com",
        received_at=datetime.now(UTC),
    )

    assert service.relevance_score(message, preference) == 5


def test_daily_briefing_selection_excludes_unselected_interests(
    db_session: Session,
) -> None:
    service = OpportunityPreferenceService(db_session)
    service.upsert_preference(interests=["internships"], user_id=1)
    internship = EmailMessage(
        id=1,
        email_account_id=1,
        external_message_id="internship",
        thread_id="internship-thread",
        subject="Software internship applications open",
        sender_email="careers@example.com",
        received_at=datetime.now(UTC),
    )
    offer = EmailMessage(
        id=2,
        email_account_id=1,
        external_message_id="offer",
        thread_id="offer-thread",
        subject="Weekend discount offer",
        sender_email="offers@example.com",
        received_at=datetime.now(UTC),
    )

    selected = service.select_daily_briefing_messages(
        [offer, internship],
        user_id=1,
    )

    assert [message.id for message in selected] == [internship.id]


def test_daily_briefing_selection_excludes_age_ineligible_email(
    db_session: Session,
) -> None:
    service = OpportunityPreferenceService(db_session)
    service.upsert_preference(
        age_group="21_24",
        interests=["jobs"],
        user_id=1,
    )
    eligible = EmailMessage(
        id=1,
        email_account_id=1,
        external_message_id="eligible",
        thread_id="eligible-thread",
        subject="Software job for applicants aged 21-24",
        sender_email="jobs@example.com",
        received_at=datetime.now(UTC),
    )
    ineligible = EmailMessage(
        id=2,
        email_account_id=1,
        external_message_id="ineligible",
        thread_id="ineligible-thread",
        subject="Software job for applicants under 18",
        sender_email="jobs@example.com",
        received_at=datetime.now(UTC),
    )

    selected = service.select_daily_briefing_messages(
        [eligible, ineligible],
        user_id=1,
    )

    assert [message.id for message in selected] == [eligible.id]


def test_daily_briefing_selection_deduplicates_threads(
    db_session: Session,
) -> None:
    service = OpportunityPreferenceService(db_session)
    first = EmailMessage(
        id=1,
        email_account_id=1,
        external_message_id="first",
        thread_id="same-thread",
        subject="Internship update",
        sender_email="careers@example.com",
        received_at=datetime.now(UTC),
    )
    duplicate = EmailMessage(
        id=2,
        email_account_id=1,
        external_message_id="second",
        thread_id="same-thread",
        subject="Re: Internship update",
        sender_email="careers@example.com",
        received_at=datetime.now(UTC),
    )

    selected = service.select_daily_briefing_messages(
        [first, duplicate],
        user_id=1,
    )

    assert [message.id for message in selected] == [first.id]


def test_selection_reason_names_matching_preference(
    db_session: Session,
) -> None:
    service = OpportunityPreferenceService(db_session)
    preference = service.upsert_preference(
        interests=["business"],
        user_id=1,
    )
    message = EmailMessage(
        subject="Startup founder program",
        sender_email="founders@example.com",
        received_at=datetime.now(UTC),
    )

    assert service.selection_reason(message, preference) == (
        "Matches your business preference."
    )


def test_delete_preference_is_idempotent(db_session: Session) -> None:
    service = OpportunityPreferenceService(db_session)
    service.upsert_preference(user_id=1)

    assert service.delete_preference(user_id=1) is True
    assert service.delete_preference(user_id=1) is False
