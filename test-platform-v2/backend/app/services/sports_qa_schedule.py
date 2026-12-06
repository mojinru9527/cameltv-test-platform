"""Durable sports-only recurring dispatch. No browser or auto approval here."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.config import settings
from app.core.exceptions import APIException
from app.models.sports_qa_schedule import SportsProjectGate, SportsRecurring, SportsRecurringSlot
from app.models.test_schedule import TestSchedule
from app.models.user import User
from app.models.version_task import VersionTask
from app.schemas.sports_qa import SportsSessionIn
from app.services import audit_service, rbac_service
from app.services import sports_qa_service as sports
from app.services.sports_qa_validation import reject


def now():
    return datetime.now(UTC)


def utc(value):
    return sports._utc(value)


def assets():
    root = Path(__file__).resolve().parents[4]
    paths = sorted((root / "test-platform-v2/backend/app/services").glob("sports_qa*.py"))
    paths += [
        root / "scripts/qa/aiqe_local_runner.py",
        root / "test-platform-v2/backend/app/aiqe/services/execution_service.py",
        root / "test-platform-v2/backend/app/aiqe/security/target_policy.py",
    ]
    paths += [
        root / ("test-platform-v2/backend/" + path)
        for path in [
            "app/main.py",
            "app/core/scheduler.py",
            "app/core/config.py",
            "app/models/sports_qa_schedule.py",
            "app/schemas/sports_qa.py",
            "app/api/v1/sports_qa.py",
            "app/services/schedule_service.py",
            "app/services/rbac_service.py",
        ]
    ]
    try:
        return sports.digest({str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    except OSError:
        reject("EXECUTION_ASSETS_UNAVAILABLE", "无法核对执行资产版本，禁止持续授权")


def actor(db, project_id, user_id):
    user = db.get(User, user_id)
    if user is None or user.status != 1:
        reject("APPROVER_INVALID", "授权人已停用", 403)
    codes = sorted(rbac_service.permission_codes(db, user_id, project_id))
    if not rbac_service.has_permission(codes, "execution:manage") or not rbac_service.has_permission(
        codes, "mission:execute"
    ):
        reject("APPROVER_PERMISSION_CHANGED", "授权人缺少审批或执行权限", 403)
    return {"roles": sorted(rbac_service.role_ids_for_user(db, user_id, project_id)), "permissions": codes}


def snapshot(db, row, user_id):
    from app.aiqe.security import resolve_execution_policy

    suite = sports.get_suite(db, row.project_id, row.suite_id)
    sports._check_definition(db, suite)
    env = sports.environment(db, row.project_id, suite.environment_id)
    version = db.get(VersionTask, row.version_task_id)
    if version is None or version.project_id != row.project_id or version.environment_id != suite.environment_id:
        reject("VERSION_TASK_NOT_FOUND", "版本任务与测试环境不匹配")
    binding = db.get(TestSchedule, row.schedule_id)
    if (
        binding is None
        or binding.project_id != row.project_id
        or binding.job_type != "sports"
        or binding.environment_id != env.id
        or binding.plan_id is not None
        or binding.job_id is not None
    ):
        reject("SCHEDULE_BINDING_CHANGED", "周期关联已被修改")
    policy = resolve_execution_policy(
        db, project_id=row.project_id, environment_id=env.id, node={"driver": "http", "input": {"url": env.base_url}}
    )
    policy_scope = policy.snapshot()
    policy_scope.pop("expires_at", None)  # Resolver TTL is checked by the executor, not a change to authority.
    return {
        "config_checksum": sports.digest(row.config),
        "suite_checksum": suite.checksum,
        "suite_approver": suite.approved_by,
        "environment": {"id": env.id, "url": env.base_url},
        "actor": actor(db, row.project_id, user_id),
        "assets": assets(),
        "policy": policy_scope,
        "origins": suite.definition_json["origins"],
        "case_ids": [c["case_id"] for c in suite.definition_json["cases"]],
    }


def get(db, project_id, template_id):
    sports.require_enabled(project_id)
    row = db.get(SportsRecurring, template_id)
    if row is None or row.project_id != project_id:
        reject("RECURRING_NOT_FOUND", "周期回归不存在", 404)
    return row


def list_templates(db, project_id):
    sports.require_enabled(project_id)
    rows = db.scalars(
        select(SportsRecurring)
        .where(SportsRecurring.project_id == project_id)
        .order_by(SportsRecurring.next_at.desc())
        .limit(100)
    )
    return [detail(db, row) for row in rows]


def detail(db, row):
    return {
        "id": row.id,
        "suite_id": row.suite_id,
        "version_task_id": row.version_task_id,
        "config": row.config,
        "checksum": row.checksum,
        "snapshot": row.snapshot,
        "state": row.state,
        "reason": row.reason,
        "approved_by": row.approved_by,
        "approved_until": utc(row.approved_until).isoformat() if row.approved_until else None,
        "next_at": utc(row.next_at).isoformat(),
        "dispatcher_enabled": settings.sports_schedule_enabled,
        "slots": [
            {
                "id": s.id,
                "slot_key": s.slot_key,
                "due_at": utc(s.due_at).isoformat(),
                "session_id": s.session_id,
                "status": s.status,
                "reason": s.reason,
            }
            for s in db.scalars(
                select(SportsRecurringSlot)
                .where(SportsRecurringSlot.template_id == row.id)
                .order_by(SportsRecurringSlot.due_at.desc())
                .limit(100)
            )
        ],
    }


def create(db, project_id, user_id, data):
    sports.require_enabled(project_id)
    if data.end_at <= data.start_at or data.end_at > now() + timedelta(days=7) or data.end_at <= now():
        reject("INVALID_WINDOW", "结束时间必须晚于开始时间和当前时间，且不超过7天", 422)
    suite = sports.get_suite(db, project_id, data.suite_id)
    version = db.get(VersionTask, data.version_task_id)
    if version is None or version.project_id != project_id or version.environment_id != suite.environment_id:
        reject("VERSION_TASK_NOT_FOUND", "版本任务与套件环境不匹配")
    sched = TestSchedule(
        project_id=project_id,
        name=data.name,
        job_type="sports",
        enabled=False,
        environment_id=suite.environment_id,
        creator_id=user_id,
    )
    db.add(sched)
    db.flush()
    config = data.model_dump(mode="json")
    row = SportsRecurring(
        project_id=project_id,
        suite_id=suite.id,
        schedule_id=sched.id,
        version_task_id=data.version_task_id,
        config=config,
        checksum=sports.digest(config),
        next_at=data.start_at,
    )
    db.add(row)
    db.flush()
    sports._audit(db, project_id, user_id, "sports_qa.recurring.create", row.id)
    return row


def approve(db, project_id, user_id, template_id, data):
    row = get(db, project_id, template_id)
    if row.checksum != data.expected_checksum or sports.digest(row.config) != row.checksum:
        reject("TEMPLATE_CHANGED", "周期配置已变化，请重新核对")
    candidate = snapshot(db, row, user_id)
    if sports.digest(candidate) != data.expected_scope_checksum:
        reject("AUTH_SCOPE_CHANGED", "授权范围已变化，请重新查看并核对")
    row.snapshot = candidate
    suite = sports.get_suite(db, project_id, row.suite_id)
    if not suite.approved_by or not suite.expires_at or utc(suite.expires_at) <= now():
        reject("APPROVAL_REQUIRED", "套件授权无效")
    row.approved_by = user_id
    row.approved_until = min(
        now() + timedelta(hours=data.valid_hours), utc(suite.expires_at), datetime.fromisoformat(row.config["end_at"])
    )
    row.state, row.reason = "PAUSED", "授权已保存；启用后才自动运行"
    sports._audit(db, project_id, user_id, "sports_qa.recurring.approve", row.id)
    return row


def validate(db, row):
    if (
        row.state not in {"PAUSED", "ACTIVE"}
        or not row.approved_by
        or not row.approved_until
        or utc(row.approved_until) <= now()
    ):
        reject("RECURRING_APPROVAL_REQUIRED", "周期授权未批准、已撤销或到期")
    if sports.digest(row.config) != row.checksum or snapshot(db, row, row.approved_by) != row.snapshot:
        reject("RECURRING_SCOPE_CHANGED", "环境、角色、策略、套件或执行资产变化，需要重新审核")
    binding = db.get(TestSchedule, row.schedule_id)
    if row.state == "ACTIVE" and not binding.enabled:
        reject("SCHEDULE_PAUSED", "调度关联已暂停")
    suite = sports.get_suite(db, row.project_id, row.suite_id)
    if not suite.expires_at or utc(suite.expires_at) <= now():
        reject("APPROVAL_REQUIRED", "套件授权已到期")
    count = db.scalar(
        select(func.count())
        .select_from(SportsRecurringSlot)
        .where(SportsRecurringSlot.template_id == row.id, SportsRecurringSlot.session_id.is_not(None))
    )
    if count >= row.config["max_runs"]:
        reject("RECURRING_BUDGET_EXHAUSTED", "已达到总轮数上限")


def control(db, project_id, user_id, template_id, action):
    row = get(db, project_id, template_id)
    sched = db.get(TestSchedule, row.schedule_id)
    if action == "resume":
        if not settings.sports_schedule_enabled:
            reject("DISPATCHER_DISABLED", "体育周期派发器未启用")
        validate(db, row)
        row.state = "ACTIVE"
        row.next_at = max(now(), datetime.fromisoformat(row.config["start_at"]))
        row.reason = ""
        sched.enabled = True
    elif action == "pause":
        if row.state == "ACTIVE":
            row.state = "PAUSED"
        sched.enabled = False
        row.reason = "已暂停后续派发，当前运行单独取消"
    elif action == "revoke":
        row.state, row.reason, sched.enabled = "REVOKED", "持续授权已撤销", False
    else:
        reject("INVALID_ACTION", "不支持的操作", 422)
    sports._audit(db, project_id, user_id, "sports_qa.recurring." + action, row.id)
    return row


def acquire_project(db, project_id, session_id):
    gate = db.get(SportsProjectGate, project_id)
    if gate is None:
        try:
            with db.begin_nested():
                db.add(SportsProjectGate(project_id=project_id))
                db.flush()
        except IntegrityError:
            pass
        gate = db.get(SportsProjectGate, project_id)
    if gate.session_id:
        from app.services.sports_qa_report import session_report

        prior = sports.get_session(db, project_id, gate.session_id)
        report = session_report(db, project_id, prior.id)
        if (
            not report["terminal"]
            or report["cleanup_status"] == "PENDING_AUTH_RELEASE"
            or prior.manifest_json.get("cancel_auth_unknown")
        ):
            reject("SPORTS_PROJECT_BUSY", "体育项目仍在执行或账号退出未确认，请先核对")
        db.execute(
            update(SportsProjectGate)
            .where(SportsProjectGate.project_id == project_id, SportsProjectGate.session_id == gate.session_id)
            .values(session_id=None)
        )
    result = db.execute(
        update(SportsProjectGate)
        .where(SportsProjectGate.project_id == project_id, SportsProjectGate.session_id.is_(None))
        .values(session_id=session_id)
    )
    if result.rowcount != 1:
        reject("SPORTS_PROJECT_BUSY", "另一个体育运行已占用执行资源")


def _trigger(db, row, key, due=None):
    slot = db.scalar(
        select(SportsRecurringSlot).where(
            SportsRecurringSlot.template_id == row.id, SportsRecurringSlot.slot_key == key
        )
    )
    if slot:
        return slot
    validate(db, row)
    slot = SportsRecurringSlot(template_id=row.id, slot_key=key, due_at=due or now())
    db.add(slot)
    db.flush()
    session = sports.launch_session(
        db,
        row.project_id,
        row.approved_by,
        SportsSessionIn(
            suite_id=row.suite_id,
            version_task_id=row.version_task_id,
            idempotency_key="recurring-" + slot.id,
            build_ref="recurring:" + row.id,
        ),
    )
    slot.session_id, slot.status = session.id, "RUNNING"
    session.manifest_json = {
        **session.manifest_json,
        "recurring_template_id": row.id,
        "recurring_until": min(
            utc(row.approved_until), now() + timedelta(seconds=row.config["budget_seconds"])
        ).isoformat(),
    }
    audit_service.write_audit(
        db,
        user_id=row.approved_by,
        project_id=row.project_id,
        action="sports_qa.recurring.dispatch",
        target=slot.id,
        detail=json.dumps({"template_id": row.id, "checksum": row.checksum, "slot": key, "session_id": session.id}),
    )
    return slot


def trigger(db, row, key, due=None):
    try:
        with db.begin_nested():
            return _trigger(db, row, key, due)
    except IntegrityError:
        existing = db.scalar(
            select(SportsRecurringSlot).where(
                SportsRecurringSlot.template_id == row.id, SportsRecurringSlot.slot_key == key
            )
        )
        if existing is not None:
            return existing
        raise
    except OperationalError as exc:
        if db.bind.dialect.name == "sqlite" and "locked" in str(exc).lower():
            reject("SPORTS_PROJECT_BUSY", "另一派发正在提交，请使用同一请求标识重试")
        raise


def tick():
    from app.core.db import SessionLocal
    from app.services.sports_qa_report import session_report

    if not settings.sports_schedule_enabled:
        return
    with SessionLocal() as db:
        rows = list(db.scalars(select(SportsRecurring).where(SportsRecurring.state != "DRAFT")))
        for row in rows:
            try:
                with db.begin_nested():
                    running = list(
                        db.scalars(
                            select(SportsRecurringSlot).where(
                                SportsRecurringSlot.template_id == row.id, SportsRecurringSlot.status == "RUNNING"
                            )
                        )
                    )
                    for slot in running:
                        report = session_report(db, row.project_id, slot.session_id)
                        session = sports.get_session(db, row.project_id, slot.session_id)
                        if not report["terminal"] and now() >= datetime.fromisoformat(
                            session.manifest_json["recurring_until"]
                        ):
                            sports.cancel_session(db, row.project_id, row.approved_by, session.id)
                            row.state, row.reason = "PAUSED", "本轮预算到期已取消，需核对清理"
                        elif report["terminal"]:
                            slot.status = report["status"] if report["status"] == "CANCELED" else report["outcome"]
                            if (
                                report["cleanup_status"] == "PENDING_AUTH_RELEASE"
                                or session.manifest_json.get("cancel_auth_unknown")
                                or any(
                                    (c.get("diagnostic") or {}).get("code")
                                    in {
                                        "AUTH_ACCOUNT_UNAVAILABLE",
                                        "AUTH_REFRESH_FAILED",
                                        "AUTH_PROFILE_REQUIRED",
                                        "USER_LOGIN_REJECTED",
                                    }
                                    for c in report["cases"]
                                )
                            ):
                                row.state, row.reason = "PAUSED", "账号退出未确认，停止后续派发"
                    if row.state != "ACTIVE" or utc(row.next_at) > now():
                        continue
                    validate(db, row)
                    due = utc(row.next_at)
                    interval = timedelta(minutes=row.config["interval_minutes"])
                    if now() - due > interval:
                        db.add(
                            SportsRecurringSlot(
                                template_id=row.id,
                                slot_key=due.isoformat(),
                                due_at=due,
                                status="SKIPPED",
                                reason="错过执行时间，不补发过期任务",
                            )
                        )
                    elif running:
                        db.add(
                            SportsRecurringSlot(
                                template_id=row.id,
                                slot_key=due.isoformat(),
                                due_at=due,
                                status="SKIPPED",
                                reason="上一轮尚未收口",
                            )
                        )
                    else:
                        trigger(db, row, due.isoformat(), due)
                    row.next_at = now() + interval
                db.commit()
            except IntegrityError:
                db.rollback()
            except APIException as exc:
                db.rollback()
                row = db.get(SportsRecurring, row.id)
                if "SPORTS_PROJECT_BUSY" in exc.msg:
                    due = utc(row.next_at)
                    key = due.isoformat()
                    existing = db.scalar(
                        select(SportsRecurringSlot).where(
                            SportsRecurringSlot.template_id == row.id, SportsRecurringSlot.slot_key == key
                        )
                    )
                    if existing is None:
                        db.add(
                            SportsRecurringSlot(
                                template_id=row.id,
                                slot_key=key,
                                due_at=due,
                                status="SKIPPED",
                                reason="项目已有手动或周期运行，本时隙跳过",
                            )
                        )
                    row.next_at = now() + timedelta(minutes=row.config["interval_minutes"])
                elif row.state != "REVOKED":
                    row.state, row.reason = "PAUSED", str(exc.msg)[:500]
                db.commit()


def release_resources(db, project_id, user_id, session_id, data):
    from app.services.sports_qa_report import session_report
    from app.models.execution_job import ExecutionJob
    from app.aiqe.services.evidence_redactor import redact

    actor(db, project_id, user_id)
    row = sports.get_session(db, project_id, session_id)
    report = session_report(db, project_id, row.id)
    active = db.scalar(
        select(ExecutionJob.id).where(
            ExecutionJob.run_id == row.execution_run_id, ExecutionJob.status.in_(["pending", "running"])
        )
    )
    if not report["terminal"] or active:
        reject("RUN_STILL_ACTIVE", "运行尚未结束，不能解除资源隔离")
    if not data.confirmed:
        reject("CONFIRMATION_REQUIRED", "必须人工确认账号退出")
    proof = {"kind": "MANUAL_ATTESTATION", "by_user_id": user_id, "at": now().isoformat(), "note": redact(data.note)}
    row.manifest_json = {**row.manifest_json, "cancel_auth_unknown": False, "manual_resource_release": proof}
    audit_service.write_audit(
        db,
        user_id=user_id,
        project_id=project_id,
        action="sports_qa.resources.manual_release",
        target=row.id,
        detail=json.dumps(proof, ensure_ascii=False),
    )
    return row
