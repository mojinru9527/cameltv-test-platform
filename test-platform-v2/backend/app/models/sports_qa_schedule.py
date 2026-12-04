"""Sports recurring authority, schedule bindings and durable exclusive slots."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class SportsRecurring(Base):
    __tablename__ = "sports_recurring"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[int] = mapped_column(ForeignKey("sys_project.id"), index=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("sports_qa_suites.id"))
    schedule_id: Mapped[int] = mapped_column(ForeignKey("test_schedule.id"), unique=True)
    version_task_id: Mapped[int] = mapped_column(ForeignKey("version_task.id"))
    config: Mapped[dict] = mapped_column(JSON)
    checksum: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"), nullable=True)
    approved_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    state: Mapped[str] = mapped_column(String(30), default="DRAFT")
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(500), default="")


class SportsRecurringSlot(Base):
    __tablename__ = "sports_recurring_slots"
    __table_args__ = (UniqueConstraint("template_id", "slot_key", name="uq_sports_recurring_slot"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    template_id: Mapped[str] = mapped_column(ForeignKey("sports_recurring.id"), index=True)
    slot_key: Mapped[str] = mapped_column(String(100))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    session_id: Mapped[str | None] = mapped_column(ForeignKey("sports_qa_sessions.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="PENDING")
    reason: Mapped[str] = mapped_column(String(500), default="")


class SportsProjectGate(Base):
    __tablename__ = "sports_project_gate"
    project_id: Mapped[int] = mapped_column(ForeignKey("sys_project.id"), primary_key=True)
    session_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
