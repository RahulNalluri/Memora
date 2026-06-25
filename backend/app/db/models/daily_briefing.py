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


class DailyBriefing(Base):
    __tablename__ = "daily_briefings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'generated', 'failed', 'archived')",
            name="ck_daily_briefings_status",
        ),
        CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_daily_briefings_title_not_empty",
        ),
        CheckConstraint(
            "(status != 'generated' OR generated_at IS NOT NULL)",
            name="ck_daily_briefings_generated_at_required",
        ),
        CheckConstraint(
            "(status != 'failed' OR error_message IS NOT NULL)",
            name="ck_daily_briefings_error_required",
        ),
        CheckConstraint(
            "(status != 'archived' OR archived_at IS NOT NULL)",
            name="ck_daily_briefings_archived_at_required",
        ),
        UniqueConstraint(
            "user_id",
            "briefing_date",
            name="uq_daily_briefings_user_date",
        ),
        Index(
            "ix_daily_briefings_user_status_date",
            "user_id",
            "status",
            "briefing_date",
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

    briefing_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        default="Daily Briefing",
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="draft",
        nullable=False,
        index=True,
    )

    sections: Mapped[list[dict]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    generated_text: Mapped[str | None] = mapped_column(Text)
    source_counts: Mapped[dict] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    briefing_metadata: Mapped[dict] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )

    generated_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    error_message: Mapped[str | None] = mapped_column(Text)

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

    user = relationship(
        "User",
        back_populates="daily_briefings",
    )