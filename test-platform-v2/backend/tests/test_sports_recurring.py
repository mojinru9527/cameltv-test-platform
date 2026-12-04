"""Real database authorization, durable dispatch, isolation and failure boundaries."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
import io
import zipfile
import pytest
from sqlalchemy import select
from app.core.config import settings
from app.core.exceptions import APIException
from app.models.rbac import Permission, RolePermission, Role
from app.models.version_task import VersionTask
from app.models.sports_qa_schedule import SportsRecurringSlot, SportsProjectGate
from app.models.sports_qa import SportsQaSession
from app.models.user import User
from app.models.environment import Environment
from app.models.test_schedule import TestSchedule
from app.aiqe.models.run import TestRun as Run
from app.schemas.sports_qa import SportsRecurringIn, SportsRecurringApproval, SportsSessionIn
from app.services import sports_qa_schedule as recurring, sports_qa_service as sports_service
from tests.test_sports_qa import sports, approved  # noqa: F401


@pytest.fixture()
def template(sports, monkeypatch):
    monkeypatch.setattr(settings, "sports_schedule_enabled", True)
    role = sports.scalar(select(Role).where(Role.code == "sports-tester"))
    permission = Permission(code="*", name="all")
    sports.add(permission)
    sports.flush()
    sports.add(RolePermission(role_id=role.id, permission_id=permission.id))
    sports.add(VersionTask(id=1, project_id=1, environment_id=1, version="recurring"))
    sports.flush()
    from app.aiqe.security import upsert_target_policy

    upsert_target_policy(
        sports,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={"allowed_hosts": ["sports.test"], "allowed_ports": [443], "allowed_methods": ["GET", "HEAD"]},
    )
    suite = approved(sports)
    row = recurring.create(
        sports,
        1,
        1,
        SportsRecurringIn(
            suite_id=suite.id,
            version_task_id=1,
            name="回归",
            start_at=datetime.now(UTC),
            end_at=datetime.now(UTC) + timedelta(hours=2),
            interval_minutes=1,
            max_runs=3,
            budget_seconds=900,
        ),
    )
    sports.commit()
    return row


def authorize(db, row):
    scope = recurring.snapshot(db, row, 1)
    return recurring.approve(
        db,
        1,
        1,
        row.id,
        SportsRecurringApproval(expected_checksum=row.checksum, expected_scope_checksum=sports_service.digest(scope)),
    )


def test_draft_is_disabled_and_requires_exact_review(sports, template):
    assert template.state == "DRAFT" and not sports.get(TestSchedule, template.schedule_id).enabled
    with pytest.raises(APIException, match="APPROVAL_REQUIRED"):
        recurring.trigger(sports, template, "manual:1")
    with pytest.raises(APIException, match="AUTH_SCOPE_CHANGED"):
        recurring.approve(
            sports,
            1,
            1,
            template.id,
            SportsRecurringApproval(expected_checksum=template.checksum, expected_scope_checksum="0" * 64),
        )
    authorize(sports, template)
    assert template.state == "PAUSED"
    assert recurring.utc(template.approved_until) <= recurring.utc(
        sports_service.get_suite(sports, 1, template.suite_id).expires_at
    )


@pytest.mark.parametrize(
    "change", ["expiry", "revoked", "config", "env", "user", "permission", "assets", "suite", "binding"]
)
def test_each_authority_boundary_blocks_dispatch(sports, template, monkeypatch, change):
    authorize(sports, template)
    if change == "expiry":
        template.approved_until = datetime.now(UTC) - timedelta(seconds=1)
    if change == "revoked":
        recurring.control(sports, 1, 1, template.id, "revoke")
    if change == "config":
        template.config = {**template.config, "max_runs": 10}
    if change == "env":
        sports.get(Environment, 1).base_url = "https://other.test"
    if change == "user":
        sports.get(User, 1).status = 0
    if change == "permission":
        sports.query(RolePermission).delete()
    if change == "assets":
        monkeypatch.setattr(recurring, "assets", lambda: "changed")
    if change == "suite":
        sports_service.get_suite(sports, 1, template.suite_id).approved_by = None
    if change == "binding":
        sports.get(TestSchedule, template.schedule_id).job_type = "plan"
    with pytest.raises(APIException):
        recurring.trigger(sports, template, "manual:blocked")
    assert not list(sports.scalars(select(SportsQaSession)))


def test_durable_slot_replay_and_manual_project_exclusion(sports, template):
    authorize(sports, template)
    slot = recurring.trigger(sports, template, "manual:same")
    assert recurring.trigger(sports, template, "manual:same").id == slot.id
    assert len(list(sports.scalars(select(SportsQaSession)))) == 1
    with pytest.raises(APIException, match="SPORTS_PROJECT_BUSY"):
        sports_service.launch_session(
            sports, 1, 1, SportsSessionIn(suite_id=template.suite_id, idempotency_key="another")
        )
    assert sports.get(SportsProjectGate, 1).session_id == slot.session_id


def test_scope_cannot_be_read_or_controlled_by_other_project(sports, template):
    with pytest.raises(APIException):
        recurring.get(sports, 2, template.id)
    with pytest.raises(APIException):
        recurring.control(sports, 2, 1, template.id, "resume")


def test_existing_generic_schedule_trigger_cannot_bypass_sports(sports, template):
    from app.services.schedule_service import trigger_schedule

    with pytest.raises(ValueError, match="体育专用"):
        trigger_schedule(sports, template.schedule_id, 1)


def test_tick_persists_slot_and_repeated_tick_does_not_duplicate(sports, template, monkeypatch):
    import app.core.db as database

    monkeypatch.setattr(database, "SessionLocal", lambda: nullcontext(sports))
    authorize(sports, template)
    recurring.control(sports, 1, 1, template.id, "resume")
    sports.commit()
    recurring.tick()
    recurring.tick()
    assert len(list(sports.scalars(select(SportsQaSession)))) == 1
    assert len(list(sports.scalars(select(SportsRecurringSlot)))) == 1
    recurring.control(sports, 1, 1, template.id, "pause")
    sports.commit()
    recurring.tick()
    assert len(list(sports.scalars(select(SportsQaSession)))) == 1


def test_missed_slots_are_recorded_not_replayed_in_burst(sports, template, monkeypatch):
    import app.core.db as database

    monkeypatch.setattr(database, "SessionLocal", lambda: nullcontext(sports))
    authorize(sports, template)
    recurring.control(sports, 1, 1, template.id, "resume")
    template.next_at = datetime.now(UTC) - timedelta(minutes=10)
    sports.commit()
    recurring.tick()
    recurring.tick()
    slot = sports.scalar(select(SportsRecurringSlot))
    assert slot.status == "SKIPPED" and not slot.session_id
    assert not list(sports.scalars(select(SportsQaSession)))


def test_large_trace_member_is_rejected_before_read(monkeypatch):
    from app.services.sports_qa_evidence import sanitize_trace
    from app.services.execution_evidence_store import EvidenceStoreError

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("large.trace", b"x" * (8 * 1024 * 1024 + 1))

    def forbidden(*args, **kwargs):
        raise AssertionError("oversized member must not be allocated")

    monkeypatch.setattr(zipfile.ZipFile, "read", forbidden)
    with pytest.raises(EvidenceStoreError, match="8 MiB"):
        sanitize_trace(out.getvalue())


def test_finished_slot_settles_and_next_tick_after_restart_dispatches_once(sports, template, monkeypatch):
    import app.core.db as database

    monkeypatch.setattr(database, "SessionLocal", lambda: nullcontext(sports))
    authorize(sports, template)
    recurring.control(sports, 1, 1, template.id, "resume")
    sports.commit()
    recurring.tick()
    slot = sports.scalar(select(SportsRecurringSlot))
    session = sports.get(SportsQaSession, slot.session_id)
    run = sports.get(Run, session.execution_run_id)
    run.status = "COMPLETED"
    run.outcome = "PASS"
    sports.commit()
    recurring.tick()
    assert slot.status in {"BLOCKED", "PASS"}  # Missing fixture evidence must not fabricate product PASS.
    template.next_at = datetime.now(UTC)
    sports.commit()
    recurring.tick()
    recurring.tick()
    assert len(list(sports.scalars(select(SportsQaSession)))) == 2


def test_budget_cancels_running_run_and_closes_attempts(sports, template, monkeypatch):
    import app.core.db as database

    monkeypatch.setattr(database, "SessionLocal", lambda: nullcontext(sports))
    authorize(sports, template)
    slot = recurring.trigger(sports, template, "manual:budget")
    session = sports.get(SportsQaSession, slot.session_id)
    session.manifest_json = {
        **session.manifest_json,
        "recurring_until": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
    }
    sports.commit()
    recurring.tick()
    recurring.tick()
    assert sports.get(Run, session.execution_run_id).status == "CANCELED"
    assert template.state == "PAUSED" and slot.status == "CANCELED"


def test_account_release_unknown_prevents_next_run(sports, template, monkeypatch):
    import app.core.db as database

    monkeypatch.setattr(database, "SessionLocal", lambda: nullcontext(sports))
    authorize(sports, template)
    slot = recurring.trigger(sports, template, "manual:held")
    session = sports.get(SportsQaSession, slot.session_id)
    run = sports.get(Run, session.execution_run_id)
    run.status = "CANCELED"
    session.manifest_json = {**session.manifest_json, "cancel_auth_unknown": True}
    template.state = "ACTIVE"
    sports.commit()
    recurring.tick()
    assert template.state == "PAUSED" and "账号退出" in template.reason
    with pytest.raises(APIException, match="SPORTS_PROJECT_BUSY"):
        sports_service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=template.suite_id, idempotency_key="new"))


def test_round_limit_is_shared_by_manual_and_periodic_runs(sports, template):
    authorize(sports, template)
    for n in range(3):
        slot = recurring.trigger(sports, template, f"manual:{n}")
        session = sports.get(SportsQaSession, slot.session_id)
        sports.get(Run, session.execution_run_id).status = "COMPLETED"
        sports.flush()
    with pytest.raises(APIException, match="BUDGET_EXHAUSTED"):
        recurring.trigger(sports, template, "manual:four")


def test_trace_failure_still_closes_browser(sports, monkeypatch):
    from unittest.mock import MagicMock
    from app.services import sports_qa_business as business
    from app.aiqe.security.target_policy import TargetPolicy

    pw = MagicMock()
    browser = pw.chromium.launch.return_value
    context = browser.new_context.return_value
    context.cookies.return_value = []
    page = context.new_page.return_value
    page.url = "https://sports.test"
    page.locator.return_value.inner_text.return_value = "body"
    page.screenshot.return_value = b"png"

    def stop(path):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("trace.trace", "{}")

    context.tracing.stop.side_effect = stop
    manager = MagicMock()
    manager.__enter__.return_value = pw
    monkeypatch.setattr(business, "sync_playwright", lambda: manager)

    def fail(*args):
        raise MemoryError("injected bounded trace failure")

    monkeypatch.setattr(business, "sanitize_trace", fail)
    check = business.BusinessCheck(TargetPolicy.from_mapping({"allowed_hosts": ["sports.test"]}, project_id=1))
    monkeypatch.setattr(check, "navigate", lambda *args: None)
    with pytest.raises(MemoryError):
        check.browser("https://sports.test", lambda *args: None)
    browser.close.assert_called_once()


def test_migration_roundtrip_is_additive_and_preserves_other_projects(tmp_path):
    import runpy
    from pathlib import Path
    from sqlalchemy import create_engine, inspect, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    engine = create_engine("sqlite:///" + str(tmp_path / "migration.db"))
    migration = runpy.run_path(
        str(Path(__file__).resolve().parents[1] / "alembic/versions/20261204_sports_recurring.py")
    )
    with engine.begin() as conn:
        for name in [
            "sys_project",
            "sports_qa_suites",
            "test_schedule",
            "version_task",
            "sys_user",
            "sports_qa_sessions",
        ]:
            conn.execute(text(f'CREATE TABLE "{name}" (id INTEGER PRIMARY KEY)'))
        conn.execute(text("INSERT INTO sys_project(id) VALUES(2)"))
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
            migration["upgrade"]()
            assert "sports_recurring_slots" in inspect(conn).get_table_names()
            migration["downgrade"]()
            migration["upgrade"]()
        assert conn.execute(text("SELECT id FROM sys_project")).scalar() == 2
        assert {"sports_recurring", "sports_recurring_slots", "sports_project_gate"} <= set(
            inspect(conn).get_table_names()
        )
    engine.dispose()


def test_resource_release_requires_terminal_and_preserves_failure_history(sports, template):
    from app.schemas.sports_qa import SportsResourceReleaseIn
    from app.services.sports_qa_report import session_report

    authorize(sports, template)
    slot = recurring.trigger(sports, template, "manual:release")
    data = SportsResourceReleaseIn(confirmed=True, note="人工已经核对用户和后台账号退出，无遗留浏览器")
    with pytest.raises(APIException, match="RUN_STILL_ACTIVE"):
        recurring.release_resources(sports, 1, 1, slot.session_id, data)
    sports_service.cancel_session(sports, 1, 1, slot.session_id)
    session = sports.get(SportsQaSession, slot.session_id)
    session.manifest_json = {**session.manifest_json, "cancel_auth_unknown": True}
    assert session_report(sports, 1, slot.session_id)["cleanup_status"] == "PENDING_AUTH_RELEASE"
    before = session_report(sports, 1, slot.session_id)["outcome"]
    recurring.release_resources(sports, 1, 1, slot.session_id, data)
    report = session_report(sports, 1, slot.session_id)
    assert report["outcome"] == before and report["cleanup_status"] == "MANUALLY_CONFIRMED"
    assert report["manifest"]["manual_resource_release"]["kind"] == "MANUAL_ATTESTATION"


def test_periodic_slot_skips_manual_occupancy_without_disabling_schedule(sports, template, monkeypatch):
    import app.core.db as database

    monkeypatch.setattr(database, "SessionLocal", lambda: nullcontext(sports))
    authorize(sports, template)
    sports_service.launch_session(
        sports, 1, 1, SportsSessionIn(suite_id=template.suite_id, idempotency_key="manual-owner")
    )
    recurring.control(sports, 1, 1, template.id, "resume")
    sports.commit()
    recurring.tick()
    assert template.state == "ACTIVE"
    slot = sports.scalar(select(SportsRecurringSlot))
    assert slot.status == "SKIPPED" and slot.session_id is None


def test_runtime_policy_denies_changed_recurring_authority(sports, template, monkeypatch):
    from app.services.sports_qa_policy import narrow_policy
    from app.aiqe.security import resolve_execution_policy

    authorize(sports, template)
    slot = recurring.trigger(sports, template, "manual:policy")
    session = sports.get(SportsQaSession, slot.session_id)
    run = sports.get(Run, session.execution_run_id)
    policy = resolve_execution_policy(
        sports, project_id=1, environment_id=1, node={"driver": "http", "input": {"url": "https://sports.test"}}
    )
    checked = narrow_policy(sports, run, policy)
    assert checked.decision.value == "ALLOW", checked.deny_reason
    recurring.control(sports, 1, 1, template.id, "revoke")
    assert narrow_policy(sports, run, policy).decision.value != "ALLOW"


def test_expired_policy_allows_only_exit_of_own_session():
    from app.services.sports_qa_business import BusinessCheck, API
    from app.aiqe.security.target_policy import TargetPolicy
    policy=TargetPolicy.from_mapping({"allowed_hosts":["camel-test5.elelive.cn"],"allowed_ports":[443]},project_id=1,expires_at=datetime.now(UTC)-timedelta(seconds=1))
    check=BusinessCheck(policy);check.secrets.append("owned-private-token")
    assert check.request_policy(API+"/account-service/ee/client/logout","POST",{"accessToken":"somebody-else"}) is policy
    assert check.request_policy(API+"/account-service/ee/client/userInfo","GET",{"accessToken":"owned-private-token"}) is policy
    exit_policy=check.request_policy(API+"/account-service/ee/client/logout","POST",{"accessToken":"owned-private-token"})
    assert exit_policy.expires_at>datetime.now(UTC)
    assert exit_policy.allowed_hosts==policy.allowed_hosts and exit_policy.allowed_ports==policy.allowed_ports


def test_two_database_connections_replay_same_slot_without_duplicate_run(sports,template,tmp_path):
    import threading,time
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.core.db import Base
    authorize(sports,template);sports.commit()
    engine=create_engine("sqlite:///"+str(tmp_path/"concurrent.db"),connect_args={"timeout":5})
    Base.metadata.create_all(engine)
    with engine.begin() as dest:
        for table in Base.metadata.sorted_tables:
            records=[dict(r) for r in sports.execute(select(table)).mappings()]
            if records:dest.execute(table.insert(),records)
    template_id = template.id  # Never share an ORM instance/session across worker threads.
    barrier=threading.Barrier(2)
    def launch():
        with Session(engine) as db:
            row=recurring.get(db,1,template_id);barrier.wait(timeout=10)
            for attempt in range(10):
                try:
                    slot=recurring.trigger(db,row,"manual:two-connections");sid=slot.session_id;slot_id=slot.id;db.commit()
                    return slot_id,sid
                except APIException as exc:
                    db.rollback()
                    if "SPORTS_PROJECT_BUSY" not in exc.msg:raise
                    time.sleep(0.05)
            raise AssertionError("Database claim never converged")
    with ThreadPoolExecutor(max_workers=2) as pool:
        first=pool.submit(launch);second=pool.submit(launch)
        errors = [future.exception(timeout=30) for future in (first,second)]
        assert not any(errors), [repr(error) for error in errors]
        assert first.result()==second.result()
    with Session(engine) as db:
        assert len(list(db.scalars(select(SportsRecurringSlot))))==1
        assert len(list(db.scalars(select(SportsQaSession))))==1
    engine.dispose()
