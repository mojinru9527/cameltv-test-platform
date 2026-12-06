"""Anonymous navigation proof survives the real sports worker/report pipeline."""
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
from app.services import ai_agent_service, sports_qa_navigation, sports_qa_service
from app.services.sports_qa_report import session_report
from tests.test_sports_navigation import site as navigation_site  # noqa: F401
from tests.test_sports_qa import sports as sports_db  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("case_id,outcome", [("B10", "PASS"), ("B11", "PASS"), ("B12", "PASS"), ("B12", "FAIL")])
def test_navigation_worker_upload_and_final_report(request, monkeypatch, tmp_path, case_id, outcome):
    _, options, _ = request.getfixturevalue("navigation_site")
    options["hidden_prediction"] = case_id == "B12"
    options["missing_my"] = outcome == "FAIL"
    db = request.getfixturevalue("sports_db")
    monkeypatch.setattr(artifact_service, "get_storage_backend", lambda: LocalArtifactStorage(tmp_path / "artifacts"))
    monkeypatch.setattr(settings, "execution_evidence_storage_dir", str(tmp_path / "bundles"))
    from urllib.parse import urlsplit

    url = urlsplit(sports_qa_navigation.WEB)
    db.get(Environment, 1).base_url = sports_qa_navigation.WEB
    upsert_target_policy(db, project_id=1, environment_id=1, created_by=1, policy={
        "allowed_hosts": [url.hostname], "allowed_ports": [url.port], "allowed_methods": ["GET"],
        "allow_private_cidrs": ["127.0.0.1/32"],
    })
    file = "suite.test5-navigation.json" if case_id == "B10" else "suite.test5-navigation-fixes-v2.json"
    raw = json.loads((ROOT / "docs/sports-qa" / file).read_text(encoding="utf8"))
    raw.update(runner_node_id="sports-node", origins=[sports_qa_navigation.WEB])
    raw["cases"] = [next(case for case in raw["cases"] if case["case_id"] == case_id)]
    raw["cases"][0]["node"]["input"]["url"] = sports_qa_navigation.WEB + "/"
    suite = sports_qa_service.create_suite(db, 1, 1, SportsSuiteIn.model_validate(raw))
    sports_qa_service.approve_suite(db, 1, 1, suite.id, suite.checksum, 1)
    session = sports_qa_service.launch_session(
        db, 1, 1, SportsSessionIn(suite_id=suite.id, idempotency_key="navigation")
    )
    _, token = ai_agent_service.register_agent(db, "sports-node", 1, ["api", "aiqe:http", "aiqe:playwright"])
    db.commit()
    spec = importlib.util.spec_from_file_location("nav_runner", ROOT / "scripts/qa/aiqe_local_runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as client:
            assert runner.run_once(client, {"X-AI-Agent-Token": token}, "sports-node")["claimed"]
        report = session_report(db, 1, session.id)
        assert report["outcome"] == outcome, report
        diagnostic = report["cases"][0]["diagnostic"]
        rows = diagnostic["public_comparison"]["fields"]["observations"]["actual"]
        if case_id == "B10":
            assert rows[-1]["returned_home"]
        elif case_id == "B11":
            assert [row["sport"] for row in rows] == ["football", "basketball", "football"]
            assert rows[1]["shared_modules"] == list(sports_qa_navigation.SHARED_MODULES)
        else:
            assert len(rows) == 2
            assert rows[0]["prediction_policy"] == "USER-20261206:hidden"
            if outcome == "PASS":
                assert not rows[0]["failed_checks"]
            else:
                assert rows[0]["missing_targets"] == ["/my"]
                assert rows[0]["failed_checks"] == ["navigation_targets_390"]
                assert not report["not_proven"]
        assert "navigation_sha256" in diagnostic["runtime_provenance"]
    finally:
        app.dependency_overrides.clear()
