"""Sports reports derived from attempts/assertions and verified artifact bytes."""

from __future__ import annotations

from datetime import UTC, datetime
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aiqe.models.artifact import RunArtifact

from app.aiqe.models.run import TestRun
from app.aiqe.services.artifact_service import canonical_type, verify_integrity
from app.aiqe.services.artifact_storage import ArtifactStorageError
from app.aiqe.services.run_query_service import get_run_nodes
from app.aiqe.services.run_state import TERMINAL_STATUSES
from app.services.sports_qa_service import get_session
from app.models.execution_job import ExecutionJob


def _diagnostic(db, item, case):
    node = item["node"] if item else None
    detail = {}
    job = db.get(ExecutionJob, node.execution_job_id) if node and node.execution_job_id else None
    if job and job.result_json:
        try:
            detail = json.loads(job.result_json).get("detail") or {}
        except (ValueError, AttributeError):
            pass
    denials = detail.get("security_denials") or []
    code = node.error_class if node else "NOT_RUN"
    message = detail.get("error_message") or ""
    if denials and code:
        code = denials[0].get("code") or code
        message = denials[0].get("message") or message
    if code == "JOB_MISSING":
        message = "执行任务未创建或丢失；本次未获得页面检查结果，不能判为产品缺陷。"
    elif code == "DRIVER_ERROR" and not message:
        message = "浏览器执行失败；请查看截图和Trace确认页面是否成功打开。"
    if detail.get("evidence_errors"):
        message = "；".join(detail["evidence_errors"])
        code = code or "EVIDENCE_CAPTURE_ERROR"
    return {"code": code or "", "message": str(message)[:1000], "page_url": detail.get("url", ""),
            "target_url": case["node"].get("input", {}).get("url", "")}


def _classify(status: str, error: str) -> str | None:
    if status == "PASS":
        return None
    error = error.upper()
    if any(key in error for key in ("SECRET", "FIXTURE", "VARIABLE")):
        return "Test Data"
    if any(key in error for key in ("TARGET", "POLICY", "CAPABILITY", "NETWORK", "CONNECT", "TIMEOUT")):
        return "Environment"
    if any(key in error for key in ("BROWSER", "LOCATOR", "AUTOMATION", "PLAYWRIGHT")):
        return "Automation"
    # A deterministic mismatch is a candidate, never an automatically confirmed bug.
    return "Unknown"


def _attempt_outcome(case: dict, attempt: dict, artifacts: list, db: Session, project_id: int) -> tuple[str, list[str]]:
    row = attempt["attempt"]
    assertions = attempt["assertions"]
    expected = {item["assertion_key"] for item in case["node"]["assertions"]}
    actual = {item.assertion_key: item.status for item in assertions}
    failures = [f"{key}:{actual.get(key, 'NOT_EVALUATED')}" for key in sorted(expected) if actual.get(key) != "PASS"]
    if any(actual.get(key) == "FAIL" for key in expected):
        return "FAIL", failures
    if failures or row.status not in {"PASSED", "SUCCEEDED", "COMPLETED"}:
        return "BLOCKED", failures or [f"ATTEMPT_{row.status}"]
    required = {"HTTP_REQUEST", "HTTP_RESPONSE"} if case["platform"] == "api" else {"SCREENSHOT", "PLAYWRIGHT_TRACE"}
    valid = set()
    evidence_errors = []
    for artifact in artifacts:
        if artifact.step_attempt_id != row.id:
            continue
        if artifact.deleted_at or artifact.redaction_status != "sanitized" or artifact.upload_status != "AVAILABLE":
            evidence_errors.append(f"ARTIFACT_UNAVAILABLE:{artifact.id}")
            continue
        try:
            checked = verify_integrity(db, artifact.id, project_id)
        except ArtifactStorageError:
            evidence_errors.append(f"ARTIFACT_UNREADABLE:{artifact.id}")
            continue
        if checked.upload_status == "AVAILABLE":
            valid.add(canonical_type(checked.artifact_type))
        else:
            evidence_errors.append(f"ARTIFACT_CORRUPTED:{artifact.id}")
    missing = required - valid
    if missing or evidence_errors:
        return "NOT_PROVEN", evidence_errors + [f"MISSING_EVIDENCE:{key}" for key in sorted(missing)]
    return "PASS", []


def consistency_result(rule: dict, left: dict | None, right: dict | None) -> dict:
    """Compare read observations; do not invent a write event or product sync latency."""
    result = {"rule_id": rule["rule_id"], "source_ref": rule["source_ref"], "status": "UNVERIFIABLE"}
    if not left or not right or left["outcome"] != "PASS" or right["outcome"] != "PASS":
        return {**result, "reason": "OBSERVATION_NOT_PROVEN"}
    identity, value = rule["identity_output"], rule["value_output"]
    if any(
        key not in item["outputs"] or item["outputs"][key] is None
        for item in (left, right)
        for key in (identity, value)
    ):
        return {**result, "reason": "OUTPUT_MISSING"}
    if left["outputs"][identity] != right["outputs"][identity]:
        return {**result, "reason": "ENTITY_MISMATCH"}
    if not left.get("observed_at") or not right.get("observed_at"):
        return {**result, "reason": "OBSERVATION_TIME_MISSING"}
    gap = abs(
        (datetime.fromisoformat(left["observed_at"]) - datetime.fromisoformat(right["observed_at"])).total_seconds()
    )
    if gap > rule["sla_seconds"]:
        return {**result, "reason": "OBSERVATIONS_TOO_FAR_APART", "observation_gap_seconds": gap}
    equal = left["outputs"][value] == right["outputs"][value]
    return {**result, "status": "CONSISTENT" if equal else "INCONSISTENT", "observation_gap_seconds": gap}


def session_report(db: Session, project_id: int, session_id: str) -> dict:
    session = get_session(db, project_id, session_id)
    definition = session.manifest_json.get("suite_definition") or {}
    run = db.get(TestRun, session.execution_run_id) if session.execution_run_id else None
    items = get_run_nodes(db, run.id, project_id)[1] if run else []
    artifacts = list(db.scalars(select(RunArtifact).where(RunArtifact.run_id == run.id))) if run else []
    by_node_artifacts: dict[str | None, list[RunArtifact]] = {}
    for artifact in artifacts:
        by_node_artifacts.setdefault(artifact.node_run_id, []).append(artifact)
    for node_item in items:
        node_item["artifacts"] = by_node_artifacts.get(node_item["node"].id, [])
    nodes = {item["node"].node_key: item for item in items}
    results = []
    for case in definition.get("cases", []):
        item = nodes.get(case["case_id"])
        outcome, first, reasons, observed_at = "NOT_RUN", "NOT_RUN", [], None
        histories = []
        if item:
            attempts = sorted(item["attempts"], key=lambda value: value["attempt"].attempt_no)
            for attempt in attempts:
                status, issues = _attempt_outcome(case, attempt, item["artifacts"], db, project_id)
                histories.append({"attempt_no": attempt["attempt"].attempt_no, "outcome": status, "reasons": issues})
            if histories:
                outcome, first = histories[-1]["outcome"], histories[0]["outcome"]
                reasons = histories[-1]["reasons"]
                finished = attempts[-1]["attempt"].finished_at
                if finished:
                    observed_at = (finished.replace(tzinfo=UTC) if finished.tzinfo is None else finished).isoformat()
            elif item["node"].status in {"BLOCKED", "CANCELED", "ERROR", "SKIPPED"}:
                outcome = "BLOCKED"
                reasons = [item["node"].error_class or item["node"].status]
        error = item["node"].error_class if item else ""
        results.append(
            {
                "case_id": case["case_id"],
                "title": case["title"],
                "platform": case["platform"],
                "source_ref": case["source_ref"],
                "outcome": outcome,
                "first_outcome": first,
                "reasons": reasons,
                "attempts": histories,
                "observed_at": observed_at,
                "outputs": dict(item["node"].outputs_json or {}) if item else {},
                "failure_category": _classify(outcome, error or ""),
                "error_code": error or "",
                "diagnostic": _diagnostic(db, item, case),
                "evidence": (
                    [{"id": value.id, "type": value.artifact_type} for value in item["artifacts"]] if item else []
                ),
                "artifact_ids": [value.id for value in item["artifacts"]] if item else [],
            }
        )
    by_case = {item["case_id"]: item for item in results}
    consistency = [
        consistency_result(rule, by_case.get(rule["left_case"]), by_case.get(rule["right_case"]))
        for rule in definition.get("consistency_rules", [])
    ]
    total = len(results)
    passed = sum(item["outcome"] == "PASS" for item in results)
    terminal = bool(run and run.status in TERMINAL_STATUSES)
    outcome = "BLOCKED"
    if any(item["outcome"] == "FAIL" for item in results) or any(
        item["status"] == "INCONSISTENT" for item in consistency
    ):
        outcome = "FAIL"
    elif (
        terminal
        and run is not None
        and run.outcome == "PASS"
        and total
        and passed == total
        and all(item["status"] == "CONSISTENT" for item in consistency)
    ):
        outcome = "PASS"
    if run and run.status in {"ERROR", "BLOCKED", "CANCELED"}:
        outcome = "BLOCKED"
    drafts = [
        {
            "status": "DRAFT",
            "case_id": item["case_id"],
            "title": item["title"],
            "reasons": item["reasons"],
            "artifact_ids": item["artifact_ids"],
            "note": "待人工核查，未创建正式缺陷",
        }
        for item in results
        if item["outcome"] == "FAIL"
    ]
    return {
        "session_id": session.id,
        "suite_id": session.suite_id,
        "suite_checksum": session.suite_checksum,
        "version_task_id": session.version_task_id,
        "run_id": session.execution_run_id,
        "status": run.status if run else "BLOCKED",
        "terminal": terminal,
        "outcome": outcome,
        "total": total,
        "passed": passed,
        "failed": sum(item["outcome"] == "FAIL" for item in results),
        "first_passed": sum(item["first_outcome"] == "PASS" for item in results),
        "not_proven": sum(item["outcome"] == "NOT_PROVEN" for item in results),
        "not_run": sum(item["outcome"] == "NOT_RUN" for item in results),
        "blocked": sum(item["outcome"] == "BLOCKED" for item in results),
        "cleanup_status": "NOT_REQUIRED_READONLY" if terminal else "PENDING",
        "preflight": run.preflight_json if run else {},
        "manifest": session.manifest_json,
        "cases": results,
        "consistency": consistency,
        "defect_drafts": drafts,
        "release_recommendation": "可由负责人复核冻结范围" if outcome == "PASS" else "不建议放行冻结范围",
    }
