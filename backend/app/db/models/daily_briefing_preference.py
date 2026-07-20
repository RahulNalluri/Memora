from __future__ import annotations

from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.datetime import utc_now_naive
from backend.app.db.base import Base


daily_briefing_email_accounts = Table(
    "daily_briefing_email_accounts",
    Base.metadata,
    Column(
        "preference_id",
        ForeignKey(
            "daily_briefing_preferences.id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column(
        "email_account_id",
        ForeignKey("email_accounts.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index(
        "ix_daily_briefing_email_accounts_account_id",
        "email_account_id",
    ),
)


class DailyBriefingPreference(Base):
    __tablename__ = "daily_briefing_preferences"
    __table_args__ = (
        CheckConstraint(
            "schedule_type IN ('daily', 'weekdays')",
            name="ck_daily_briefing_preferences_schedule_type",
        ),
        CheckConstraint(
            "notification_channel IN ('in_app', 'push', 'email')",
            name="ck_daily_briefing_preferences_channel",
        ),
        CheckConstraint(
            "length(trim(timezone)) > 0",
            name="ck_daily_briefing_preferences_timezone_not_empty",
        ),
        UniqueConstraint(
            "user_id",
            name="uq_daily_briefing_preferences_user_id",
        ),
        Index(
            "ix_daily_briefing_preferences_due",
            "enabled",
            "next_run_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    delivery_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    schedule_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    notification_channel: Mapped[str] = mapped_column(
        String(20),
        default="in_app",
        nullable=False,
    )
    last_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime,
    )
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        onupdate=utc_now_naive,
        nullable=False,
    )

    user = relationship(
        "User",
        back_populates="daily_briefing_preference",
    )
    selected_email_accounts = relationship(
        "EmailAccount",
        secondary=daily_briefing_email_accounts,
        back_populates="daily_briefing_preferences",
        passive_deletes=True,
    )
