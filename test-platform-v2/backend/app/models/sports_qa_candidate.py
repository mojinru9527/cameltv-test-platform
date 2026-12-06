"""Immutable sports design proposal and one explicit human content review."""
from datetime import datetime
import uuid
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin


class SportsQaCandidate(Base, TimestampMixin):
    __tablename__ = "sports_qa_candidates"
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key", name="uq_sports_candidate_request"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[int] = mapped_column(ForeignKey("sys_project.id"), index=True)
    version_task_id: Mapped[int | None] = mapped_column(ForeignKey("version_task.id"), nullable=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_checksum: Mapped[str] = mapped_column(String(64))
    checksum: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    review: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
