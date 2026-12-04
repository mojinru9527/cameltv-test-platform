"""Preserve unknown sports attempts when a worker reclaims an expired job."""

from datetime import UTC, datetime

from sqlalchemy import select

from app.aiqe.models.run import StepAttempt
from app.aiqe.services import dag_scheduler, lease
from app.aiqe.services.event_service import append_event


def cancel_attempts(db, run):
    """Close only this canceled sports run's unfinished attempts; preserve results."""
    from app.aiqe.models.run import NodeRun

    if run.source_type != "sports_qa" or run.status != "CANCELED":
        return
    attempts = db.scalars(
        select(StepAttempt)
        .join(NodeRun, NodeRun.id == StepAttempt.node_run_id)
        .where(NodeRun.run_id == run.id, NodeRun.status == "CANCELED")
    )
    for attempt in attempts:
        if attempt.status in {"PENDING", "QUEUED", "RUNNING"}:
            attempt.status = "CANCELED"
            attempt.finished_at = run.finished_at or datetime.now(UTC)
            attempt.error_json = {"class": "RUN_CANCELED", "unknown_result": True}


def claim_attempt(db, run, node, job):
    latest = db.scalar(
        select(StepAttempt)
        .where(StepAttempt.node_run_id == node.id)
        .order_by(StepAttempt.attempt_no.desc())
        .with_for_update()
    )
    if (
        run.source_type != "sports_qa"
        or run.status != "RUNNING"
        or job.status != "running"
        or job.project_id != run.project_id
        or node.execution_job_id != job.id
        or int(job.attempt or 0) < 1
    ):
        return latest
    token = int(job.attempt)
    if node.status == "READY":
        if token > 1 and not node.started_at:
            node.started_at = job.started_at
        dag_scheduler.mark_running(db, run.id, node.node_key)
        latest = db.scalar(
            select(StepAttempt).where(StepAttempt.node_run_id == node.id).order_by(StepAttempt.attempt_no.desc())
        )
    if latest is None:
        return None
    node.attempt_count = max(int(node.attempt_count or 0), int(latest.attempt_no))
    if int(latest.fencing_token or 0) >= token:
        return latest
    if token == 1:
        latest.fencing_token = token
        lease.bump_fencing_token(db, node.id, token=token)
        return latest
    if latest.status not in {"RUNNING", "QUEUED", "PENDING"}:
        # A completed result is not retroactively rewritten by a payload read.
        return latest
    previous_token = int(latest.fencing_token or 0) or token - 1
    latest.status = "ERROR"
    latest.finished_at = job.claimed_at or datetime.now(UTC)
    latest.error_json = {
        "class": "SPORTS_LEASE_INTERRUPTED",
        "unknown_result": True,
        "message": "旧执行器租约失效，未取得确定结果；新认领追加尝试，不覆盖旧记录。",
        "job_id": job.id,
        "fencing_token": previous_token,
    }
    number = max(int(node.attempt_count or 0), int(latest.attempt_no)) + 1
    fresh = StepAttempt(
        node_run_id=node.id,
        step_key=node.node_key,
        attempt_no=number,
        status="RUNNING",
        started_at=job.claimed_at or datetime.now(UTC),
        input_summary_json=dict(latest.input_summary_json or {}),
        external_execution_ref=str(job.id),
        fencing_token=token,
    )
    db.add(fresh)
    node.attempt_count = number
    lease.bump_fencing_token(db, node.id, token=token)
    db.flush()
    append_event(
        db,
        run_id=run.id,
        event_type="sports.attempt_recovered",
        producer="system",
        node_run_id=node.id,
        step_attempt_id=fresh.id,
        producer_event_id=f"sports-attempt-recovered:{job.id}:{token}",
        payload={
            "schema_version": "1.0",
            "previous_attempt_id": latest.id,
            "attempt_no": number,
            "job_id": job.id,
            "fencing_token": token,
            "previous_result": "UNKNOWN",
        },
    )
    return fresh
