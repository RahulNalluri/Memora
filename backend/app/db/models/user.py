from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base
from backend.app.core.datetime import utc_now_naive


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(
        String(50),
        default="admin",
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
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
    daily_briefings = relationship(
        "DailyBriefing",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    daily_briefing_preference = relationship(
        "DailyBriefingPreference",
        back_populates="user",
        cascade="all, delete-orphan",
        uselist=False,
    )
    opportunity_preference = relationship(
        "OpportunityPreference",
        back_populates="user",
        cascade="all, delete-orphan",
        uselist=False,
    )

    conversations = relationship("Conversation", back_populates="user")
    messages = relationship("Message", back_populates="user")
    memories = relationship("Memory", back_populates="user")
    tasks = relationship("Task", back_populates="user")
    watchlist_items = relationship("WatchlistItem", back_populates="user")
    reminders = relationship("Reminder", back_populates="user")
    notifications = relationship("Notification", back_populates="user")
    habits = relationship(
        "Habit",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    habit_completions = relationship(
        "HabitCompletion",
        back_populates="user",
    )
    
    birthdays = relationship(
        "Birthday",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    email_accounts = relationship(
        "EmailAccount",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    email_messages = relationship(
        "EmailMessage",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    
    documents = relationship(
        "Document",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    document_chunks = relationship(
        "DocumentChunk",
        back_populates="user",
        cascade="all, delete-orphan",
    )
