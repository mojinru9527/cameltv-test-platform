"""Human mappings connect reviewed text to existing immutable executable suites."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.aiqe.models.run import TestRun
from app.aiqe.services.evidence_redactor import redact
from app.models.sports_qa import SportsQaSession
from app.models.sports_qa_binding import SportsQaCandidateBinding, SportsQaCandidateRun
from app.models.version_task import VersionTask
from app.schemas.sports_qa import SportsSessionIn
from app.services import sports_qa_candidates as candidates, sports_qa_service as sports
from app.services.sports_qa_validation import reject


def _get(db, project_id, binding_id):
    sports.require_enabled(project_id)
    row = db.get(SportsQaCandidateBinding, binding_id)
    if row is None or row.project_id != project_id:
        reject("CANDIDATE_BINDING_NOT_FOUND", "候选执行关联不存在", 404)
    if not _intact(row):
        reject("CANDIDATE_BINDING_CHANGED", "执行关联与冻结指纹不符", 409)
    return row


def _intact(row):
    return sports.digest(row.payload) == row.checksum and all(
        row.payload.get(key) == getattr(row, key)
        for key in ["project_id", "candidate_id", "suite_id", "version_task_id"]
    )


def _reviewed(db, project_id, candidate_id):
    row = candidates._get(db, project_id, candidate_id)
    review = row.review or {}
    if (row.status != "REVIEWED" or not row.reviewed_by or not row.reviewed_at
            or review.get("decision") != "REVIEWED" or review.get("confirmed") is not True
            or review.get("expected_checksum") != row.checksum):
        reject("CANDIDATE_NOT_REVIEWED", "候选尚未完成内容审核，不能关联执行", 409)
    cases = candidates._cases({"cases": review.get("cases") or row.payload["cases"]}, row.payload["sources"])
    if any(c["questions"] or not c["expected"].strip() for c in cases):
        reject("CANDIDATE_UNRESOLVED", "候选预期或待确认问题未完整审核", 409)
    ids = [source["id"] for source in row.payload["sources"]]
    current = redact(sports.read_target_contracts(db, project_id, ids))
    if sports.digest({"sources": current}) != row.payload["source_checksum"]:
        reject("CANDIDATE_SOURCES_CHANGED", "接口资料已变化，请重新生成和审核候选", 409)
    return row, cases


def _scope(db, project_id, candidate, suite_id, version_task_id):
    suite = sports.get_suite(db, project_id, suite_id)
    sports._check_definition(db, suite)
    sports.environment(db, project_id, suite.environment_id)
    version = db.get(VersionTask, version_task_id)
    if version is None or version.project_id != project_id:
        reject("VERSION_TASK_NOT_FOUND", "版本任务不属于当前项目", 404)
    if version.environment_id != suite.environment_id:
        reject("VERSION_ENVIRONMENT_MISMATCH", "版本任务和套件必须属于同一测试环境", 409)
    if candidate.version_task_id and candidate.version_task_id != version.id:
        reject("CANDIDATE_VERSION_MISMATCH", "不能替换候选原有关联的版本任务", 409)
    return suite


def detail(row):
    return {
        "id": row.id, "project_id": row.project_id, "candidate_id": row.candidate_id,
        "suite_id": row.suite_id, "version_task_id": row.version_task_id,
        "checksum": row.checksum, "payload": row.payload, "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "execution_note": "此关联记录人工确认的对应关系，不证明文字与断言自动等价；运行仍需套件独立批准。",
    }


def list_bindings(db, project_id):
    sports.require_enabled(project_id)
    rows = db.scalars(select(SportsQaCandidateBinding).where(SportsQaCandidateBinding.project_id == project_id)
                      .order_by(SportsQaCandidateBinding.created_at.desc(), SportsQaCandidateBinding.id).limit(100))
    return [detail(_get(db, project_id, row.id)) for row in rows]


def binding_detail(db, project_id, binding_id):
    row = _get(db, project_id, binding_id)
    records = db.execute(select(SportsQaSession, TestRun.status).join(
        SportsQaCandidateRun, SportsQaCandidateRun.session_id == SportsQaSession.id,
    ).outerjoin(TestRun, TestRun.id == SportsQaSession.execution_run_id).where(
        SportsQaCandidateRun.binding_id == row.id, SportsQaSession.project_id == project_id,
    ).order_by(SportsQaSession.created_at.desc(), SportsQaSession.id).limit(50)).all()
    return {**detail(row), "runs": [{
        "session_id": session.id, "run_id": session.execution_run_id,
        "status": status or "NOT_RUN", "version_task_id": session.version_task_id,
    } for session, status in records]}


def create(db, project_id, user_id, data):
    sports.require_enabled(project_id)
    value = data.model_dump()
    candidates._private({"note": data.note})
    request_checksum = sports.digest(value)

    def replay():
        old = db.scalar(select(SportsQaCandidateBinding).where(
            SportsQaCandidateBinding.project_id == project_id,
            SportsQaCandidateBinding.idempotency_key == data.idempotency_key,
        ))
        if old and old.request_checksum != request_checksum:
            reject("IDEMPOTENCY_CONFLICT", "同一请求标识不能用于不同关联", 409)
        return _get(db, project_id, old.id) if old else None

    old = replay()
    if old:
        return old
    candidate, cases = _reviewed(db, project_id, data.candidate_id)
    suite = _scope(db, project_id, candidate, data.suite_id, data.version_task_id)
    if (candidate.checksum != data.expected_candidate_checksum
            or sports.digest(candidate.review) != data.expected_review_checksum
            or suite.checksum != data.expected_suite_checksum):
        reject("CANDIDATE_BINDING_SCOPE_CHANGED", "候选、审核或套件已变化，请重新核对", 409)
    mappings = sorted([m.model_dump() for m in data.mappings], key=lambda m: m["candidate_index"])
    case_ids = {case["case_id"] for case in suite.definition_json["cases"]}
    if ([m["candidate_index"] for m in mappings] != list(range(1, len(cases) + 1))
            or len({m["suite_case_id"] for m in mappings}) != len(mappings)
            or any(m["suite_case_id"] not in case_ids for m in mappings)):
        reject("CANDIDATE_MAPPING_INVALID", "每条候选须对应一条不同的现有套件用例，不能缺项或引用未知用例", 422)
    payload = {
        "schema_version": "1.0", "project_id": project_id, "candidate_checksum": candidate.checksum,
        "review_checksum": sports.digest(candidate.review), "source_checksum": candidate.payload["source_checksum"],
        "reviewed_by": candidate.reviewed_by, "reviewed_at": candidate.reviewed_at.isoformat(),
        "cases": cases, "suite_checksum": suite.checksum, "environment_id": suite.environment_id,
        "mappings": mappings, "note": data.note,
        "candidate_id": candidate.id, "suite_id": suite.id, "version_task_id": data.version_task_id,
    }
    row = SportsQaCandidateBinding(project_id=project_id, candidate_id=candidate.id, suite_id=suite.id,
                                   version_task_id=data.version_task_id, created_by=user_id,
                                   idempotency_key=data.idempotency_key, request_checksum=request_checksum,
                                   checksum=sports.digest(payload), payload=payload)
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        old = replay()
        if old:
            return old
        raise
    sports._audit(db, project_id, user_id, "sports_qa.candidate_bound", row.id)
    return row


def marker(row):
    return {"binding_id": row.id, "checksum": row.checksum, "candidate_id": row.candidate_id}


def validate_launch(db, project_id, binding_id, suite_id, version_task_id):
    row = _get(db, project_id, binding_id)
    if row.suite_id != suite_id or row.version_task_id != version_task_id:
        reject("CANDIDATE_BINDING_SCOPE_CHANGED", "运行必须使用关联冻结的套件和版本任务", 409)
    candidate, cases = _reviewed(db, project_id, row.candidate_id)
    suite = _scope(db, project_id, candidate, suite_id, version_task_id)
    if (suite.checksum != row.payload["suite_checksum"] or candidate.checksum != row.payload["candidate_checksum"]
            or sports.digest(candidate.review) != row.payload["review_checksum"] or cases != row.payload["cases"]):
        reject("CANDIDATE_BINDING_SCOPE_CHANGED", "关联冻结后的资料或套件发生变化，请重新建立关联", 409)
    return row


def launch(db, project_id, user_id, binding_id, data):
    row = _get(db, project_id, binding_id)
    return sports.launch_session(db, project_id, user_id, SportsSessionIn(
        suite_id=row.suite_id, version_task_id=row.version_task_id, idempotency_key=data.idempotency_key,
    ), candidate_binding_id=row.id)


def record_run(db, binding, session):
    db.add(SportsQaCandidateRun(session_id=session.id, binding_id=binding.id))
    db.flush()


def result_trace(db, project_id, session, results):
    snapshot = session.manifest_json.get("candidate_binding")
    link = db.get(SportsQaCandidateRun, session.id)
    if not snapshot and link is None:
        return None
    invalid = {"status": "NOT_PROVEN", "reason": "候选关联来源或冻结指纹无法核对，不能证明候选覆盖", "cases": []}
    if not isinstance(snapshot, dict) or link is None:
        return invalid
    row = db.get(SportsQaCandidateBinding, link.binding_id)
    if (row is None or row.project_id != project_id or marker(row) != snapshot
            or not _intact(row) or row.suite_id != session.suite_id
            or row.version_task_id != session.version_task_id
            or row.payload.get("suite_checksum") != session.suite_checksum):
        return invalid
    actual = {case["case_id"]: case for case in results}
    cases = [{
        "candidate_index": m["candidate_index"], "title": row.payload["cases"][m["candidate_index"] - 1]["title"],
        "expected": row.payload["cases"][m["candidate_index"] - 1]["expected"], "suite_case_id": m["suite_case_id"],
        "outcome": actual.get(m["suite_case_id"], {}).get("outcome", "NOT_RUN"),
        "first_outcome": actual.get(m["suite_case_id"], {}).get("first_outcome", "NOT_RUN"),
        "artifact_ids": actual.get(m["suite_case_id"], {}).get("artifact_ids", []),
    } for m in row.payload["mappings"]]
    for case in cases:
        if case["outcome"] == "PASS" and not case["artifact_ids"]:
            case["outcome"] = "NOT_PROVEN"
    outcomes = {case["outcome"] for case in cases}
    status = "FAIL" if "FAIL" in outcomes else "PASS" if cases and outcomes == {"PASS"} else "NOT_PROVEN"
    return {"status": status, "binding_id": row.id, "candidate_id": row.candidate_id,
            "version_task_id": row.version_task_id, "binding_checksum": row.checksum,
            "suite_checksum": row.payload["suite_checksum"], "review_checksum": row.payload["review_checksum"],
            "cases": cases, "reason": "仅汇总人工映射用例的实际结果；完整套件结论仍单独展示。"}
