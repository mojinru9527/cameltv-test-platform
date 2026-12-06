"""Sports opt-in boundary, immutable approval, real AIQE dispatch and truthful reports."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.aiqe.models.run import NodeRun, RunAssertionResult, StepAttempt, TestRun as AiqeRun
from app.aiqe.security import upsert_target_policy
from app.aiqe.services.capability_registry import register_manifest
from app.core.config import settings
from app.core.deps import CurrentUser, get_current_user, get_db
from app.core.exceptions import APIException
from app.main import app
from app.models.api_asset import ApiEndpoint
from app.models.environment import Environment
from app.models.execution_job import ExecutionJob
from app.models.project import Project, ProjectMember
from app.models.rbac import Role
from app.models.user import User
from app.schemas.sports_qa import SportsSessionIn, SportsSuiteIn
from app.services import sports_qa_service as service
from app.services.sports_qa_report import consistency_result, session_report


def definition(url="https://sports.test/matches"):
    return {
        "name": "体育冒烟",
        "runner_node_id": "sports-node",
        "environment_id": 1,
        "origins": [url],
        "cases": [
            {
                "case_id": "S01",
                "title": "赛事列表",
                "platform": "api",
                "source_ref": "REQ-SPORTS-1",
                "node": {
                    "key": "S01",
                    "driver": "http",
                    "input": {"url": url, "method": "GET"},
                    "assertions": [
                        {
                            "assertion_key": "ok",
                            "oracle_layer": "REQ",
                            "oracle_ref": "REQ-SPORTS-1",
                            "type": "http_status",
                            "expected": 200,
                            "severity": "P0",
                        }
                    ],
                },
            }
        ],
    }


@pytest.fixture()
def sports(db_session, monkeypatch):
    monkeypatch.setattr(settings, "sports_qa_project_ids", "1")
    # Generic suite tests use the default non-recurring path, independent of a
    # developer's local sports .env; recurring fixtures explicitly opt in.
    monkeypatch.setattr(settings, "sports_schedule_enabled", False)
    db_session.add_all(
        [
            User(id=1, username="sports-owner", password="unused", status=1),
            Project(id=1, code="sports", name="体育", owner_id=1, status=1),
            Project(id=2, code="other", name="独立项目", owner_id=1, status=1),
            Environment(id=1, project_id=1, name="体育测试", base_url="https://sports.test"),
        ]
    )
    db_session.flush()
    role = Role(code="sports-tester", name="体育测试员", data_scope="project")
    db_session.add(role)
    db_session.flush()
    db_session.add_all(
        [
            ProjectMember(project_id=1, user_id=1, role_id=role.id),
            ProjectMember(project_id=2, user_id=1, role_id=role.id),
        ]
    )
    register_manifest(
        db_session,
        node_id="sports-node",
        driver_key="http",
        capabilities=["aiqe:http", "aiqe:playwright"],
        evidence_ref="fixture:capability",
    )
    from app.services.ai_agent_service import register_agent

    register_agent(db_session, "sports-node", 1, ["api", "aiqe:http", "aiqe:playwright"], issue_token=False)
    upsert_target_policy(
        db_session,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={"allowed_hosts": ["sports.test"], "allowed_methods": ["GET", "HEAD"]},
    )
    db_session.commit()
    return db_session


def approved(db):
    row = service.create_suite(db, 1, 1, SportsSuiteIn.model_validate(definition()))
    return service.approve_suite(db, 1, 1, row.id, row.checksum, 24)


def test_reclaimed_sports_claim_appends_attempt_and_never_rewrites_unknown_result(sports):
    from app.services.sports_qa_recovery import claim_attempt

    record = session(sports)
    run = sports.get(AiqeRun, record.execution_run_id)
    node = sports.scalar(select(NodeRun).where(NodeRun.run_id == run.id))
    job = sports.get(ExecutionJob, node.execution_job_id)
    job.status, job.node_id, job.attempt = "running", "sports-node", 1
    job.claimed_at = datetime.now(UTC)
    before = claim_attempt(sports, run, node, job)
    assert before is not None and before.fencing_token == 1
    before.status = "RUNNING"
    job.attempt = 2
    recovered = claim_attempt(sports, run, node, job)
    assert recovered.id != before.id and recovered.attempt_no == 2
    assert before.status == "ERROR" and before.error_json["unknown_result"]
    assert before.fencing_token == 1 and recovered.fencing_token == node.fencing_token == 2
    assert claim_attempt(sports, run, node, job).id == recovered.id
    assert len(list(sports.scalars(select(StepAttempt).where(StepAttempt.node_run_id == node.id)))) == 2
    assert node.attempt_count == 2


def test_recovery_does_not_change_other_projects_or_terminal_results(sports):
    from app.services.sports_qa_recovery import claim_attempt

    record = session(sports)
    run = sports.get(AiqeRun, record.execution_run_id)
    node = sports.scalar(select(NodeRun).where(NodeRun.run_id == run.id))
    job = sports.get(ExecutionJob, node.execution_job_id)
    job.status, job.attempt = "running", 1
    before = claim_attempt(sports, run, node, job)
    job.attempt = 2
    run.source_type = "manual"
    assert claim_attempt(sports, run, node, job).id == before.id
    assert node.attempt_count == 1
    run.source_type, run.status = "sports_qa", "CANCELED"
    assert claim_attempt(sports, run, node, job).id == before.id
    assert before.status != "ERROR"


def session(db):
    suite = approved(db)
    return service.launch_session(db, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="test-1"))


def test_disabled_by_default_and_other_project_untouched(sports):
    assert service.enabled(1) and not service.enabled(2)
    with pytest.raises(APIException, match="SPORTS_QA_DISABLED"):
        service.create_suite(sports, 2, 1, SportsSuiteIn.model_validate(definition()))
    assert not list(sports.scalars(select(ExecutionJob)))


def test_no_execution_before_real_approval(sports):
    suite = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(definition()))
    with pytest.raises(APIException, match="APPROVAL_REQUIRED"):
        service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="a"))
    assert sports.scalar(select(ExecutionJob)) is None


def test_launch_is_asynchronous_and_idempotent(sports):
    row = session(sports)
    jobs = list(sports.scalars(select(ExecutionJob)))
    assert len(jobs) == 1 and jobs[0].status == "pending"
    again = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=row.suite_id, idempotency_key="test-1"))
    assert again.id == row.id
    assert sports.get(AiqeRun, row.execution_run_id).source_type == "sports_qa"
    with pytest.raises(APIException, match="IDEMPOTENCY_CONFLICT"):
        service.launch_session(
            sports, 1, 1, SportsSessionIn(suite_id=row.suite_id, idempotency_key="test-1", build_ref="changed")
        )


def test_tampered_and_expired_suite_rejected(sports):
    suite = approved(sports)
    suite.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    with pytest.raises(APIException, match="APPROVAL_REQUIRED"):
        service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="expired"))
    suite.expires_at = datetime.now(UTC) + timedelta(days=1)
    suite.definition_json = {**suite.definition_json, "name": "tampered"}
    with pytest.raises(APIException, match="SUITE_CHANGED"):
        service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="tamper"))


@pytest.mark.parametrize(
    "change,code",
    [
        (lambda d: d["cases"][0]["node"]["input"].update(method="POST"), "WRITE_NOT_SUPPORTED"),
        (lambda d: d["cases"][0]["node"].update(assertions=[]), "ASSERTIONS_REQUIRED"),
        (lambda d: d["cases"][0]["node"]["input"].update(url="https://outside.test"), "TARGET_NOT_APPROVED"),
        (lambda d: d["cases"][0]["node"]["input"].update(headers={"Authorization": "plain-secret"}), "SECRET_LITERAL"),
        (lambda d: d["cases"][0]["node"].update(retry_policy={"max_attempts": 2}), "RETRY_NOT_SUPPORTED"),
    ],
)
def test_invalid_assets_fail_closed(sports, change, code):
    data = copy.deepcopy(definition())
    change(data)
    with pytest.raises(APIException, match=code):
        service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(data))


def test_production_and_cross_project_environment_rejected(sports):
    env = sports.get(Environment, 1)
    env.is_production = True
    with pytest.raises(APIException, match="PRODUCTION_DENIED"):
        service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(definition()))
    env.is_production = False
    env.project_id = 2
    with pytest.raises(APIException, match="ENVIRONMENT_NOT_FOUND"):
        service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(definition()))


def test_actual_target_contracts_are_scoped(sports):
    sports.add_all(
        [
            ApiEndpoint(id=1, project_id=1, service_id=1, path="/sports", method="GET", version="v1"),
            ApiEndpoint(id=2, project_id=2, service_id=2, path="/private", method="GET"),
        ]
    )
    sports.flush()
    assert service.read_target_contracts(sports, 1)[0]["path"] == "/sports"
    with pytest.raises(APIException, match="ENDPOINT_NOT_FOUND"):
        service.read_target_contracts(sports, 1, [2])


def test_ai_design_only_returns_draft_and_redacts_source(sports, monkeypatch):
    from app.services import ai_client

    sports.add(
        ApiEndpoint(
            id=1,
            project_id=1,
            service_id=1,
            path="/matches",
            method="GET",
            request_schema='{"password":"sensitive-example-value"}',
        )
    )
    sports.flush()
    calls = []

    def controlled_model(_db, project_id, **kwargs):
        calls.append(kwargs)
        assert project_id == 1 and "sensitive-example-value" not in kwargs["user_message"]
        return {"content": '{"cases":[{"endpoint_id":1,"title":"match query"}]}'}

    monkeypatch.setattr(ai_client, "chat_completions_full", controlled_model)
    result = service.design_cases(sports, 1, "赛事回归", [1])
    assert result["status"] == "DRAFT" and calls
    assert sports.scalar(select(ExecutionJob)) is None


def test_cancel_revokes_job_and_retains_history(sports):
    row = session(sports)
    service.cancel_session(sports, 1, 1, row.id)
    report = session_report(sports, 1, row.id)
    assert report["status"] == "CANCELED" and report["outcome"] == "BLOCKED"
    assert sports.scalar(select(ExecutionJob)).status == "canceled"


def test_running_cancel_closes_attempt_and_duplicate_preserves_terminal_result(sports):
    from app.services.sports_qa_recovery import claim_attempt

    row = session(sports)
    run = sports.get(AiqeRun, row.execution_run_id)
    node = sports.scalar(select(NodeRun).where(NodeRun.run_id == run.id))
    job = sports.get(ExecutionJob, node.execution_job_id)
    run.status, job.status, job.attempt = "RUNNING", "running", 1
    attempt = claim_attempt(sports, run, node, job)
    assert attempt.status == "RUNNING"
    service.cancel_session(sports, 1, 1, row.id)
    assert attempt.status == "CANCELED" and attempt.error_json["unknown_result"]
    finished = attempt.finished_at
    service.cancel_session(sports, 1, 1, row.id)
    assert attempt.finished_at == finished
    assert len(list(sports.scalars(select(StepAttempt)))) == 1
    assert job.status == "canceled"


def test_cancel_completed_sports_run_returns_conflict_without_rewriting_history(sports):
    row = session(sports)
    run = sports.get(AiqeRun, row.execution_run_id)
    run.status = "COMPLETED"
    with pytest.raises(APIException, match="RUN_TERMINAL"):
        service.cancel_session(sports, 1, 1, row.id)
    assert run.status == "COMPLETED"


def test_missing_evidence_never_passes(sports):
    row = session(sports)
    node = sports.scalar(select(NodeRun))
    node.status = "PASSED"
    run = sports.get(AiqeRun, row.execution_run_id)
    run.status, run.outcome = "COMPLETED", "PASS"
    attempt = StepAttempt(node_run_id=node.id, step_key="S01", attempt_no=1, status="PASSED")
    sports.add(attempt)
    sports.flush()
    sports.add(
        RunAssertionResult(step_attempt_id=attempt.id, assertion_key="ok", assertion_type="http_status", status="PASS")
    )
    sports.flush()
    report = session_report(sports, 1, row.id)
    assert report["outcome"] == "BLOCKED"
    assert report["cases"][0]["outcome"] == "NOT_PROVEN"
    assert report["total"] == 1 and report["passed"] == 0


def test_preflight_explicit_approval_and_capability(sports):
    suite = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(definition()))
    result = service.preflight(sports, 1, suite.id)
    assert not result["ok"] and not result["approval_valid"]
    service.approve_suite(sports, 1, 1, suite.id, suite.checksum, 24)
    assert service.preflight(sports, 1, suite.id)["ok"]


def test_approval_cannot_extend_expired_business_fixture(sports):
    raw = definition()
    raw["fixture_expires_at"] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    suite = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(raw))
    service.approve_suite(sports, 1, 1, suite.id, suite.checksum, 24)
    report = service.preflight(sports, 1, suite.id)
    assert report["approval_valid"] is True
    assert report["ok"] is False
    assert any(issue["code"] == "FIXTURE_EXPIRED" for issue in report["issues"])


def test_api_permission_and_project_isolation(sports):
    permissions = ["mission:list", "mission:execute", "execution:manage"]
    current_project = [1]
    app.dependency_overrides[get_db] = lambda: sports
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        user=sports.get(User, 1),
        permissions=permissions.copy(),
        system_permissions=permissions.copy(),
        project_id=current_project[0],
    )
    try:
        with TestClient(app) as client:
            created = client.post("/api/v1/sports-qa/suites", json=definition())
            assert created.status_code == 201, created.text
            suite = created.json()["data"]
            permissions.remove("execution:manage")
            assert (
                client.post(
                    f"/api/v1/sports-qa/suites/{suite['id']}/approve", json={"expected_checksum": suite["checksum"]}
                ).status_code
                == 403
            )
            current_project[0] = 2
            assert client.get("/api/v1/sports-qa/status").json()["data"]["enabled"] is False
            assert client.get(f"/api/v1/sports-qa/suites/{suite['id']}/preflight").status_code == 404
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "change,expected",
    [({}, "CONSISTENT"), ({"value": "different"}, "INCONSISTENT"), ({"identity": "other"}, "UNVERIFIABLE")],
)
def test_consistency_checks_entity_and_value(change, expected):
    rule = {
        "rule_id": "r",
        "source_ref": "REQ",
        "identity_output": "identity",
        "value_output": "value",
        "sla_seconds": 5,
    }
    left = {
        "outcome": "PASS",
        "outputs": {"identity": "1", "value": "same"},
        "observed_at": datetime.now(UTC).isoformat(),
    }
    right = {**left, "outputs": {**left["outputs"], **change}}
    assert consistency_result(rule, left, right)["status"] == expected


def test_trace_is_redacted_inside_archive_not_scanned_as_compressed_text():
    import io
    import json
    import zipfile
    from app.services.sports_qa_evidence import sanitize_trace
    from app.services.execution_evidence_store import EvidenceStoreError

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "trace.trace",
            json.dumps(
                {
                    "type": "before",
                    "params": {"cookies": [{"value": "private-cookie-value"}], "email": "private@example.com"},
                }
            ),
        )
        archive.writestr("resources/source.txt", "Authorization: Bearer private-cookie-value")
    cleaned = sanitize_trace(buffer.getvalue(), ["private-cookie-value"])
    with zipfile.ZipFile(io.BytesIO(cleaned)) as archive:
        for name in archive.namelist():
            assert b"private-cookie-value" not in archive.read(name)
            assert b"private@example.com" not in archive.read(name)
        assert json.loads(archive.read("trace.trace"))["params"]["cookies"] == "***"
    with pytest.raises(EvidenceStoreError):
        sanitize_trace(b"not-a-zip")


def test_runtime_policy_cannot_expand_frozen_sports_scope(sports):
    from app.aiqe.security import resolve_execution_policy, PolicyDecision

    row = session(sports)
    run = sports.get(AiqeRun, row.execution_run_id)
    upsert_target_policy(
        sports,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={
            "allowed_hosts": ["sports.test", "other.test"],
            "allowed_ports": [443],
            "allowed_methods": ["GET", "POST"],
        },
    )
    policy = resolve_execution_policy(sports, run)
    assert policy.decision is PolicyDecision.ALLOW
    assert policy.allows_host("sports.test") and not policy.allows_host("other.test")
    assert "POST" not in policy.allowed_methods
    row.manifest_json = {
        **row.manifest_json,
        "approval_expires_at": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
    }
    assert resolve_execution_policy(sports, run).decision is PolicyDecision.DENY


@pytest.mark.parametrize("with_candidate", [False, True])
def test_real_http_browser_admin_runner_roundtrip(sports, monkeypatch, tmp_path, with_candidate):
    """Real loopback HTTP + Chromium; actual claim/upload/report APIs, no fake executor."""
    import importlib.util
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from pathlib import Path

    from app.services import ai_agent_service

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/admin" and "sports_session=controlled-auth-value" not in self.headers.get("Cookie", ""):
                self.send_response(401)
                self.end_headers()
                self.wfile.write(b"Unauthorized")
                return
            content = (
                json.dumps({"id": "sports-demo", "name": "Sports demo"}).encode()
                if self.path == "/api/matches"
                else b"<!doctype html><html><head><title>sports-demo</title></head><body>Sports demo</body></html>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json" if self.path.startswith("/api") else "text/html")
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv(
        "AIQE_SECRET_SPORTS_ADMIN_STATE",
        json.dumps(
            {
                "cookies": [
                    {
                        "name": "sports_session",
                        "value": "controlled-auth-value",
                        "domain": "127.0.0.1",
                        "path": "/",
                        "expires": -1,
                        "httpOnly": True,
                        "secure": False,
                        "sameSite": "Lax",
                    }
                ],
                "origins": [],
            }
        ),
    )
    from app.aiqe.services import artifact_service
    from app.aiqe.services.artifact_storage import LocalArtifactStorage

    monkeypatch.setattr(artifact_service, "get_storage_backend", lambda: LocalArtifactStorage(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "execution_evidence_storage_dir", str(tmp_path / "bundles"))
    sports.get(Environment, 1).base_url = base
    upsert_target_policy(
        sports,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={
            "allowed_hosts": ["127.0.0.1"],
            "allowed_ports": [server.server_port],
            "allow_private_cidrs": ["127.0.0.0/8"],
            "allowed_methods": ["GET", "HEAD"],
        },
    )
    data = definition(base + "/api/matches")
    data["cases"][0]["node"]["outputs"] = {"identity": "$.json.id", "value": "$.json.name"}
    for case_id, platform, path in [("S06", "web", "/"), ("S11", "admin", "/admin")]:
        data["cases"].append(
            {
                "case_id": case_id,
                "title": f"Controlled {platform}",
                "platform": platform,
                "source_ref": "CONTROLLED-DEMO",
                "node": {
                    "driver": "playwright",
                    "input": {
                        "url": base + path,
                        "actions": [{"type": "assert_text", "selector": "body", "expected": "Sports demo"}],
                    },
                    "outputs": {"identity": "$.title", "value": "$.body_text"},
                    "assertions": [
                        {
                            "assertion_key": "body",
                            "oracle_layer": "REQ",
                            "oracle_ref": "CONTROLLED-DEMO",
                            "type": "text_contains",
                            "expected": "Sports demo",
                            "severity": "P0",
                        }
                    ],
                },
            }
        )
    data["consistency_rules"] = [
        {
            "rule_id": "match-title",
            "source_ref": "CONTROLLED-DEMO",
            "left_case": "S01",
            "right_case": "S06",
            "identity_output": "identity",
            "value_output": "value",
            "sla_seconds": 60,
        }
    ]
    data["cases"][-1]["node"]["input"]["sports_storage_state"] = "${SECRET:SPORTS_ADMIN_STATE}"
    suite = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(data))
    service.approve_suite(sports, 1, 1, suite.id, suite.checksum, 1)
    if with_candidate:
        from app.models.version_task import VersionTask
        from app.schemas.sports_qa_candidate import (
            CandidateCreate, CandidateReview, CandidateBindingCreate, CandidateBindingLaunch,
        )
        from app.services import sports_qa_candidates as candidates, sports_qa_bindings as bindings

        sports.add(VersionTask(id=99, project_id=1, environment_id=1, version="controlled-candidate-loopback"))
        sports.add(ApiEndpoint(id=999, project_id=1, service_id=1, method="GET", path="/api/matches"))
        sports.flush()
        proposal = {"cases": [{"endpoint_id": 999, "title": "Controlled API candidate", "expected": "HTTP 200",
                               "source_ref": "api_endpoint:999:batch:0", "questions": []}]}
        monkeypatch.setattr("app.services.ai_client.chat_completions_full", lambda *args, **kwargs: {
            "content": json.dumps(proposal), "model_name": "controlled-fixture", "model_provider": "fixture",
        })
        candidate = candidates.create(sports, 1, 1, CandidateCreate(
            goal="CONTROLLED FIXTURE: link actual API/Web/Admin runner evidence", endpoint_ids=[999],
            version_task_id=99, idempotency_key="controlled-candidate",
        ))
        candidates.review(sports, 1, 1, candidate.id, CandidateReview(
            expected_checksum=candidate.checksum, confirmed=True, decision="REVIEWED",
            note="Controlled fixture review, never a real-project approval",
        ))
        binding = bindings.create(sports, 1, 1, CandidateBindingCreate(
            candidate_id=candidate.id, suite_id=suite.id, version_task_id=99,
            expected_candidate_checksum=candidate.checksum, expected_review_checksum=service.digest(candidate.review),
            expected_suite_checksum=suite.checksum, mappings=[{"candidate_index": 1, "suite_case_id": "S01"}],
            note="Controlled fixture maps an HTTP expectation to actual HTTP assertion",
            confirmed=True, idempotency_key="controlled-binding",
        ))
        row = bindings.launch(sports, 1, 1, binding.id, CandidateBindingLaunch(idempotency_key="real-demo-bound"))
    else:
        row = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="real-demo"))
    _, token = ai_agent_service.register_agent(sports, "sports-node", 1, ["api", "aiqe:http", "aiqe:playwright"])
    sports.commit()
    runner_path = Path(__file__).resolve().parents[3] / "scripts/qa/aiqe_local_runner.py"
    spec = importlib.util.spec_from_file_location("sports_real_runner", runner_path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    app.dependency_overrides[get_db] = lambda: sports
    try:
        with TestClient(app) as client:
            for _ in range(3):
                result = runner.run_once(client, {"X-AI-Agent-Token": token}, "sports-node")
                assert result["claimed"], result
        report = session_report(sports, 1, row.id)
        from app.aiqe.models.event import RunEvent

        rejections = [
            event.payload_json
            for event in sports.scalars(
                select(RunEvent).where(
                    RunEvent.run_id == row.execution_run_id, RunEvent.event_type == "artifact.rejected"
                )
            )
        ]
        assert report["outcome"] == "PASS", json.dumps(
            {
                "report": report,
                "rejections": rejections,
                "job_errors": [
                    {"error": job.error_message, "detail": json.loads(job.result_json).get("detail")}
                    for job in sports.scalars(select(ExecutionJob))
                ],
            },
            ensure_ascii=False,
            default=str,
        )
        assert report["passed"] == 3 and report["first_passed"] == 3
        assert report["consistency"][0]["status"] == "CONSISTENT"
        if with_candidate:
            assert report["candidate_trace"]["status"] == "PASS"
            assert report["candidate_trace"]["candidate_id"] == candidate.id
            assert report["candidate_trace"]["version_task_id"] == 99
            assert report["candidate_trace"]["cases"][0]["artifact_ids"]
            assert bindings.binding_detail(sports, 1, binding.id)["runs"][0]["session_id"] == row.id
        import os

        export_dir = os.environ.get("SPORTS_QA_EXPORT_DIR")
        if export_dir:
            from app.aiqe.models.artifact import RunArtifact

            root = Path(export_dir) / "candidate-linked" if with_candidate else Path(export_dir)
            root.mkdir(parents=True, exist_ok=True)
            (root / "controlled-demo-report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
            )
            for artifact in sports.scalars(select(RunArtifact)):
                extension = {"SCREENSHOT": ".png", "PLAYWRIGHT_TRACE": ".zip"}.get(artifact.artifact_type)
                if extension:
                    content = Path(artifact.storage_uri.removeprefix("file://")).read_bytes()
                    (root / f"{artifact.node_run_id}-{artifact.id}{extension}").write_bytes(content)
        # Tamper one stored response: even the successful run must stop proving PASS.
        from app.aiqe.models.artifact import RunArtifact

        artifact = sports.scalar(select(RunArtifact).where(RunArtifact.artifact_type == "HTTP_RESPONSE"))
        Path(artifact.storage_uri.removeprefix("file://")).write_bytes(b"tampered")
        tampered = session_report(sports, 1, row.id)
        assert tampered["outcome"] == "BLOCKED"
        if with_candidate:
            assert tampered["candidate_trace"]["status"] == "NOT_PROVEN"
        if export_dir:
            (root / "controlled-demo-tampered.json").write_text(
                json.dumps(tampered, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
            )
    finally:
        app.dependency_overrides.clear()
        server.shutdown()
        server.server_close()


def test_dynamic_sessions_keep_approved_rules_but_bind_new_data_each_round(sports, monkeypatch):
    import json
    from pathlib import Path
    from app.aiqe.security import resolve_execution_policy, PolicyDecision
    from app.services import sports_qa_match_selection as live
    from app.services.sports_qa_policy import narrow_policy

    source = json.loads(
        (Path(__file__).resolve().parents[3] / "docs/sports-qa/suite.test5-15.auto-live.json").read_text(
            encoding="utf-8"
        )
    )
    source["runner_node_id"] = "sports-node"
    sports.get(Environment, 1).base_url = live.API
    upsert_target_policy(
        sports,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={
            "allowed_hosts": ["camel-test5.elelive.cn", "camelive-g3-test5.elelive.cn", "camel-admintest5.elelive.cn"],
            "allowed_methods": ["GET", "HEAD", "POST"],
            "allowed_ports": [443],
            "read_post_urls": source["read_query_urls"],
        },
    )
    monkeypatch.setenv("AIQE_SECRET_SPORTS_ADMIN_STATE", '{"cookies":[],"origins":[]}')
    suite = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(source))
    service.approve_suite(sports, 1, 1, suite.id, suite.checksum, 24)
    approved_hash = suite.checksum
    calls = []

    def discover(selection, policy):
        calls.append(policy)
        now = datetime.now(UTC)
        identity = "match" + str(len(calls))
        return {
            "mode": "live_football",
            "status": "SELECTED",
            "message": "selected",
            "day": now.astimezone(live.SHANGHAI).strftime("%Y%m%d"),
            "selected_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=30)).isoformat(),
            "match": {
                "id": identity,
                "home": "Home Team",
                "away": "Away Team",
                "status_id": 2,
                "path": "/football/match-home-vs-away/live/" + identity,
            },
            "observations": [],
        }

    monkeypatch.setattr(live, "discover_match", discover)
    first = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="live-round-1"))
    second = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="live-round-2"))
    repeated = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="live-round-1"))
    assert repeated.id == first.id and len(calls) == 2
    assert first.manifest_json["match_selection"]["match"]["id"] == "match1"
    assert second.manifest_json["match_selection"]["match"]["id"] == "match2"
    assert suite.checksum == approved_hash and suite.definition_json["match_selection"]
    run = sports.get(AiqeRun, first.execution_run_id)
    assert "${SPORTS_MATCH:" not in str(run.workflow_snapshot_json)
    policy = resolve_execution_policy(
        sports, project_id=1, environment_id=1, node={"driver": "http", "input": {"url": live.API}}
    )
    assert narrow_policy(sports, run, policy).decision is PolicyDecision.ALLOW
    run.workflow_snapshot_json = copy.deepcopy(run.workflow_snapshot_json)
    run.workflow_snapshot_json["nodes"][0]["assertions"][0]["expected"] = 201
    assert narrow_policy(sports, run, policy).reason_code == "SPORTS_SELECTION_CHANGED"
    assert suite.approved_by == 1 and suite.checksum == approved_hash

    def no_live(selection, policy):
        value = discover(selection, policy)
        value.update(status="NO_LIVE_MATCH", match=None, message="No current live match")
        return value

    monkeypatch.setattr(live, "discover_match", no_live)
    empty = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="no-live-round"))
    empty_run = sports.get(AiqeRun, empty.execution_run_id)
    assert (
        sum(
            node["input"].get("_sports_blocked_reason", "").startswith("NO_LIVE_MATCH")
            for node in empty_run.workflow_snapshot_json["nodes"]
        )
        == 6
    )
    assert not next(node for node in empty_run.workflow_snapshot_json["nodes"] if node["key"] == "S04")["input"].get(
        "_sports_blocked_reason"
    )
    assert narrow_policy(sports, empty_run, policy).decision is PolicyDecision.ALLOW
    same_selection = copy.deepcopy(first.manifest_json["match_selection"])
    same_selection["selected_at"] = datetime.now(UTC).isoformat()
    same_selection["expires_at"] = (datetime.now(UTC) + timedelta(minutes=30)).isoformat()
    monkeypatch.setattr(live, "discover_match", lambda *a: same_selection)
    same = service.launch_session(
        sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="same-match-new-round")
    )
    same_run = sports.get(AiqeRun, same.execution_run_id)
    assert same_run.workflow_snapshot_id == run.workflow_snapshot_id
    assert (
        same.id != first.id
        and same.manifest_json["match_selection"]["selected_at"]
        != first.manifest_json["match_selection"]["selected_at"]
    )
    assert narrow_policy(sports, same_run, policy).decision is PolicyDecision.ALLOW
    from app.aiqe.models.workflow import WorkflowDefinition

    sports.get(WorkflowDefinition, suite.workflow_id).approval_status = "draft"
    count = len(calls)
    with pytest.raises(APIException, match="WORKFLOW_NOT_APPROVED"):
        service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="revoked-rule"))
    assert len(calls) == count


def test_report_keeps_exclusions_separate_from_passed_and_failed(sports):
    source = definition()
    source["excluded_cases"] = [
        {"case_id": "S09", "reason": "user accepts known Test5 issue", "source_ref": "USER-20261204"}
    ]
    suite = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(source))
    service.approve_suite(sports, 1, 1, suite.id, suite.checksum, 24)
    row = service.launch_session(sports, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="explicit-exclusion"))
    report = session_report(sports, 1, row.id)
    assert report["total"] == 1 and report["scope_total"] == 2
    assert report["passed"] == 0 and report["not_run"] == 1
    assert report["excluded_cases"][0]["case_id"] == "S09"
