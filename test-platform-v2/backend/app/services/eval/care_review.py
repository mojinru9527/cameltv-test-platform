"""Independent bilingual adjudication against immutable technical observations."""

import json
from datetime import datetime, UTC
from app.services.eval.care_contract import TRANSLATION, complete, review_digest
from app.services.eval.evidence import check
from app.services.eval.news_evidence import digest


def apply(es, item, user_id, client, proof, decision, note):
    from app.services.eval.eval_service import _clients, _verified_probe

    if user_id in (es.approved_by, es.created_by) or not user_id:
        raise PermissionError("需由生成与派发人以外的双语人员复核")
    if (
        item.eval_set_id != es.id
        or es.status not in ("running", "completed")
        or item.review_action == "deleted"
        or item.execution_outcome == "WAIVED_FAIL"
        or item.execution_mode != "care_evidence"
        or client not in _clients(item)
    ):
        raise ValueError("非已执行的客服评测项或终端")
    spec = json.loads(item.executable_spec_json)
    key = spec.get("case")
    if key not in TRANSLATION["plan"] or key == "TR-20":
        raise ValueError("无翻译任务或需先确认产品口径")
    data = json.loads(item.execution_summary_json)
    matches = [r for r in data.get("records", []) if r.get("client") == client]
    if len(matches) != 1 or not es.eval_set_hash or data.get("verified_hash") != es.eval_set_hash:
        raise ValueError("批次或终端不匹配")
    row = matches[0]
    if not proof or row.get("proof") != proof or row.get("probe") is not True or not _verified_probe(item, row, data):
        raise ValueError("证据有变更，请重新加载")
    if decision not in ("approve", "reject", "revoke") or not 6 <= len(note.strip()) <= 500:
        raise ValueError("请填写具体复核依据（6 至 500 字）")
    device = row.get("device") or {}
    previous = device.get("language_review") or {}
    revoke = decision == "revoke"
    if revoke:
        if row["outcome"] != "PASS" or previous.get("approved") is not True:
            raise ValueError("只能撤回已确认的译文")
    elif row["outcome"] != "BLOCKED" or row.get("gap") != "NEEDS_REVIEW":
        raise ValueError("仅允许复核尚未裁定的语义")
    material = device.get("translation") or device
    if not (
        (material.get("source") and (material.get("incoming") or material.get("translations")))
        or (material.get("draft") and material.get("preview"))
    ):
        raise ValueError("未取得原文与译文")
    if key in TRANSLATION["pairs"]:
        ref = TRANSLATION["pairs"][key]
        pair = [ref[2], material.get("preview")]
        if (
            material.get("source") != ref[2]
            or material.get("draft") != ref[4]
            or material.get("received") != pair
            or material.get("restored") != pair
        ):
            raise ValueError("实收与原文不一致")
    semantic = [a for a in row.get("assertions", []) if a.get("check") == "语义复核"]
    if semantic != [check("语义复核", True if revoke else None, True)]:
        raise ValueError("语义结果不可覆盖")
    entry = dict(
        reviewer=user_id,
        note=note.strip(),
        decision=decision,
        recorded_at=datetime.now(UTC).isoformat(),
        evidence_sha256=review_digest(device),
        previous_proof=proof,
        binding=device.get("binding"),
    )
    device["language_review"] = {**entry, "approved": True}
    semantic[0].update(check("语义复核", True, True))
    if not complete(row, key, client, spec["care"], es.eval_set_hash):
        raise ValueError("技术断言未通过或证据不完整")
    accepted = decision == "approve"
    device["language_review"]["approved"] = accepted
    row.setdefault("review_history", []).append(entry)
    semantic[0].update(check("语义复核", None if revoke else accepted, True))
    outcome = semantic[0]["status"]
    row.update(
        outcome=outcome,
        business_outcome=outcome,
        reason={"approve": "双语复核通过", "reject": "双语复核不通过", "revoke": "复核已撤回"}[decision],
    )
    row.pop("gap", None)
    if revoke:
        row["gap"] = "NEEDS_REVIEW"
    row.pop("proof")
    row["proof"] = digest([es.eval_set_hash, item.item_code, row])
    item.execution_summary_json = json.dumps(data, ensure_ascii=False)


def review(db, project_id, set_id, item_id, user_id, **payload):
    from app.services.eval.eval_service import _locked_set, EvalItem, sync_eval_set_runs

    es = _locked_set(db, project_id, set_id)
    item = db.get(EvalItem, item_id, with_for_update=True, populate_existing=True)
    if item is None or item.eval_set_id != es.id:
        raise LookupError("评测项不存在")
    apply(es, item, user_id, **payload)
    db.flush()
    return sync_eval_set_runs(db, project_id, es.id)
