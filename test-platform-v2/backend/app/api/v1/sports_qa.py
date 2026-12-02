"""Opt-in sports QA routes. No changes to other projects' version-task routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import CurrentUser, get_db, require_permission
from app.schemas.common import R
from app.schemas.sports_qa import SportsApprovalIn, SportsDesignIn, SportsSessionIn, SportsSuiteIn
from app.services import sports_qa_service as service
from app.services.sports_qa_report import session_report

router = APIRouter(prefix="/sports-qa", tags=["体育测试 Agent"])
_read = require_permission("mission:list")
_execute = require_permission("mission:execute")
_approve = require_permission("execution:manage")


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
