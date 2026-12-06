"""Frozen candidate-to-suite mapping; runs remain facts in existing AIQE tables."""
import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin


class SportsQaCandidateBinding(Base, TimestampMixin):
    __tablename__ = "sports_qa_candidate_bindings"
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key", name="uq_sports_binding_request"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[int] = mapped_column(ForeignKey("sys_project.id"), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("sports_qa_candidates.id"), index=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("sports_qa_suites.id"))
    version_task_id: Mapped[int] = mapped_column(ForeignKey("version_task.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_checksum: Mapped[str] = mapped_column(String(64))
    checksum: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)


class SportsQaCandidateRun(Base, TimestampMixin):
    __tablename__ = "sports_qa_candidate_runs"

    session_id: Mapped[str] = mapped_column(ForeignKey("sports_qa_sessions.id"), primary_key=True)
    binding_id: Mapped[str] = mapped_column(ForeignKey("sports_qa_candidate_bindings.id"), index=True)
