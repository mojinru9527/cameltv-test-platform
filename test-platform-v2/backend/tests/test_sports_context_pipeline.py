"""New read POST executes only in an approved sports workflow and preserves proof."""

import importlib.util
import ipaddress
import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.aiqe.security import SafeHttpExecutor, SafeTargetValidator, upsert_target_policy
from app.aiqe.services import artifact_service
from app.aiqe.services.artifact_storage import LocalArtifactStorage
from app.core.config import settings
from app.core.deps import get_db
from app.main import app
from app.models.environment import Environment
from app.schemas.sports_qa import SportsSessionIn, SportsSuiteIn
from app.services import ai_agent_service, sports_qa_context, sports_qa_service
from app.services.sports_qa_queries import query_target
from app.services.sports_qa_report import session_report
from tests.test_sports_context import source_data
from tests.test_sports_qa import sports as sports_db  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]


def test_player_statistics_query_roundtrip_through_real_runner_and_policy(request, monkeypatch, tmp_path):
    db = request.getfixturevalue("sports_db")
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(200, json={"status": 200, "data": source_data(req)})

    monkeypatch.setattr(
        sports_qa_context,
        "_executor",
        lambda: SafeHttpExecutor(
            validator=SafeTargetValidator(resolver=lambda *_: [ipaddress.ip_address("8.8.8.8")]),
            client_factory=lambda _: httpx.Client(transport=httpx.MockTransport(handler), trust_env=False),
        ),
    )
    monkeypatch.setattr(artifact_service, "get_storage_backend", lambda: LocalArtifactStorage(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "execution_evidence_storage_dir", str(tmp_path / "bundles"))
    db.get(Environment, 1).base_url = "https://camel-test5.elelive.cn"
    upsert_target_policy(
        db,
        project_id=1,
        environment_id=1,
        created_by=1,
        policy={
            "allowed_hosts": ["camel-test5.elelive.cn"],
            "allowed_methods": ["GET", "HEAD", "POST"],
            "allowed_ports": [443],
            "read_post_urls": [query_target(sports_qa_context.PLAYER_STAT)],
        },
    )
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-context.json").read_text(encoding="utf8"))
    source.update(runner_node_id="sports-node", origins=["https://camel-test5.elelive.cn"])
    source["cases"] = [c for c in source["cases"] if c["case_id"] == "B07"]
    suite = sports_qa_service.create_suite(db, 1, 1, SportsSuiteIn.model_validate(source))
    sports_qa_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    record = sports_qa_service.launch_session(
        db, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="stats-context")
    )
    _, token = ai_agent_service.register_agent(db, "sports-node", 1, ["api", "aiqe:http", "aiqe:playwright"])
    db.commit()
    spec = importlib.util.spec_from_file_location("context_pipeline_runner", ROOT / "scripts/qa/aiqe_local_runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as client:
            assert runner.run_once(client, {"X-AI-Agent-Token": token}, "sports-node")["claimed"]
        report = session_report(db, 1, record.id)
        assert report["outcome"] == "PASS", report
        diagnostic = report["cases"][0]["diagnostic"]
        assert diagnostic["public_selection"]["entity"]["id"] == "p1"
        assert diagnostic["public_comparison"]["fields"]["season_ids"]["actual"] == ["s2", "s1"]
        assert len([r for r in calls if r.method == "POST"]) == 2
    finally:
        app.dependency_overrides.clear()
