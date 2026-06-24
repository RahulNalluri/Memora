from datetime import UTC, datetime, time

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.db.base import Base
from backend.app.db.init_db import seed_default_user
from backend.app.db.models import Birthday, User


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


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def create_birthday(
    db_session: Session,
    **overrides,
) -> Birthday:
    values = {
        "user_id": 1,
        "name": "Rahul Nalluri",
        "normalized_name": "rahul nalluri",
        "birth_month": 7,
        "birth_day": 10,
        "birth_year": 1990,
        "relationship": "friend",
        "timezone": "Asia/Kolkata",
        "reminder_days_before": [7, 1, 0],
        "reminder_time": time(9, 0),
        "leap_day_policy": "february_28",
    }
    values.update(overrides)

    birthday = Birthday(**values)
    db_session.add(birthday)
    db_session.commit()
    db_session.refresh(birthday)

    return birthday


def test_birthday_table_is_created() -> None:
    assert "birthdays" in Base.metadata.tables


def test_create_birthday_with_defaults(
    db_session: Session,
) -> None:
    birthday = Birthday(
        user_id=1,
        name="Anita",
        normalized_name="anita",
        birth_month=8,
        birth_day=15,
    )

    db_session.add(birthday)
    db_session.commit()
    db_session.refresh(birthday)

    assert birthday.id is not None
    assert birthday.status == "active"
    assert birthday.timezone == "UTC"
    assert birthday.reminder_days_before == [7, 1, 0]
    assert birthday.reminder_time == time(9, 0)
    assert birthday.leap_day_policy == "february_28"
    assert birthday.archived_at is None
    assert birthday.user.id == 1


def test_user_relationship_contains_birthday(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    user = db_session.get(User, 1)

    assert user is not None
    assert birthday in user.birthdays


@pytest.mark.parametrize(
    ("month", "day"),
    [
        (0, 10),
        (13, 10),
        (4, 31),
        (6, 31),
        (9, 31),
        (11, 31),
        (2, 30),
    ],
)
def test_birthday_rejects_invalid_month_day(
    db_session: Session,
    month: int,
    day: int,
) -> None:
    birthday = Birthday(
        user_id=1,
        name="Invalid Date",
        normalized_name=f"invalid date {month} {day}",
        birth_month=month,
        birth_day=day,
    )
    db_session.add(birthday)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_birthday_accepts_unknown_year_february_29(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        name="Leap Birthday",
        normalized_name="leap birthday",
        birth_month=2,
        birth_day=29,
        birth_year=None,
    )

    assert birthday.birth_day == 29
    assert birthday.birth_year is None


def test_birthday_accepts_known_leap_year(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        name="Leap Year",
        normalized_name="leap year",
        birth_month=2,
        birth_day=29,
        birth_year=2000,
    )

    assert birthday.birth_year == 2000


@pytest.mark.parametrize(
    "birth_year",
    [1900, 2025, 2100],
)
def test_birthday_rejects_february_29_in_non_leap_year(
    db_session: Session,
    birth_year: int,
) -> None:
    birthday = Birthday(
        user_id=1,
        name=f"Invalid Leap {birth_year}",
        normalized_name=f"invalid leap {birth_year}",
        birth_month=2,
        birth_day=29,
        birth_year=birth_year,
    )
    db_session.add(birthday)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


@pytest.mark.parametrize(
    ("name", "normalized_name"),
    [
        ("", "valid"),
        ("   ", "valid"),
        ("Valid", ""),
        ("Valid", "   "),
    ],
)
def test_birthday_rejects_empty_names(
    db_session: Session,
    name: str,
    normalized_name: str,
) -> None:
    birthday = Birthday(
        user_id=1,
        name=name,
        normalized_name=normalized_name,
        birth_month=7,
        birth_day=10,
    )
    db_session.add(birthday)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_birthday_rejects_duplicate_user_name_and_date(
    db_session: Session,
) -> None:
    create_birthday(db_session)

    duplicate = Birthday(
        user_id=1,
        name="RAHUL NALLURI",
        normalized_name="rahul nalluri",
        birth_month=7,
        birth_day=10,
        birth_year=None,
    )
    db_session.add(duplicate)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_active_birthday_rejects_archived_timestamp(
    db_session: Session,
) -> None:
    birthday = Birthday(
        user_id=1,
        name="Invalid Active",
        normalized_name="invalid active",
        birth_month=7,
        birth_day=10,
        status="active",
        archived_at=utc_now(),
    )
    db_session.add(birthday)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_archived_birthday_requires_archived_timestamp(
    db_session: Session,
) -> None:
    birthday = Birthday(
        user_id=1,
        name="Invalid Archive",
        normalized_name="invalid archive",
        birth_month=7,
        birth_day=10,
        status="archived",
        archived_at=None,
    )
    db_session.add(birthday)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_archived_birthday_accepts_valid_state(
    db_session: Session,
) -> None:
    birthday = create_birthday(
        db_session,
        status="archived",
        archived_at=utc_now(),
    )

    assert birthday.status == "archived"
    assert birthday.archived_at is not None


def test_birthday_rejects_invalid_leap_day_policy(
    db_session: Session,
) -> None:
    birthday = Birthday(
        user_id=1,
        name="Invalid Policy",
        normalized_name="invalid policy",
        birth_month=7,
        birth_day=10,
        leap_day_policy="invalid",
    )
    db_session.add(birthday)

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def test_deleting_user_cascades_birthdays(
    db_session: Session,
) -> None:
    birthday = create_birthday(db_session)
    birthday_id = birthday.id
    user = db_session.get(User, 1)

    assert user is not None

    db_session.delete(user)
    db_session.commit()

    saved_birthday = db_session.scalar(
        select(Birthday).where(
            Birthday.id == birthday_id
        )
    )

    assert saved_birthday is None