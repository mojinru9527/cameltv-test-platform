"""Controlled suggestions link to actual suites and runs without granting approval."""
import copy
import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core.config import settings
from app.core.deps import CurrentUser, get_current_user, get_db
from app.core.exceptions import APIException
from app.main import app
from app.models.api_asset import ApiEndpoint
from app.models.sports_qa import SportsQaSession
from app.models.sports_qa_binding import SportsQaCandidateBinding, SportsQaCandidateRun
from app.models.version_task import VersionTask
from app.models.user import User
from app.schemas.sports_qa import SportsSessionIn, SportsSuiteIn
from app.schemas.sports_qa_candidate import CandidateBindingCreate, CandidateBindingLaunch
from app.services import sports_qa_bindings as bindings, sports_qa_candidates as candidates
from app.services import sports_qa_service as sport_service
from app.services.sports_qa_report import session_report
from tests.test_sports_candidates import prepared, decision  # noqa: F401
from tests.test_sports_qa import definition

# Fixture dependencies are discovered by pytest in this module.
from tests.test_sports_qa import sports  # noqa: F401,F811


@pytest.fixture()
def ready(prepared):  # noqa: F811 - imported fixture
    db, _, _, data = prepared
    db.add(VersionTask(id=1, project_id=1, environment_id=1, version="binding-fixture"))
    db.flush()
    data.version_task_id = 1
    candidate = candidates.create(db, 1, 1, data)
    candidates.review(db, 1, 1, candidate.id, decision(candidate))
    suite = sport_service.create_suite(db, 1, 1, SportsSuiteIn.model_validate(definition()))
    request = CandidateBindingCreate(
        candidate_id=candidate.id, suite_id=suite.id, version_task_id=1,
        expected_candidate_checksum=candidate.checksum, expected_review_checksum=sport_service.digest(candidate.review),
        expected_suite_checksum=suite.checksum, mappings=[{"candidate_index": 1, "suite_case_id": "S01"}],
        confirmed=True, note="受控夹具人工映射赛事候选到实际接口用例", idempotency_key="binding-request",
    )
    return db, candidate, suite, request


def test_binding_persists_and_replays_without_approving_or_running(ready):
    db, candidate, suite, request = ready
    row = bindings.create(db, 1, 1, request)
    suite_id, candidate_id = suite.id, candidate.id
    db.commit()
    original_id = row.id
    db.expunge_all()
    replay = bindings.create(db, 1, 1, request)
    assert replay.id == original_id
    assert bindings.list_bindings(db, 1)[0]["payload"]["cases"][0]["expected"]
    assert bindings.binding_detail(db, 1, replay.id)["runs"] == []
    assert sport_service.get_suite(db, 1, suite_id).approved_by is None
    assert not db.scalar(select(func.count()).select_from(SportsQaSession))
    assert candidate_id == replay.candidate_id


@pytest.mark.parametrize("kind", [
    "unreviewed", "rejected", "source_changed", "candidate_hash", "review_hash", "suite_hash",
    "unknown_case", "missing_candidate", "duplicate_candidate", "wrong_version", "wrong_environment", "scope_injection",
])
def test_binding_rejects_unconfirmed_or_changed_scopes(ready, kind):
    db, candidate, _, request = ready
    if kind == "unreviewed":
        candidate.status = "DRAFT"
    elif kind == "rejected":
        candidate.status = "REJECTED"
    elif kind == "source_changed":
        db.get(ApiEndpoint, 901).version = "changed"
        db.flush()
    elif kind == "candidate_hash":
        request.expected_candidate_checksum = "0" * 64
    elif kind == "review_hash":
        request.expected_review_checksum = "0" * 64
    elif kind == "suite_hash":
        request.expected_suite_checksum = "0" * 64
    elif kind == "unknown_case":
        request.mappings[0].suite_case_id = "UNKNOWN"
    elif kind == "missing_candidate":
        request.mappings[0].candidate_index = 2
    elif kind == "duplicate_candidate":
        request.mappings.append(copy.deepcopy(request.mappings[0]))
    elif kind == "wrong_version":
        db.add(VersionTask(id=2, project_id=1, environment_id=1, version="different"))
        db.flush()
        request.version_task_id = 2
    elif kind == "wrong_environment":
        db.get(VersionTask, 1).environment_id = 99
    else:
        candidate.review = {**candidate.review, "cases": [{**candidate.payload["cases"][0], "node": {}}]}
    with pytest.raises(APIException):
        bindings.create(db, 1, 1, request)
    assert not db.scalar(select(func.count()).select_from(SportsQaCandidateBinding))


def test_binding_does_not_bypass_suite_approval_and_launch_is_idempotent(ready):
    db, _, suite, request = ready
    row = bindings.create(db, 1, 1, request)
    data = CandidateBindingLaunch(idempotency_key="bound-run")
    with pytest.raises(APIException, match="APPROVAL_REQUIRED"):
        bindings.launch(db, 1, 1, row.id, data)
    sport_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    session = bindings.launch(db, 1, 1, row.id, data)
    assert bindings.launch(db, 1, 1, row.id, data).id == session.id
    assert db.scalar(select(func.count()).select_from(SportsQaCandidateRun)) == 1
    assert db.scalar(select(func.count()).select_from(SportsQaSession)) == 1
    report = session_report(db, 1, session.id)
    assert report["candidate_trace"]["status"] == "NOT_PROVEN"
    assert report["candidate_trace"]["cases"][0]["outcome"] == "NOT_RUN"
    assert bindings.binding_detail(db, 1, row.id)["runs"][0]["run_id"] == session.execution_run_id
    with pytest.raises(APIException, match="IDEMPOTENCY_CONFLICT"):
        sport_service.launch_session(db, 1, 1, SportsSessionIn(
            suite_id=suite.id, version_task_id=1, idempotency_key="bound-run",
        ))


@pytest.mark.parametrize("kind", ["candidate_review", "source", "suite", "version", "binding", "suite_selection"])
def test_changed_authority_is_rejected_before_a_new_run(ready, kind):
    db, candidate, suite, request = ready
    row = bindings.create(db, 1, 1, request)
    sport_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    if kind == "candidate_review":
        candidate.review = {**candidate.review, "note": "changed"}
    elif kind == "source":
        db.get(ApiEndpoint, 901).version = "changed"
        db.flush()
    elif kind == "suite":
        suite.definition_json = {**suite.definition_json, "name": "changed"}
    elif kind == "version":
        db.get(VersionTask, 1).environment_id = 99
    elif kind == "binding":
        row.payload = {**row.payload, "note": "changed"}
    else:
        with pytest.raises(APIException):
            sport_service.launch_session(db, 1, 1, SportsSessionIn(
                suite_id="different-suite", version_task_id=1, idempotency_key="changed-scope",
            ), candidate_binding_id=row.id)
        return
    with pytest.raises(APIException):
        bindings.launch(db, 1, 1, row.id, CandidateBindingLaunch(idempotency_key="changed-scope"))
    assert not db.scalar(select(func.count()).select_from(SportsQaSession))


def test_historical_trace_keeps_snapshot_and_never_promotes_missing_or_tampered_evidence(ready):
    db, _, suite, request = ready
    row = bindings.create(db, 1, 1, request)
    sport_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    session = bindings.launch(db, 1, 1, row.id, CandidateBindingLaunch(idempotency_key="trace-test"))
    sample = [{"case_id": "S01", "outcome": "PASS", "first_outcome": "FAIL", "artifact_ids": ["fixture-evidence"]}]
    # Projection unit fixture; real hash-checked evidence is covered by loopback runner acceptance.
    trace = bindings.result_trace(db, 1, session, sample)
    assert trace["status"] == "PASS" and trace["cases"][0]["first_outcome"] == "FAIL"
    db.get(ApiEndpoint, 901).version = "future-version"
    suite.definition_json = {**suite.definition_json, "name": "future-edit"}
    assert bindings.result_trace(db, 1, session, sample)["status"] == "PASS"
    sample[0]["artifact_ids"] = []
    assert bindings.result_trace(db, 1, session, sample)["status"] == "NOT_PROVEN"
    assert bindings.result_trace(db, 1, session, [])["status"] == "NOT_PROVEN"
    session.manifest_json = {**session.manifest_json, "candidate_binding": {"binding_id": "forged"}}
    assert bindings.result_trace(db, 1, session, sample)["status"] == "NOT_PROVEN"


def test_original_launch_request_hash_is_unchanged(ready):
    db, _, suite, request = ready
    binding = bindings.create(db, 1, 1, request)
    sport_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    data = SportsSessionIn(suite_id=suite.id, idempotency_key="old-contract")
    session = sport_service.launch_session(db, 1, 1, data)
    assert session.request_checksum == sport_service.digest(data.model_dump(mode="json"))
    assert session_report(db, 1, session.id)["candidate_trace"] is None
    assert bindings.binding_detail(db, 1, binding.id)["runs"] == []


def test_permissions_and_enabled_cross_project_cannot_bind_or_read_foreign_records(ready, monkeypatch):
    db, _, _, request = ready
    monkeypatch.setattr(settings, "sports_qa_project_ids", "1,2")
    permissions = ["mission:list", "mission:execute"]
    current = CurrentUser(user=db.get(User, 1), project_id=1, permissions=permissions, system_permissions=permissions)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current
    try:
        with TestClient(app) as client:
            path = "/api/v1/sports-qa/candidate-bindings"
            assert client.post(path, json=request.model_dump()).status_code == 403
            permissions.append("execution:manage")
            created = client.post(path, json=request.model_dump())
            assert created.status_code == 201, created.text
            binding_id = created.json()["data"]["id"]
            current.project_id = 2
            assert client.get(path).json()["data"] == []
            assert client.get(f"{path}/{binding_id}").status_code == 404
            foreign_request = {**request.model_dump(), "idempotency_key": "other-project"}
            assert client.post(path, json=foreign_request).status_code == 404
            assert client.post(f"{path}/{binding_id}/launch", json={"idempotency_key": "x"}).status_code == 404
            current.project_id = 1
            permissions.remove("mission:execute")
            assert client.post(f"{path}/{binding_id}/launch", json={"idempotency_key": "x"}).status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_additive_migration_roundtrip_preserves_prior_tables(tmp_path):
    migration = runpy.run_path(str(Path(__file__).parents[1] / "alembic/versions/20261206_sports_bindings.py"))
    engine = create_engine("sqlite:///" + str(tmp_path / "bindings.db"))
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        for name in [
            "sys_project", "sports_qa_candidates", "sports_qa_suites", "version_task", "sys_user", "sports_qa_sessions",
        ]:
            conn.exec_driver_sql(f"CREATE TABLE {name}(id VARCHAR(36) PRIMARY KEY)")
            conn.exec_driver_sql(f"INSERT INTO {name}(id) VALUES ('1')")
        with Operations.context(MigrationContext.configure(conn)):
            migration["upgrade"]()
            migration["upgrade"]()
            conn.exec_driver_sql("INSERT INTO sports_qa_candidate_bindings VALUES "
                                "('b',1,'1','1',1,1,'k','h','h','{}',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)")
            conn.exec_driver_sql("INSERT INTO sports_qa_candidate_runs "
                                "VALUES ('1','b',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)")
            migration["downgrade"]()
            migration["upgrade"]()
            assert conn.exec_driver_sql("SELECT count(*) FROM sports_qa_candidate_bindings").scalar() == 0
            assert conn.exec_driver_sql("SELECT count(*) FROM sports_qa_sessions").scalar() == 1
    engine.dispose()


def test_two_connections_save_only_one_binding(ready, monkeypatch, tmp_path):
    import sqlite3
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy.orm import Session

    db, _, _, request = ready
    db.commit()
    path = tmp_path / "binding-concurrency.db"
    with db.bind.connect() as source:
        target = sqlite3.connect(path)
        source.connection.driver_connection.backup(target)
        target.close()
    engine = create_engine("sqlite:///" + str(path), connect_args={"timeout": 10})
    barrier = threading.Barrier(2)
    original = bindings._scope

    def scope(*args):
        value = original(*args)
        barrier.wait(timeout=10)
        return value

    monkeypatch.setattr(bindings, "_scope", scope)

    def create():
        with Session(engine) as session:
            row = bindings.create(session, 1, 1, request)
            binding_id = row.id
            session.commit()
            return binding_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: create(), range(2)))
    assert ids[0] == ids[1]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(SportsQaCandidateBinding)) == 1
        assert session.scalar(select(func.count()).select_from(SportsQaSession)) == 0
    engine.dispose()
