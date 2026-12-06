"""Entity-page observations survive real runner upload and report decisions."""
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.aiqe.security import upsert_target_policy
from app.aiqe.services import artifact_service
from app.aiqe.services.artifact_storage import LocalArtifactStorage
from app.core.config import settings
from app.core.deps import get_db
from app.main import app
from app.models.environment import Environment
from app.schemas.sports_qa import SportsSessionIn, SportsSuiteIn
from app.services import ai_agent_service, sports_qa_entity_pages, sports_qa_service
from app.services.sports_qa_report import session_report
from tests.test_sports_entity_pages import entity_site  # noqa: F401
from tests.test_sports_qa import sports as sports_db  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("case_id,outcome", [
    ("B13", "PASS"), ("B14", "PASS"), ("B15", "PASS"), ("B14", "FAIL"), ("B14", "BLOCKED"),
])
def test_entity_page_runner_proof_and_nonpassing_decisions(request, monkeypatch, tmp_path, case_id, outcome):
    _, options, _, _ = request.getfixturevalue("entity_site")
    options["wrong_detail"] = outcome == "FAIL"
    options["gateway"] = outcome == "BLOCKED"
    db = request.getfixturevalue("sports_db")
    monkeypatch.setattr(artifact_service, "get_storage_backend", lambda: LocalArtifactStorage(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "execution_evidence_storage_dir", str(tmp_path / "bundles"))
    from urllib.parse import urlsplit

    origin = sports_qa_entity_pages.WEB
    url = urlsplit(origin)
    db.get(Environment, 1).base_url = origin
    upsert_target_policy(db, project_id=1, environment_id=1, created_by=1, policy={
        "allowed_hosts": [url.hostname], "allowed_ports": [url.port], "allowed_methods": ["GET"],
        "allow_private_cidrs": ["127.0.0.1/32"],
    })
    raw = json.loads((ROOT / "docs/sports-qa/suite.test5-entity-pages.json").read_text(encoding="utf8"))
    raw.update(runner_node_id="sports-node", origins=[origin])
    raw["cases"] = [next(case for case in raw["cases"] if case["case_id"] == case_id)]
    raw["cases"][0]["node"]["input"]["url"] = origin + "/"
    suite = sports_qa_service.create_suite(db, 1, 1, SportsSuiteIn.model_validate(raw))
    sports_qa_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    session = sports_qa_service.launch_session(
        db, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="entity-pages")
    )
    _, token = ai_agent_service.register_agent(db, "sports-node", 1, ["api", "aiqe:http", "aiqe:playwright"])
    db.commit()
    spec = importlib.util.spec_from_file_location("entity_runner", ROOT / "scripts/qa/aiqe_local_runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as client:
            assert runner.run_once(client, {"X-AI-Agent-Token": token}, "sports-node")["claimed"]
        report = session_report(db, 1, session.id)
        assert report["outcome"] == outcome, report
        assert not report["not_proven"]
        case = report["cases"][0]
        assert "entity_pages_sha256" in case["diagnostic"]["runtime_provenance"]
        if outcome == "PASS":
            assert case["diagnostic"]["public_selection"]["page_route"]
            assert case["diagnostic"]["public_comparison"]["fields"]["page_identity"]["basis"]
        elif outcome == "FAIL":
            assert case["error_code"] == "ENTITY_PAGE_DETAIL_MISMATCH"
        else:
            assert case["error_code"] == "ENTITY_PAGE_CATALOG_UNAVAILABLE"
            assert case["diagnostic"]["business_error"]["code"] == 404
            assert case["diagnostic"]["transport_error"] == "CATALOG_HTTP200_CODE404"
            assert case["diagnostic"]["failure_stage"] == "发现本轮实体接口目录"
    finally:
        app.dependency_overrides.clear()
