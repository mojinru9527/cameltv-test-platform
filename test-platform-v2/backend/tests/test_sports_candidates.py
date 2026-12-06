"""Controlled model proposals: persistence, review isolation and no dispatch."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core.deps import CurrentUser, get_current_user, get_db
from app.core.exceptions import APIException
from app.main import app
from app.models.api_asset import ApiEndpoint
from app.models.sports_qa import SportsQaSession, SportsQaSuite
from app.models.sports_qa_candidate import SportsQaCandidate
from app.models.user import User
from app.schemas.sports_qa_candidate import CandidateCreate, CandidateReview
from app.services import sports_qa_candidates as service
from tests.test_sports_qa import sports  # noqa: F401


@pytest.fixture()
def prepared(sports, monkeypatch):  # noqa: F811
    sports.add(ApiEndpoint(id=901, project_id=1, service_id=1, method="GET", path="/matches", summary="赛事列表"))
    sports.flush()
    proposal = {"cases": [{"endpoint_id": 901, "title": "赛事契约", "expected": "按接口契约返回列表",
                           "source_ref": "api_endpoint:901:batch:0", "questions": []}]}
    calls = []

    def model(*args, **kwargs):
        calls.append(kwargs)
        return {"content": json.dumps(proposal), "model_name": "controlled-fixture", "model_provider": "fixture"}

    monkeypatch.setattr(service.ai_client, "chat_completions_full", model)
    data = CandidateCreate(goal="主流程回归候选", endpoint_ids=[901], idempotency_key="one-request")
    return sports, proposal, calls, data


def decision(row, **kwargs):
    return CandidateReview(expected_checksum=row.checksum, confirmed=True, decision="REVIEWED",
                           note="人工核对来源及业务预期一致", **kwargs)


def test_persist_reload_replay_and_review_are_not_execution_authority(prepared):
    db, proposal, calls, data = prepared
    row = service.create(db, 1, 1, data)
    db.commit()
    candidate_id = row.id
    db.expunge_all()
    row = service.create(db, 1, 1, data)
    assert row.id == candidate_id and len(calls) == 1
    assert row.payload["cases"] == proposal["cases"]
    assert row.payload["model"]["name"] == "controlled-fixture"
    request = decision(row)
    assert service.review(db, 1, 1, row.id, request).status == "REVIEWED"
    assert service.review(db, 1, 1, row.id, request).id == row.id
    db.commit()
    assert service.list_candidates(db, 1)[0]["reviewed_by"] == 1
    for model in [SportsQaSession, SportsQaSuite]:
        assert db.scalar(select(func.count()).select_from(model)) == 0
    assert row.payload["cases"] == proposal["cases"]


@pytest.mark.parametrize("kind", ["unknown_endpoint", "wrong_ref", "code", "extra", "empty", "secret"])
def test_untrusted_model_output_is_rejected_before_persistence(prepared, kind):
    db, proposal, _, data = prepared
    case = proposal["cases"][0]
    if kind == "unknown_endpoint":
        case["endpoint_id"] = 902
    elif kind == "wrong_ref":
        case["source_ref"] = "platform.openapi"
    elif kind == "code":
        case["node"] = {"driver": "http"}
    elif kind == "extra":
        proposal["approved_by"] = 1
    elif kind == "empty":
        proposal["cases"] = []
    else:
        case["expected"] = "password=private-value"
    with pytest.raises(APIException):
        service.create(db, 1, 1, data)
    assert not db.scalar(select(func.count()).select_from(SportsQaCandidate))


@pytest.mark.parametrize("kind", ["question", "empty", "source_drift", "scope", "checksum", "tamper"])
def test_review_rejects_unresolved_changed_or_tampered_evidence(prepared, kind):
    db, proposal, _, data = prepared
    if kind == "question":
        proposal["cases"][0]["questions"] = ["预期由谁确认？"]
    row = service.create(db, 1, 1, data)
    cases = copy.deepcopy(proposal["cases"])
    if kind == "empty":
        cases[0]["expected"] = " "
        cases[0]["questions"] = ["缺少预期"]
    if kind == "source_drift":
        db.get(ApiEndpoint, 901).version = "changed"
        db.flush()
    if kind == "scope":
        cases.append(copy.deepcopy(cases[0]))
    if kind == "tamper":
        row.payload = {**row.payload, "goal": "changed"}
    request = decision(row, cases=cases)
    if kind == "checksum":
        request.expected_checksum = "0" * 64
    with pytest.raises(APIException):
        service.review(db, 1, 1, row.id, request)
    assert row.status == "DRAFT" and row.reviewed_by is None


def test_reviewer_resolves_questions_without_overwriting_original(prepared):
    db, proposal, _, data = prepared
    proposal["cases"][0].update(expected="", questions=["请确认列表字段"])
    row = service.create(db, 1, 1, data)
    cases = copy.deepcopy(proposal["cases"])
    cases[0].update(expected="按已核对契约返回列表字段", questions=[])
    service.review(db, 1, 1, row.id, decision(row, cases=cases))
    assert row.payload["cases"][0]["questions"]
    assert row.review["cases"][0]["expected"] == cases[0]["expected"]
    with pytest.raises(APIException):
        service.review(db, 1, 1, row.id, decision(row))


def test_reject_is_final_and_does_not_require_resolving_expectations(prepared):
    db, _, _, data = prepared
    row = service.create(db, 1, 1, data)
    request = CandidateReview(expected_checksum=row.checksum, confirmed=True, decision="REJECTED",
                              note="业务范围不符请重新生成建议")
    assert service.review(db, 1, 1, row.id, request).status == "REJECTED"
    assert service.review(db, 1, 1, row.id, request).status == "REJECTED"
    with pytest.raises(APIException):
        service.review(db, 1, 1, row.id, decision(row))


@pytest.mark.parametrize("kind", [
    "project", "endpoint", "version", "idempotency", "goal_secret", "unavailable", "truncated",
])
def test_request_boundaries(prepared, monkeypatch, kind):
    db, _, calls, data = prepared
    project = 1
    if kind == "project":
        project = 2
    elif kind == "endpoint":
        data.endpoint_ids = [902]
    elif kind == "version":
        data.version_task_id = 99
    elif kind == "idempotency":
        service.create(db, 1, 1, data)
        data.goal = "变更后的内容"
    elif kind == "goal_secret":
        data.goal = "password=private-value"
    elif kind == "unavailable":
        def unavailable(*args, **kwargs):
            raise service.ai_client.AiClientUnavailableError("sensitive provider data")
        monkeypatch.setattr(service.ai_client, "chat_completions_full", unavailable)
    else:
        monkeypatch.setattr(service.ai_client, "chat_completions_full", lambda *args, **kwargs: {"truncated": True})
    with pytest.raises(APIException) as error:
        service.create(db, project, 1, data)
    assert "sensitive" not in error.value.msg
    if kind in {"project", "endpoint", "version", "goal_secret"}:
        assert not calls


def test_api_permissions_and_cross_project_review(prepared):
    db, _, calls, data = prepared
    permissions = ["mission:list"]
    current = CurrentUser(user=db.get(User, 1), project_id=1, permissions=permissions, system_permissions=permissions)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/sports-qa/candidates").status_code == 200
            assert client.post("/api/v1/sports-qa/candidates", json=data.model_dump()).status_code == 403
            assert not calls
            permissions.append("mission:execute")
            response = client.post("/api/v1/sports-qa/candidates", json=data.model_dump())
            assert response.status_code == 201, response.text
            row = db.get(SportsQaCandidate, response.json()["data"]["id"])
            url = f"/api/v1/sports-qa/candidates/{row.id}/review"
            body = decision(row).model_dump()
            assert client.post(url, json=body).status_code == 403
            permissions.append("execution:manage")
            current.project_id = 2
            assert client.post(url, json=body).status_code == 404
            current.project_id = 1
            body["confirmed"] = False
            assert client.post(url, json=body).status_code == 422
            body["confirmed"] = True
            assert client.post(url, json=body).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_candidate_migration_roundtrip_on_sqlite(tmp_path):
    path = Path(__file__).parents[1] / "alembic/versions/20261206_sports_candidates.py"
    spec = importlib.util.spec_from_file_location("candidate_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite:///" + str(tmp_path / "migration.db"))
    with engine.begin() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        for name in ["sys_project", "sys_user", "version_task"]:
            connection.exec_driver_sql(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY)")
            connection.exec_driver_sql(f"INSERT INTO {name}(id) VALUES (1),(2)")
        operations = Operations(MigrationContext.configure(connection))
        with Operations.context(operations.migration_context):
            migration.upgrade()
            migration.upgrade()
            connection.exec_driver_sql("INSERT INTO sports_qa_candidates (id, project_id, requested_by, "
                                       "idempotency_key, request_checksum, checksum, payload, status, "
                                       "created_at, updated_at) VALUES ('id',1,1,'key','hash','hash','{}',"
                                       "'DRAFT',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)")
            migration.downgrade()
            migration.upgrade()
            assert connection.exec_driver_sql("SELECT count(*) FROM sports_qa_candidates").scalar() == 0
            assert connection.exec_driver_sql("SELECT count(*) FROM sys_project").scalar() == 2
    engine.dispose()


def test_two_connections_create_same_candidate_and_cannot_overwrite_review(prepared, monkeypatch, tmp_path):
    import sqlite3
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session

    db, proposal, _, data = prepared
    db.commit()
    path = tmp_path / "concurrent.db"
    with db.bind.connect() as source:
        target = sqlite3.connect(path)
        source.connection.driver_connection.backup(target)
        target.close()
    engine = create_engine("sqlite:///" + str(path), connect_args={"timeout": 10})
    barrier = threading.Barrier(2)

    def model(*args, **kwargs):
        barrier.wait(timeout=10)
        return {"content": json.dumps(proposal)}

    monkeypatch.setattr(service.ai_client, "chat_completions_full", model)

    def create():
        with Session(engine) as session:
            row = service.create(session, 1, 1, data)
            candidate_id = row.id
            session.commit()
            return candidate_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: create(), range(2)))
    assert ids[0] == ids[1]
    with Session(engine) as first, Session(engine) as stale:
        row = service._get(first, 1, ids[0])
        old = service._get(stale, 1, ids[0])
        checksum = old.checksum
        service.review(first, 1, 1, row.id, decision(row))
        first.commit()
        request = CandidateReview(expected_checksum=checksum, confirmed=True, decision="REJECTED",
                                  note="另一连接试图覆盖先前审核结果")
        with pytest.raises(APIException):
            service.review(stale, 1, 1, ids[0], request)
        stale.rollback()
        first.expire_all()
        assert first.get(SportsQaCandidate, ids[0]).status == "REVIEWED"
        assert first.scalar(select(func.count()).select_from(SportsQaCandidate)) == 1
    engine.dispose()
