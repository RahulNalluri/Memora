from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Habit(Base):
    __tablename__ = "habits"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'paused', 'archived')",
            name="ck_habits_status",
        ),
        CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly')",
            name="ck_habits_frequency",
        ),
        CheckConstraint(
            "schedule_mode IN ('fixed', 'flexible')",
            name="ck_habits_schedule_mode",
        ),
        CheckConstraint(
            "target_count >= 1",
            name="ck_habits_target_count",
        ),
        CheckConstraint(
            "day_of_month IS NULL OR "
            "(day_of_month >= 1 AND day_of_month <= 31)",
            name="ck_habits_day_of_month",
        ),
        CheckConstraint(
            "monthly_overflow_policy IS NULL OR "
            "monthly_overflow_policy IN ('last_day', 'skip')",
            name="ck_habits_monthly_overflow_policy",
        ),
        CheckConstraint(
            "current_streak >= 0",
            name="ck_habits_current_streak",
        ),
        CheckConstraint(
            "longest_streak >= 0",
            name="ck_habits_longest_streak",
        ),
        CheckConstraint(
            "longest_streak >= current_streak",
            name="ck_habits_streak_order",
        ),
        CheckConstraint(
            "total_completions >= 0",
            name="ck_habits_total_completions",
        ),
        CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="ck_habits_date_range",
        ),
        CheckConstraint(
            "frequency != 'daily' OR "
            "(schedule_mode = 'fixed' "
            "AND day_of_month IS NULL "
            "AND monthly_overflow_policy IS NULL)",
            name="ck_habits_daily_schedule",
        ),
        CheckConstraint(
            "frequency != 'weekly' OR "
            "(day_of_month IS NULL "
            "AND monthly_overflow_policy IS NULL)",
            name="ck_habits_weekly_schedule",
        ),
        CheckConstraint(
            "frequency != 'monthly' OR "
            "schedule_mode != 'fixed' OR "
            "(day_of_month IS NOT NULL "
            "AND monthly_overflow_policy IS NOT NULL)",
            name="ck_habits_fixed_monthly_schedule",
        ),
        CheckConstraint(
            "frequency != 'monthly' OR "
            "schedule_mode != 'flexible' OR "
            "(day_of_month IS NULL "
            "AND monthly_overflow_policy IS NULL)",
            name="ck_habits_flexible_monthly_schedule",
        ),
        Index("ix_habits_user_status", "user_id", "status"),
        Index("ix_habits_user_frequency", "user_id", "frequency"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(40),
        default="active",
        nullable=False,
        index=True,
    )
    frequency: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
    )
    schedule_mode: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
    )
    target_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )
    days_of_week: Mapped[list[int]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    day_of_month: Mapped[int | None] = mapped_column(Integer)
    monthly_overflow_policy: Mapped[str | None] = mapped_column(String(40))
    start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    end_date: Mapped[date | None] = mapped_column(Date, index=True)
    timezone: Mapped[str] = mapped_column(
        String(100),
        default="UTC",
        nullable=False,
    )
    reminder_times: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    current_streak: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    longest_streak: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    total_completions: Mapped[int] = mapped_column(
        Integer,
        default=0,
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
    paused_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    habit_metadata: Mapped[dict | None] = mapped_column(JSON)

    user = relationship("User", back_populates="habits")
    completions = relationship(
        "HabitCompletion",
        back_populates="habit",
        cascade="all, delete-orphan",
    )


class HabitCompletion(Base):
    __tablename__ = "habit_completions"
    __table_args__ = (
        UniqueConstraint(
            "habit_id",
            "period_start",
            name="uq_habit_completions_habit_period",
        ),
        CheckConstraint(
            "status IN ('pending', 'completed', 'missed', 'skipped')",
            name="ck_habit_completions_status",
        ),
        CheckConstraint(
            "completion_count >= 0",
            name="ck_habit_completions_count",
        ),
        CheckConstraint(
            "target_count_snapshot >= 1",
            name="ck_habit_completions_target",
        ),
        CheckConstraint(
            "period_end >= period_start",
            name="ck_habit_completions_period",
        ),
        CheckConstraint(
            "status != 'completed' OR "
            "completion_count >= target_count_snapshot",
            name="ck_habit_completions_completed_count",
        ),
        CheckConstraint(
            "(status = 'completed' AND completed_at IS NOT NULL) OR "
            "(status != 'completed' AND completed_at IS NULL)",
            name="ck_habit_completions_completed_at",
        ),
        CheckConstraint(
            "(status = 'missed' AND missed_at IS NOT NULL) OR "
            "(status != 'missed' AND missed_at IS NULL)",
            name="ck_habit_completions_missed_at",
        ),
        Index(
            "ix_habit_completions_user_period",
            "user_id",
            "period_start",
        ),
        Index(
            "ix_habit_completions_habit_status",
            "habit_id",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    habit_id: Mapped[int] = mapped_column(
        ForeignKey("habits.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    period_start: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    period_end: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="pending",
        nullable=False,
        index=True,
    )
    completion_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    target_count_snapshot: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    missed_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str | None] = mapped_column(Text)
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
    completion_metadata: Mapped[dict | None] = mapped_column(JSON)

    habit = relationship("Habit", back_populates="completions")
    user = relationship("User", back_populates="habit_completions")