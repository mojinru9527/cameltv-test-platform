"""Generic Account Pool with exclusive per-run leasing, TTL, fencing token, and quarantine.

Prevents concurrent test runs from colliding on shared/mutually-exclusive test accounts,
reclaims expired leases safely, increments monotonic fencing tokens so stale workers cannot
write, and quarantines accounts whose logout verification fails until human inspection.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import APIException
from app.models.qa_agent import QaAgentAccountLease
from app.services import audit_service


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def _lease_dict(row: QaAgentAccountLease) -> dict[str, Any]:
    return {
        "id": row.id,
        "project_id": row.project_id,
        "pack_slug": row.pack_slug,
        "role": row.role,
        "account_label": row.account_label,
        "secret_ref": row.secret_ref,
        "status": row.status,
        "holder_run_id": row.holder_run_id,
        "fencing_token": row.fencing_token,
        "leased_until": deadline.isoformat() if (deadline := _as_utc(row.leased_until)) is not None else None,
        "last_logout_verified": row.last_logout_verified,
        "quarantine_reason": row.quarantine_reason,
    }


def register_account(
    db: Session,
    *,
    project_id: int,
    pack_slug: str,
    role: str,
    account_label: str,
    secret_ref: str,
) -> dict[str, Any]:
    existing = db.scalar(
        select(QaAgentAccountLease).where(
            QaAgentAccountLease.project_id == int(project_id),
            QaAgentAccountLease.pack_slug == pack_slug,
            QaAgentAccountLease.account_label == account_label,
        )
    )
    if existing:
        existing.role = role
        existing.secret_ref = secret_ref
        db.flush()
        return _lease_dict(existing)
    row = QaAgentAccountLease(
        project_id=int(project_id),
        pack_slug=pack_slug,
        role=role,
        account_label=account_label,
        secret_ref=secret_ref,
        status="FREE",
    )
    db.add(row)
    db.flush()
    return _lease_dict(row)


def list_accounts(db: Session, project_id: int, pack_slug: str | None = None) -> list[dict[str, Any]]:
    stmt = select(QaAgentAccountLease).where(QaAgentAccountLease.project_id == int(project_id))
    if pack_slug:
        stmt = stmt.where(QaAgentAccountLease.pack_slug == pack_slug)
    stmt = stmt.order_by(QaAgentAccountLease.pack_slug.asc(), QaAgentAccountLease.role.asc(), QaAgentAccountLease.account_label.asc())
    return [_lease_dict(r) for r in db.scalars(stmt)]


def acquire_lease(
    db: Session,
    *,
    project_id: int,
    pack_slug: str,
    role: str,
    run_id: str,
    ttl_seconds: int = 300,
) -> dict[str, Any]:
    """Acquire an exclusive account lease for `(project_id, pack_slug, role)` with monotonic fencing token."""
    now = datetime.now(UTC)
    rows = list(
        db.scalars(
            select(QaAgentAccountLease)
            .where(
                QaAgentAccountLease.project_id == int(project_id),
                QaAgentAccountLease.pack_slug == pack_slug,
                QaAgentAccountLease.role == role,
            )
            .order_by(QaAgentAccountLease.id.asc())
        )
    )
    if not rows:
        raise APIException(code=409, msg=f"ACCOUNT_POOL_EMPTY: 未给 {pack_slug}/{role} 注册测试账号池槽位", http_status=409)

    for row in rows:
        if row.status == "QUARANTINED":
            continue
        leased_until = _as_utc(row.leased_until)
        is_expired = row.status == "LEASED" and leased_until is not None and leased_until <= now
        if row.status == "FREE" or is_expired or row.holder_run_id == run_id:
            row.status = "LEASED"
            row.holder_run_id = run_id
            row.fencing_token = int(row.fencing_token or 0) + 1
            row.leased_until = now + timedelta(seconds=max(30, int(ttl_seconds)))
            db.flush()
            return _lease_dict(row)

    raise APIException(
        code=409,
        msg=f"ACCOUNT_POOL_BUSY: {pack_slug}/{role} 所有可用账号正被其他运行占用或处于隔离中",
        http_status=409,
    )


def verify_fencing_token(db: Session, *, lease_id: str, run_id: str, fencing_token: int) -> bool:
    """Reject stale workers whose lease expired or was reclaimed by a higher fencing token."""
    row = db.get(QaAgentAccountLease, lease_id)
    if row is None or row.status != "LEASED":
        return False
    leased_until = _as_utc(row.leased_until)
    if leased_until is not None and leased_until <= datetime.now(UTC):
        return False
    return row.holder_run_id == run_id and int(row.fencing_token) == int(fencing_token)


def release_lease(
    db: Session,
    *,
    lease_id: str,
    run_id: str,
    fencing_token: int,
    logout_verified: bool,
    error_note: str = "",
) -> dict[str, Any]:
    """Release an account lease; auto-quarantines if logout was NOT verified."""
    row = db.get(QaAgentAccountLease, lease_id)
    if row is None:
        raise APIException(code=404, msg="账号租约不存在", http_status=404)
    if row.holder_run_id != run_id or int(row.fencing_token) != int(fencing_token):
        raise APIException(code=409, msg="STALE_FENCING_TOKEN: 租约已过期或已被新运行接管", http_status=409)

    row.last_logout_verified = bool(logout_verified)
    row.holder_run_id = None
    row.leased_until = None
    if logout_verified:
        row.status = "FREE"
        row.quarantine_reason = ""
    else:
        row.status = "QUARANTINED"
        row.quarantine_reason = error_note or "退出校验未通过，已自动隔离防止串号"
    db.flush()
    return _lease_dict(row)


def unlock_account(
    db: Session,
    *,
    project_id: int,
    lease_id: str,
    user_id: int,
    note: str,
) -> dict[str, Any]:
    """Human operator releases a quarantined account after confirming session cleanup."""
    row = db.get(QaAgentAccountLease, lease_id)
    if row is None or row.project_id != int(project_id):
        raise APIException(code=404, msg="账号槽位不存在", http_status=404)
    if len((note or "").strip()) < 4:
        raise APIException(code=422, msg="请填写简短核对说明后再解除隔离", http_status=422)
    row.status = "FREE"
    row.holder_run_id = None
    row.leased_until = None
    row.last_logout_verified = True
    row.quarantine_reason = ""
    db.flush()
    audit_service.write_audit(db, user_id=user_id, username="", project_id=project_id, action="qa_agent.account_unlocked", target=lease_id, detail=note[:200])
    return _lease_dict(row)
