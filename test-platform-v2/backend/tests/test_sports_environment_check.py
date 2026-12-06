"""Catalog diagnosis preserves access boundaries and never approves/dispatches."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.aiqe.security import SafeHttpResult, upsert_target_policy
from app.core.deps import CurrentUser, get_current_user, get_db
from app.core.exceptions import APIException
from app.main import app
from app.models.environment import Environment
from app.models.sports_qa import SportsQaSession
from app.models.user import User
from app.schemas.sports_qa import SportsSuiteIn
from app.services import sports_qa_environment_check as diagnosis, sports_qa_service as service
from app.services.sports_qa_match_selection import API
from tests.test_sports_qa import definition, sports  # noqa: F401


class Probe:
    def __init__(self, mode="ready", gateway="static"):
        self.mode, self.gateway, self.calls = mode, gateway, []

    def request(self, request, policy):
        self.calls.append((request, policy))
        if request.url.endswith("/actuator/gateway/routes"):
            if self.gateway == "unknown":
                value = [{"predicate": "custom predicate"}]
            elif self.gateway == "wildcard":
                value = [{"predicate": "Paths: [/camel-service/**], match trailing slash: true"}]
            else:
                value = [{"predicate": "Paths: [/camel-service/ee/article/translate], match trailing slash: true"}]
        elif self.mode == "not_found":
            value = {"code": 404, "msg": "untrusted password=secret should never be echoed"}
        elif self.mode == "bad_shape":
            value = {"status": True, "data": []}
        else:
            rows = [] if self.mode == "empty" else [{"id": "sample"}]
            value = {"status": 200, "data": {"records": rows} if "list_competition" in request.url else rows}
        return SafeHttpResult(ok=True, status_code=200, duration_ms=1, request={}, response={"body": json.dumps(value)})


@pytest.fixture()
def bound_suite(sports):  # noqa: F811 - imported pytest fixture
    sports.get(Environment, 1).base_url = API
    upsert_target_policy(sports, project_id=1, environment_id=1, created_by=1, policy={
        "allowed_hosts": ["camel-test5.elelive.cn"], "allowed_ports": [443], "allowed_methods": ["GET"],
    })
    row = service.create_suite(sports, 1, 1, SportsSuiteIn.model_validate(definition(API + "/matches")))
    return sports, row


@pytest.mark.parametrize("mode,gateway,status,issue", [
    ("ready", "static", "READY", None), ("empty", "static", "BLOCKED", "CATALOG_UNAVAILABLE"),
    ("not_found", "static", "BLOCKED", "GATEWAY_ROUTES_MISSING"),
    ("not_found", "unknown", "BLOCKED", "CATALOG_NOT_FOUND"),
    ("not_found", "wildcard", "BLOCKED", "CATALOG_NOT_FOUND"),
    ("bad_shape", "static", "BLOCKED", "CATALOG_UNAVAILABLE"),
])
def test_diagnosis_is_bounded_readonly_and_does_not_claim_redis_cause(bound_suite, mode, gateway, status, issue):
    db, row = bound_suite
    probe = Probe(mode, gateway)
    result = diagnosis.diagnose_environment(db, 1, 1, row.id, executor=probe)
    assert result["status"] == status
    assert [i["code"] for i in result["issues"]] == ([issue] if issue else [])
    assert len(probe.calls) == 4
    assert all(r.method == "GET" and r.timeout_ms <= 3000 and p.max_redirects == 0 for r, p in probe.calls)
    assert all(r.url.startswith(API + "/") for r, _ in probe.calls)
    assert "secret" not in json.dumps(result)
    assert row.approved_by is None
    assert db.scalar(select(func.count()).select_from(SportsQaSession)) == 0
    assert "无法据此确认" in result["redis_note"]


@pytest.mark.parametrize("change,project,status", [("production", 1, 403), ("target", 1, 422), (None, 2, 404)])
def test_wrong_project_production_or_target_is_denied_before_network(bound_suite, change, project, status):
    db, row = bound_suite
    env = db.get(Environment, 1)
    if change == "production":
        env.is_production = True
    if change == "target":
        env.base_url = "https://www.camel1.tv"
    probe = Probe()
    with pytest.raises(APIException) as error:
        diagnosis.diagnose_environment(db, project, 1, row.id, executor=probe)
    assert error.value.http_status == status
    assert not probe.calls


def test_api_requires_execute_permission_and_keeps_approval_unchanged(bound_suite, monkeypatch):
    db, row = bound_suite
    permissions = ["mission:list"]
    probe = Probe("not_found")
    monkeypatch.setattr(diagnosis, "_executor", lambda: probe)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        user=db.get(User, 1), project_id=1, permissions=permissions, system_permissions=permissions,
    )
    try:
        with TestClient(app) as client:
            url = f"/api/v1/sports-qa/suites/{row.id}/environment-check"
            assert client.post(url).status_code == 403
            assert not probe.calls
            permissions.append("mission:execute")
            response = client.post(url)
            assert response.status_code == 200, response.text
            result = response.json()["data"]
            assert result["issues"][0]["code"] == "GATEWAY_ROUTES_MISSING"
            assert row.approved_by is None
            assert not db.scalar(select(func.count()).select_from(SportsQaSession))
    finally:
        app.dependency_overrides.clear()


def test_policy_denied_before_network(bound_suite, monkeypatch):
    from types import SimpleNamespace
    from app.aiqe.security import PolicyDecision

    db, row = bound_suite
    monkeypatch.setattr(diagnosis.TargetPolicyResolver, "resolve", lambda *args, **kwargs: SimpleNamespace(
        decision=PolicyDecision.DENY,
    ))
    probe = Probe()
    with pytest.raises(APIException) as error:
        diagnosis.diagnose_environment(db, 1, 1, row.id, executor=probe)
    assert error.value.http_status == 403
    assert not probe.calls


@pytest.mark.parametrize("status,body,truncated", [
    (403, "[]", False), (200, "not-json", False), (200, "[]", True),
    (200, '[{"predicate":"Paths: [/camel-service/{path}]"}]', False),
])
def test_unreadable_gateway_never_proves_routes_missing(status, body, truncated):
    result = SafeHttpResult(ok=True, status_code=status, duration_ms=1, request={},
                            response={"body": body, "body_truncated": truncated})
    gateway = diagnosis._gateway(result)
    assert gateway["status"] == "UNKNOWN"
    assert not gateway["catalog_routes_absent"]
