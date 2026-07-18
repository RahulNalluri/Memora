from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db.base import Base
from backend.app.core.datetime import utc_now_naive


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    notification_type: Mapped[str] = mapped_column(String(60), index=True, nullable=False)
    notification_channel: Mapped[str] = mapped_column(
        String(60),
        default="in_app",
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(40),
        default="pending",
        index=True,
        nullable=False,
    )
    priority: Mapped[str] = mapped_column(
        String(40),
        default="medium",
        index=True,
        nullable=False,
    )

    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)

    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    failed_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_attempted_at: Mapped[datetime | None] = mapped_column(DateTime)

    delivery_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    recipient: Mapped[str | None] = mapped_column(String(255), index=True)

    source_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("messages.id"),
        index=True,
    )
    source_reminder_id: Mapped[int | None] = mapped_column(
        ForeignKey("reminders.id"),
        index=True,
    )
    source_task_id: Mapped[int | None] = mapped_column(
        ForeignKey("tasks.id"),
        index=True,
    )
    source_habit_id: Mapped[int | None] = mapped_column(Integer, index=True)
    source_birthday_id: Mapped[int | None] = mapped_column(Integer, index=True)
    source_memory_id: Mapped[int | None] = mapped_column(
        ForeignKey("memories.id"),
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now_naive, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=utc_now_naive,
        onupdate=utc_now_naive,
        nullable=False,
    )

    notification_metadata: Mapped[dict | None] = mapped_column(JSON)

    user = relationship("User", back_populates="notifications")
