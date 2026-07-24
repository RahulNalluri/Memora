from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.core.datetime import utc_now_naive
from backend.app.db.base import Base


class OpportunityPreference(Base):
    __tablename__ = "opportunity_preferences"
    __table_args__ = (
        CheckConstraint(
            "age_group IS NULL OR age_group IN ("
            "'under_18', '18_20', '21_24', '25_34', '35_44', "
            "'45_plus', 'prefer_not_to_say')",
            name="ck_opportunity_preferences_age_group",
        ),
        CheckConstraint(
            "career_stage IN ("
            "'student', 'recent_graduate', 'early_career', "
            "'experienced', 'career_switcher', 'any')",
            name="ck_opportunity_preferences_career_stage",
        ),
        CheckConstraint(
            "work_mode IN ('any', 'remote', 'hybrid', 'onsite')",
            name="ck_opportunity_preferences_work_mode",
        ),
        UniqueConstraint(
            "user_id",
            name="uq_opportunity_preferences_user_id",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    age_group: Mapped[str | None] = mapped_column(String(24))
    career_stage: Mapped[str] = mapped_column(
        String(24),
        default="any",
        nullable=False,
    )
    interests: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    preferred_locations: Mapped[list[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    work_mode: Mapped[str] = mapped_column(
        String(16),
        default="any",
        nullable=False,
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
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
        back_populates="opportunity_preference",
    )
