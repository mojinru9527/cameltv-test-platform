"""Rejected traces keep safe explanations through storage and reports."""
import io
import json
import zipfile

import pytest
from sqlalchemy import select

from app.aiqe.models.run import NodeRun
from app.aiqe.schemas.contracts import EvidenceFile
from app.aiqe.services.node_executor import NodeExecution
from app.models.execution_job import ExecutionJob
from app.services import sports_qa_evidence as evidence
from app.services.sports_qa_report import _diagnostic
from tests.test_sports_qa import definition, session, sports as sports_db  # noqa: F401


def test_rejected_trace_diagnostic_survives_storage_and_report(request):
    db = request.getfixturevalue("sports_db")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as trace:
        trace.writestr("trace.trace", json.dumps({"snapshot": "x" * (1024 * 1024)}))
    result = evidence.redact_runner_execution(NodeExecution(
        status="PASSED",
        evidence=[EvidenceFile(
            name="trace.zip", artifact_type="trace", mime_type="application/zip", content=archive.getvalue()
        )],
    ), {})
    assert not any(item.artifact_type == "trace" for item in result.evidence)
    assert json.loads(result.evidence[0].content)["code"] == "TRACE_LINE_BUDGET"
    record = session(db)
    node = db.scalar(select(NodeRun).where(NodeRun.run_id == record.execution_run_id))
    job = db.get(ExecutionJob, node.execution_job_id)
    job.result_json = json.dumps({"detail": result.detail})
    db.commit()
    diagnostic = _diagnostic(db, {"node": node}, definition()["cases"][0], "NOT_PROVEN")
    assert diagnostic["code"] == "TRACE_LINE_BUDGET"
    assert "1 MiB" in diagnostic["message"]
    assert diagnostic["sports_evidence_errors"][0]["stage"] == "trace_sanitization"


@pytest.mark.parametrize("reason", [
    "private path and secret value", "trace textual resource still contains sensitive data"
])
def test_trace_failure_does_not_expose_exception_text(monkeypatch, reason):
    def reject(*args, **kwargs):
        raise ValueError(reason)

    monkeypatch.setattr(evidence, "sanitize_trace", reject)
    result = evidence.redact_runner_execution(NodeExecution(
        status="PASSED",
        evidence=[EvidenceFile(name="trace.zip", artifact_type="trace", mime_type="application/zip", content=b"trace")],
    ), {})
    assert reason not in json.dumps(result.detail)
    assert reason.encode() not in result.evidence[0].content
    assert not any(item.artifact_type == "trace" for item in result.evidence)
