"""Exercise public diagnostics through worker upload, database and final report."""

import importlib.util
import ipaddress
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.aiqe.security import SafeHttpExecutor, SafeTargetValidator, upsert_target_policy
from app.aiqe.services import artifact_service
from app.aiqe.services.artifact_storage import LocalArtifactStorage
from app.core.config import settings
from app.core.deps import get_db
from app.main import app
from app.models.environment import Environment
from app.models.execution_job import ExecutionJob
from app.schemas.sports_qa import SportsSessionIn, SportsSuiteIn
from app.services import ai_agent_service, sports_qa_public, sports_qa_service
from app.services.sports_qa_report import session_report
from tests.test_sports_qa import sports as sports_db  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("body,expected", [("An observable answer", "PASS"), ("", "FAIL")])
def test_real_report_pipeline_keeps_selected_id_and_field_comparison(request, monkeypatch, tmp_path, body, expected):
    platform_db = request.getfixturevalue("sports_db")

    # This matches the actual Test5 list shape: ID/title only, no en_content.
    def handler(request):
        if request.url.path.endswith("/list"):
            data = {"records": [{"id": "faq-round", "en_title": "How to watch"}], "total": 1, "current": 1}
        else:
            assert request.url.params["id"] == "faq-round"
            data = {"id": "faq-round", "en_title": "How to watch", "en_content": body}
        return httpx.Response(200, json={"status": 200, "data": data})

    monkeypatch.setattr(
        sports_qa_public,
        "_executor",
        lambda: SafeHttpExecutor(
            validator=SafeTargetValidator(resolver=lambda *_: [ipaddress.ip_address("8.8.8.8")]),
            client_factory=lambda _: httpx.Client(transport=httpx.MockTransport(handler), trust_env=False),
        ),
    )
    monkeypatch.setattr(artifact_service, "get_storage_backend", lambda: LocalArtifactStorage(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "execution_evidence_storage_dir", str(tmp_path / "bundles"))
    platform_db.get(Environment, 1).base_url = "https://camel-test5.elelive.cn"
    upsert_target_policy(
        platform_db,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={
            "allowed_hosts": ["camel-test5.elelive.cn"],
            "allowed_methods": ["GET", "HEAD"],
            "allowed_ports": [443],
        },
    )
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-public-reads.json").read_text(encoding="utf8"))
    source["runner_node_id"] = "sports-node"
    source["cases"] = [source["cases"][-1]]
    suite = sports_qa_service.create_suite(platform_db, 1, 1, SportsSuiteIn.model_validate(source))
    sports_qa_service.approve_suite(platform_db, 1, 1, suite.id, suite.checksum, 1)
    record = sports_qa_service.launch_session(
        platform_db, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="pipeline")
    )
    _, token = ai_agent_service.register_agent(platform_db, "sports-node", 1, ["api", "aiqe:http", "aiqe:playwright"])
    platform_db.commit()
    spec = importlib.util.spec_from_file_location("public_pipeline_runner", ROOT / "scripts/qa/aiqe_local_runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    app.dependency_overrides[get_db] = lambda: platform_db
    try:
        with TestClient(app) as client:
            assert runner.run_once(client, {"X-AI-Agent-Token": token}, "sports-node")["claimed"]
        report = session_report(platform_db, 1, record.id)
        assert report["outcome"] == expected
        diagnostic = report["cases"][0]["diagnostic"]
        assert diagnostic["public_selection"]["entity"]["id"] == "faq-round"
        assert diagnostic["public_comparison"]["identity"] == {"expected": "faq-round", "actual": "faq-round"}
        assert diagnostic["public_comparison"]["fields"]["en_content"]["actual"] == body
        job = platform_db.scalar(select(ExecutionJob).where(ExecutionJob.run_id == record.execution_run_id))
        stored = json.loads(job.result_json)["detail"]
        assert stored["public_selection"] == diagnostic["public_selection"]
        assert stored["public_comparison"] == diagnostic["public_comparison"]
    finally:
        app.dependency_overrides.clear()
