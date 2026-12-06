"""Design text only; no executable nodes, target URLs or approval grants."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CandidateCase(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    endpoint_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    expected: str = Field(default="", max_length=2000)
    source_ref: str = Field(min_length=1, max_length=255)
    questions: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def bounded_text(self):
        if any(not q.strip() or len(q) > 500 for q in self.questions):
            raise ValueError("questions must be bounded nonempty text")
        if not self.expected.strip() and not self.questions:
            raise ValueError("an expectation or an explicit question is required")
        return self


class CandidateProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cases: list[CandidateCase] = Field(min_length=1, max_length=30)


class CandidateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    goal: str = Field(min_length=1, max_length=2000)
    endpoint_ids: list[int] = Field(min_length=1, max_length=30)
    version_task_id: int | None = Field(default=None, gt=0)
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9._-]{1,100}$")


class CandidateReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    decision: Literal["REVIEWED", "REJECTED"]
    confirmed: Literal[True]
    note: str = Field(min_length=10, max_length=1000)
    cases: list[CandidateCase] | None = Field(default=None, min_length=1, max_length=30)


class CandidateCaseMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_index: int = Field(ge=1, le=30)
    suite_case_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")


class CandidateBindingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    candidate_id: str = Field(min_length=1, max_length=36)
    suite_id: str = Field(min_length=1, max_length=36)
    version_task_id: int = Field(gt=0)
    expected_candidate_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_review_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_suite_checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    mappings: list[CandidateCaseMapping] = Field(min_length=1, max_length=30)
    confirmed: Literal[True]
    note: str = Field(min_length=10, max_length=1000)
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9._-]{1,100}$")


class CandidateBindingLaunch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9._-]{1,100}$")
