"""Sports QA contracts: fixed assets, explicit oracles, no generated executable code."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SportsCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=1, max_length=200)
    platform: Literal["api", "web", "admin"]
    source_ref: str = Field(min_length=1, max_length=255)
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


class SportsSuiteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    runner_node_id: str = Field(default="sports-local", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    environment_id: int = Field(gt=0)
    # Exact origins (scheme/host/port), confirmed by the suite approver.
    origins: list[str] = Field(min_length=1, max_length=10)
    cases: list[SportsCase] = Field(min_length=1, max_length=100)
    consistency_rules: list[ConsistencyRule] = Field(default_factory=list, max_length=30)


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
