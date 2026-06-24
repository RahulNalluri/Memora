from __future__ import annotations

from datetime import UTC, datetime, time

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Time,
    UniqueConstraint,
)

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    relationship as orm_relationship,
)

from backend.app.db.base import Base



def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def default_reminder_days() -> list[int]:
    return [7, 1, 0]


def default_reminder_time() -> time:
    return time(9, 0)


class Birthday(Base):
    __tablename__ = "birthdays"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_birthdays_status",
        ),
        CheckConstraint(
            "birth_month >= 1 AND birth_month <= 12",
            name="ck_birthdays_month",
        ),
        CheckConstraint(
            "birth_day >= 1 AND birth_day <= 31",
            name="ck_birthdays_day",
        ),
        CheckConstraint(
            "birth_day <= CASE "
            "WHEN birth_month = 2 THEN 29 "
            "WHEN birth_month IN (4, 6, 9, 11) THEN 30 "
            "ELSE 31 END",
            name="ck_birthdays_valid_month_day",
        ),
        CheckConstraint(
            "birth_year IS NULL OR "
            "(birth_year >= 1 AND birth_year <= 9999)",
            name="ck_birthdays_year",
        ),
        CheckConstraint(
            "birth_month != 2 OR birth_day != 29 OR "
            "birth_year IS NULL OR "
            "((birth_year % 4 = 0) AND "
            "(birth_year % 100 != 0 OR birth_year % 400 = 0))",
            name="ck_birthdays_known_year_leap_day",
        ),
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_birthdays_name_not_empty",
        ),
        CheckConstraint(
            "length(trim(normalized_name)) > 0",
            name="ck_birthdays_normalized_name_not_empty",
        ),
        CheckConstraint(
            "leap_day_policy IN ('february_28', 'march_1')",
            name="ck_birthdays_leap_day_policy",
        ),
        CheckConstraint(
            "(status = 'active' AND archived_at IS NULL) OR "
            "(status = 'archived' AND archived_at IS NOT NULL)",
            name="ck_birthdays_archive_state",
        ),
        UniqueConstraint(
            "user_id",
            "normalized_name",
            "birth_month",
            "birth_day",
            name="uq_birthdays_user_name_date",
        ),
        Index(
            "ix_birthdays_user_upcoming",
            "user_id",
            "status",
            "birth_month",
            "birth_day",
        ),
        Index(
            "ix_birthdays_user_relationship",
            "user_id",
            "relationship",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    normalized_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    birth_month: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    birth_day: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    birth_year: Mapped[int | None] = mapped_column(
        Integer,
    )

    relationship: Mapped[str | None] = mapped_column(
        String(100),
        index=True,
    )
    email: Mapped[str | None] = mapped_column(
        String(320),
    )
    phone: Mapped[str | None] = mapped_column(
        String(50),
    )
    notes: Mapped[str | None] = mapped_column(
        Text,
    )

    status: Mapped[str] = mapped_column(
        String(40),
        default="active",
        nullable=False,
        index=True,
    )
    timezone: Mapped[str] = mapped_column(
        String(100),
        default="UTC",
        nullable=False,
    )
    reminder_days_before: Mapped[list[int]] = mapped_column(
        JSON,
        default=default_reminder_days,
        nullable=False,
    )
    reminder_time: Mapped[time] = mapped_column(
        Time,
        default=default_reminder_time,
        nullable=False,
    )
    leap_day_policy: Mapped[str] = mapped_column(
        String(40),
        default="february_28",
        nullable=False,
    )

    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"),
        index=True,
    )
    source_memory_id: Mapped[int | None] = mapped_column(
        ForeignKey("memories.id", ondelete="SET NULL"),
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime,
    )
    birthday_metadata: Mapped[dict | None] = mapped_column(
        JSON,
    )

    user = orm_relationship(
        "User",
        back_populates="birthdays",
    )