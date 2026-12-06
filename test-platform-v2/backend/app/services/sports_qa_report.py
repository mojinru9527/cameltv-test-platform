"""Sports reports derived from attempts/assertions and verified artifact bytes."""

from __future__ import annotations

from datetime import UTC, datetime
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.aiqe.models.artifact import RunArtifact
from app.aiqe.models.event import RunEvent

from app.aiqe.models.run import TestRun
from app.aiqe.services.artifact_service import canonical_type, verify_integrity
from app.aiqe.services.artifact_storage import ArtifactStorageError
from app.aiqe.services.run_query_service import get_run_nodes
from app.aiqe.services.run_state import TERMINAL_STATUSES
from app.services.sports_qa_service import get_session
from app.models.execution_job import ExecutionJob


def _diagnostic(db, item, case, outcome=None):
    node = item["node"] if item else None
    detail = {}
    stored = {}
    job = db.get(ExecutionJob, node.execution_job_id) if node and node.execution_job_id else None
    if job and job.result_json:
        try:
            stored = json.loads(job.result_json)
            detail = stored.get("detail") or {}
        except (ValueError, AttributeError):
            pass
    denials = detail.get("security_denials") or []
    code = node.error_class if node else "NOT_RUN"
    message = detail.get("error_message") or ""
    relevant = [value for value in denials if value.get("navigation")]
    if not relevant and code in {"DRIVER_ERROR", "NAVIGATION_FAILED", "AUTOMATION_ERROR"}:
        from urllib.parse import urlsplit

        host = urlsplit(case["node"].get("input", {}).get("url", "")).hostname
        relevant = [value for value in denials if value.get("host") == host]
    if relevant and code:
        code = relevant[0].get("code") or code
        message = relevant[0].get("message") or message
    if code and not message:
        failed = [value for value in stored.get("summary", {}).get("assertions", []) if value.get("status") == "FAIL"]
        if failed:
            first = failed[0]
            message = f"断言 {first['assertion_key']}：预期 {first.get('expected')}，实际 {first.get('actual')}"
    if code == "JOB_MISSING":
        message = "执行任务未创建或丢失；本次未获得页面检查结果，不能判为产品缺陷。"
    elif code == "DRIVER_ERROR" and not message:
        message = "浏览器执行失败；请查看截图和Trace确认页面是否成功打开。"
    if detail.get("evidence_errors"):
        message = "；".join(detail["evidence_errors"])
        code = code or "EVIDENCE_CAPTURE_ERROR"
    sports_evidence_errors = detail.get("sports_evidence_errors") or []
    if outcome == "NOT_PROVEN" and sports_evidence_errors:
        from app.services.sports_qa_evidence import TRACE_REJECTIONS

        allowed = dict(TRACE_REJECTIONS.values())
        first_error = sports_evidence_errors[0]
        candidate = first_error.get("code") if isinstance(first_error, dict) else None
        code = candidate if candidate in allowed else "TRACE_SANITIZATION_FAILED"
        message = allowed.get(code, "Trace脱敏未完成，证据未入库；历史记录未保存具体拒收原因")
    rejected = item.get("artifact_rejections", []) if item else []
    if outcome == "NOT_PROVEN" and rejected:
        code = "EVIDENCE_REJECTED"
        message = "证据在归档安全扫描时被拒收：" + "、".join(str(value.get("artifact_type")) for value in rejected)
    if detail.get("evidence_upload_error"):
        code = code or "EVIDENCE_UPLOAD_FAILED"
        message = (str(message) + "；" if message else "") + "证据上传失败：" + str(detail["evidence_upload_error"])
    return {
        "code": code or "",
        "message": str(message)[:1000],
        "page_url": detail.get("url", ""),
        "target_url": case["node"].get("input", {}).get("url", ""),
        "runtime_provenance": detail.get("runtime_provenance", {}),
        "admin_session_cleanup": detail.get("admin_session_cleanup"),
        "user_session_cleanup": detail.get("user_session_cleanup"),
        "news_mapping": detail.get("news_mapping", []),
        "login_method": detail.get("login_method"),
        "sync_observations": detail.get("sync_observations", []),
        "business_error": detail.get("business_error"),
        "failure_stage": detail.get("failure_stage"),
        "resource_observations": detail.get("resource_observations", []),
        "search_results": detail.get("search_results", []),
        "account_scope": detail.get("account_scope"),
        "public_selection": detail.get("public_selection"),
        "public_comparison": detail.get("public_comparison"),
        "transport_error": detail.get("transport_error"),
        "artifact_rejections": rejected,
        "sports_evidence_errors": sports_evidence_errors,
    }


def _classify(status: str, error: str) -> str | None:
    if status == "PASS":
        return None
    error = error.upper()
    if any(key in error for key in ("SECRET", "FIXTURE", "VARIABLE", "AUTH", "PRECONDITION")):
        return "Test Data"
    if any(key in error for key in ("TARGET", "POLICY", "CAPABILITY", "NETWORK", "CONNECT", "TIMEOUT")):
        return "Environment"
    if any(key in error for key in ("BROWSER", "LOCATOR", "AUTOMATION", "PLAYWRIGHT")):
        return "Automation"
    # A deterministic mismatch is a candidate, never an automatically confirmed bug.
    return "Unknown"


def _attempt_outcome(case: dict, attempt: dict, artifacts: list, db: Session, project_id: int) -> tuple[str, list[str]]:
    row = attempt["attempt"]
    if row.status in {"BLOCKED", "CANCELED", "ERROR", "SKIPPED"}:
        return "BLOCKED", [f"ATTEMPT_{row.status}"]
    assertions = attempt["assertions"]
    expected = {item["assertion_key"] for item in case["node"]["assertions"]}
    actual = {item.assertion_key: item.status for item in assertions}
    failures = [f"{key}:{actual.get(key, 'NOT_EVALUATED')}" for key in sorted(expected) if actual.get(key) != "PASS"]
    if any(actual.get(key) == "FAIL" for key in expected) or row.status in {"FAILED", "FAIL"}:
        return "FAIL", failures or ["DRIVER_ACTION_FAILED"]
    if failures or row.status not in {"PASSED", "SUCCEEDED", "COMPLETED"}:
        return "BLOCKED", failures or [f"ATTEMPT_{row.status}"]
    required = {"HTTP_REQUEST", "HTTP_RESPONSE"} if case["platform"] == "api" else {"SCREENSHOT", "PLAYWRIGHT_TRACE"}
    if case["node"].get("input", {}).get("sports_comparison"):
        required |= {"HTTP_REQUEST", "HTTP_RESPONSE"}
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
    from app.services.sports_qa_bindings import result_trace
    session = get_session(db, project_id, session_id)
    definition = session.manifest_json.get("runtime_definition") or session.manifest_json.get("suite_definition") or {}
    run = db.get(TestRun, session.execution_run_id) if session.execution_run_id else None
    items = get_run_nodes(db, run.id, project_id)[1] if run else []
    artifacts = list(db.scalars(select(RunArtifact).where(RunArtifact.run_id == run.id))) if run else []
    rejections = (
        list(db.scalars(select(RunEvent).where(RunEvent.run_id == run.id, RunEvent.event_type == "artifact.rejected")))
        if run
        else []
    )
    by_node_artifacts: dict[str | None, list[RunArtifact]] = {}
    for artifact in artifacts:
        by_node_artifacts.setdefault(artifact.node_run_id, []).append(artifact)
    for node_item in items:
        node_item["artifacts"] = by_node_artifacts.get(node_item["node"].id, [])
        last_attempt = max(node_item["attempts"], key=lambda value: value["attempt"].attempt_no, default=None)
        node_item["artifact_rejections"] = [
            event.payload_json
            for event in rejections
            if event.node_run_id == node_item["node"].id
            and last_attempt
            and event.step_attempt_id == last_attempt["attempt"].id
        ]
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
                "assertions": [
                    {
                        "key": value.assertion_key,
                        "status": value.status,
                        "expected": value.expected_json,
                        "actual": value.actual_json,
                        "error": value.error_message,
                        "source": value.actual_source,
                    }
                    for value in (attempts[-1]["assertions"] if item and item["attempts"] else [])
                ],
                "observed_at": observed_at,
                "outputs": dict(item["node"].outputs_json or {}) if item else {},
                "failure_category": _classify(outcome, error or ""),
                "error_code": error or "",
                "diagnostic": _diagnostic(db, item, case, outcome),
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
        "report_schema_version": "1.1-action-failure",
        "session_id": session.id,
        "suite_id": session.suite_id,
        "suite_checksum": session.suite_checksum,
        "version_task_id": session.version_task_id,
        "run_id": session.execution_run_id,
        "status": run.status if run else "BLOCKED",
        "terminal": terminal,
        "outcome": outcome,
        "total": total,
        "scope_total": total + len(definition.get("excluded_cases", [])),
        "excluded_cases": definition.get("excluded_cases", []),
        "passed": passed,
        "failed": sum(item["outcome"] == "FAIL" for item in results),
        "first_passed": sum(item["first_outcome"] == "PASS" for item in results),
        "not_proven": sum(item["outcome"] == "NOT_PROVEN" for item in results),
        "not_run": sum(item["outcome"] == "NOT_RUN" for item in results),
        "blocked": sum(item["outcome"] == "BLOCKED" for item in results),
        "cleanup_status": "MANUALLY_CONFIRMED"
        if session.manifest_json.get("manual_resource_release")
        else "PENDING_AUTH_RELEASE"
        if session.manifest_json.get("cancel_auth_unknown")
        or any(
            (item.get("diagnostic", {}).get("admin_session_cleanup") or {}).get("required")
            and not (item.get("diagnostic", {}).get("admin_session_cleanup") or {}).get("logout_verified")
            for item in results
        )
        else "NOT_REQUIRED_READONLY"
        if terminal
        else "PENDING",
        "preflight": run.preflight_json if run else {},
        "manifest": session.manifest_json,
        "match_selection": session.manifest_json.get("match_selection"),
        "cases": results,
        "consistency": consistency,
        "defect_drafts": drafts,
        "candidate_trace": result_trace(db, project_id, session, results),
        "release_recommendation": "可由负责人复核冻结范围" if outcome == "PASS" else "不建议放行冻结范围",
    }
