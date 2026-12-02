"""Opt-in sports suites and sessions; execution facts remain in AIQE tables."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin


class SportsQaSuite(Base, TimestampMixin):
    __tablename__ = "sports_qa_suites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[int] = mapped_column(ForeignKey("sys_project.id"), index=True)
    environment_id: Mapped[int] = mapped_column(ForeignKey("environment.id"))
    name: Mapped[str] = mapped_column(String(120))
    workflow_id: Mapped[str] = mapped_column(ForeignKey("workflow_definitions.id"))
    definition_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    checksum: Mapped[str] = mapped_column(String(64))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("sys_user.id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SportsQaSession(Base, TimestampMixin):
    __tablename__ = "sports_qa_sessions"
    __table_args__ = (UniqueConstraint("project_id", "idempotency_key", name="uq_sports_qa_session_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id: Mapped[int] = mapped_column(ForeignKey("sys_project.id"), index=True)
    suite_id: Mapped[str] = mapped_column(ForeignKey("sports_qa_suites.id"))
    version_task_id: Mapped[int | None] = mapped_column(ForeignKey("version_task.id"), nullable=True)
    execution_run_id: Mapped[str | None] = mapped_column(ForeignKey("test_runs.id"), nullable=True, unique=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    suite_checksum: Mapped[str] = mapped_column(String(64))
    request_checksum: Mapped[str] = mapped_column(String(64))
    manifest_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
