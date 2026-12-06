"""Opt-in sports QA routes. No changes to other projects' version-task routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_db, require_permission
from app.schemas.common import R
from app.schemas.sports_qa import (
    SportsResourceReleaseIn,
    SportsApprovalIn,
    SportsDesignIn,
    SportsRecurringApproval,
    SportsRecurringIn,
    SportsRecurringTrigger,
    SportsSessionIn,
    SportsSuiteIn,
)
from app.services import sports_qa_schedule as recurring
from app.services import sports_qa_service as service
from app.services.sports_qa_report import session_report
from app.services import sports_qa_candidates as candidates
from app.schemas.sports_qa_candidate import CandidateCreate, CandidateReview
from app.schemas.sports_qa_candidate import CandidateBindingCreate, CandidateBindingLaunch
from app.services import sports_qa_bindings as bindings

router = APIRouter(prefix="/sports-qa", tags=["体育测试 Agent"])
_read = require_permission("mission:list")
_execute = require_permission("mission:execute")
_approve = require_permission("execution:manage")


@router.get("/candidate-bindings", response_model=R[list[dict]])
def candidate_bindings(current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(bindings.list_bindings(db, current.project_id or 0))


@router.get("/candidate-bindings/{binding_id}", response_model=R[dict])
def candidate_binding_detail(binding_id: str, current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(bindings.binding_detail(db, current.project_id or 0, binding_id))


@router.post("/candidate-bindings", response_model=R[dict], status_code=201)
def candidate_bind(
    body: CandidateBindingCreate, current: CurrentUser = Depends(_approve), db: Session = Depends(get_db),
):
    row = bindings.create(db, current.project_id or 0, current.user.id, body)
    db.commit()
    return R.ok(bindings.detail(row))


@router.post("/candidate-bindings/{binding_id}/launch", response_model=R[dict], status_code=202)
def candidate_binding_launch(
    binding_id: str, body: CandidateBindingLaunch,
    current: CurrentUser = Depends(_execute), db: Session = Depends(get_db),
):
    row = bindings.launch(db, current.project_id or 0, current.user.id, binding_id, body)
    db.commit()
    return R.ok(session_report(db, current.project_id or 0, row.id))


@router.get("/candidates", response_model=R[list[dict]])
def candidate_list(current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(candidates.list_candidates(db, current.project_id or 0))


@router.post("/candidates", response_model=R[dict], status_code=201)
def candidate_create(body: CandidateCreate, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    row = candidates.create(db, current.project_id or 0, current.user.id, body)
    db.commit()
    return R.ok(candidates.detail(row))


@router.post("/candidates/{candidate_id}/review", response_model=R[dict])
def candidate_review(
    candidate_id: str, body: CandidateReview,
    current: CurrentUser = Depends(_approve), db: Session = Depends(get_db),
):
    row = candidates.review(db, current.project_id or 0, current.user.id, candidate_id, body)
    db.commit()
    return R.ok(candidates.detail(row))


@router.get("/status", response_model=R[dict])
def status(current: CurrentUser = Depends(_read)):
    return R.ok(
        {"enabled": service.enabled(current.project_id or 0), "mode": "READ_ONLY", "platforms": ["api", "web", "admin"]}
    )


@router.get("/contracts", response_model=R[list[dict]])
def contracts(current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(service.read_target_contracts(db, current.project_id or 0))


@router.post("/design", response_model=R[dict])
def design(body: SportsDesignIn, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    result = service.design_cases(db, current.project_id or 0, body.goal, body.endpoint_ids)
    db.commit()
    return R.ok(result)


@router.get("/suites", response_model=R[list[dict]])
def suites(current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(service.list_suites(db, current.project_id or 0))


@router.post("/suites", response_model=R[dict], status_code=201)
def create_suite(body: SportsSuiteIn, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    row = service.create_suite(db, current.project_id or 0, current.user.id, body)
    db.commit()
    return R.ok(service.suite_dict(row))


@router.post("/suites/{suite_id}/approve", response_model=R[dict])
def approve_suite(
    suite_id: str, body: SportsApprovalIn, current: CurrentUser = Depends(_approve), db: Session = Depends(get_db)
):
    row = service.approve_suite(
        db, current.project_id or 0, current.user.id, suite_id, body.expected_checksum, body.valid_hours
    )
    db.commit()
    return R.ok(service.suite_dict(row))


@router.get("/suites/{suite_id}/preflight", response_model=R[dict])
def preflight(suite_id: str, current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(service.preflight(db, current.project_id or 0, suite_id))


@router.post("/suites/{suite_id}/environment-check", response_model=R[dict])
def environment_check(suite_id: str, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    from app.services.sports_qa_environment_check import diagnose_environment

    result = diagnose_environment(db, current.project_id or 0, current.user.id, suite_id)
    db.commit()
    return R.ok(result)


@router.post("/sessions", response_model=R[dict], status_code=202)
def launch(body: SportsSessionIn, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    row = service.launch_session(db, current.project_id or 0, current.user.id, body)
    db.commit()
    return R.ok(session_report(db, current.project_id or 0, row.id))


@router.get("/sessions", response_model=R[list[dict]])
def sessions(current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(service.list_sessions(db, current.project_id or 0))


@router.get("/sessions/{session_id}", response_model=R[dict])
def detail(session_id: str, current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    result = session_report(db, current.project_id or 0, session_id)
    db.commit()  # Persist evidence integrity failures; never silently return PASS.
    return R.ok(result)


@router.post("/sessions/{session_id}/cancel", response_model=R[dict])
def cancel(session_id: str, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    row = service.cancel_session(db, current.project_id or 0, current.user.id, session_id)
    db.commit()
    return R.ok(session_report(db, current.project_id or 0, row.id))


@router.get("/recurring", response_model=R[list[dict]])
def recurring_list(current: CurrentUser = Depends(_read), db: Session = Depends(get_db)):
    return R.ok(recurring.list_templates(db, current.project_id or 0))


@router.post("/recurring", response_model=R[dict], status_code=201)
def recurring_create(body: SportsRecurringIn, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)):
    row = recurring.create(db, current.project_id or 0, current.user.id, body)
    db.commit()
    return R.ok(recurring.detail(db, row))


@router.post("/recurring/{template_id}/approve", response_model=R[dict])
def recurring_approve(
    template_id: str,
    body: SportsRecurringApproval,
    current: CurrentUser = Depends(_approve),
    db: Session = Depends(get_db),
):
    row = recurring.approve(db, current.project_id or 0, current.user.id, template_id, body)
    db.commit()
    return R.ok(recurring.detail(db, row))


@router.post("/recurring/{template_id}/control/{action}", response_model=R[dict])
def recurring_control(
    template_id: str, action: str, current: CurrentUser = Depends(_execute), db: Session = Depends(get_db)
):
    row = recurring.control(db, current.project_id or 0, current.user.id, template_id, action)
    db.commit()
    return R.ok(recurring.detail(db, row))


@router.post("/recurring/{template_id}/trigger", response_model=R[dict])
def recurring_trigger(
    template_id: str,
    body: SportsRecurringTrigger,
    current: CurrentUser = Depends(_execute),
    db: Session = Depends(get_db),
):
    row = recurring.get(db, current.project_id or 0, template_id)
    slot = recurring.trigger(db, row, "manual:" + body.idempotency_key)
    db.commit()
    return R.ok({"session_id": slot.session_id, "slot_id": slot.id})


@router.get("/recurring/{template_id}/review", response_model=R[dict])
def recurring_review(template_id: str, current: CurrentUser = Depends(_approve), db: Session = Depends(get_db)):
    row = recurring.get(db, current.project_id or 0, template_id)
    candidate = recurring.snapshot(db, row, current.user.id)
    return R.ok({"snapshot": candidate, "scope_checksum": service.digest(candidate)})


@router.post("/sessions/{session_id}/resource-release", response_model=R[dict])
def resource_release(
    session_id: str,
    body: SportsResourceReleaseIn,
    current: CurrentUser = Depends(_approve),
    db: Session = Depends(get_db),
):
    row = recurring.release_resources(db, current.project_id or 0, current.user.id, session_id, body)
    db.commit()
    return R.ok(session_report(db, current.project_id or 0, row.id))
