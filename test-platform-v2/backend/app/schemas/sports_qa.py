"""Sports QA contracts: fixed assets, explicit oracles, no generated executable code."""

from __future__ import annotations

from datetime import datetime

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SportsCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=1, max_length=200)
    platform: Literal["api", "web", "admin"]
    source_ref: str = Field(min_length=1, max_length=255)
    blocked_reason: str | None = Field(default=None, min_length=1, max_length=500)
    node: dict[str, Any]


class ConsistencyRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: str = Field(min_length=1, max_length=80)
    source_ref: str = Field(min_length=1, max_length=255)
    left_case: str
    right_case: str
    identity_output: str
    value_output: str
    sla_seconds: float = Field(gt=0, le=300)


class SportsMatchSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["live_football"] = "live_football"
    max_age_seconds: int = Field(default=1800, ge=60, le=3600)


class SportsExclusion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: Literal["S09", "S13"]
    reason: str = Field(min_length=1, max_length=500)
    source_ref: str = Field(min_length=1, max_length=255)


class SportsSuiteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    runner_node_id: str = Field(default="sports-local", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    environment_id: int = Field(gt=0)
    # Exact origins (scheme/host/port), confirmed by the suite approver.
    origins: list[str] = Field(min_length=1, max_length=10)
    cases: list[SportsCase] = Field(min_length=1, max_length=100)
    excluded_cases: list[SportsExclusion] = Field(default_factory=list, max_length=2)
    read_query_urls: list[str] = Field(default_factory=list, max_length=10)
    fixture_expires_at: datetime | None = None
    match_selection: SportsMatchSelection | None = None
    consistency_rules: list[ConsistencyRule] = Field(default_factory=list, max_length=30)

    @field_validator("fixture_expires_at")
    @classmethod
    def fixture_timezone(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError("fixture_expires_at requires an explicit timezone")
        return value


class SportsApprovalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    valid_hours: int = Field(default=24, ge=1, le=168)


class SportsSessionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite_id: str = Field(min_length=1, max_length=36)
    idempotency_key: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    version_task_id: int | None = Field(default=None, gt=0)
    build_ref: str = Field(default="", max_length=200)


class SportsDesignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goal: str = Field(min_length=1, max_length=2000)
    endpoint_ids: list[int] = Field(min_length=1, max_length=30)


class SportsRecurringIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    suite_id: str = Field(min_length=1, max_length=36)
    version_task_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)
    interval_minutes: int = Field(default=60, ge=1, le=10080)
    start_at: datetime
    end_at: datetime
    max_runs: int = Field(default=3, ge=1, le=100)
    budget_seconds: int = Field(default=900, ge=60, le=1800)

    @field_validator("start_at", "end_at")
    @classmethod
    def explicit_timezone(cls, value):
        if value.utcoffset() is None:
            raise ValueError("时间需要明确时区")
        return value


class SportsRecurringApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_scope_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    valid_hours: int = Field(default=24, ge=1, le=168)


class SportsRecurringTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9._-]{1,80}$")


class SportsResourceReleaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmed: Literal[True]
    note: str = Field(min_length=10, max_length=500)
