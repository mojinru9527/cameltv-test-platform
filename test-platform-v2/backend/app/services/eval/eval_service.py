"""Senior QA Evaluator Service: Review, Freeze/Dispatch, Risk Waiver, and KB Evolution."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.eval_set import EvalItem, EvalSet, EvalWaiver, KnowledgePatch
from app.models.knowledge import KnowledgeSource
from app.services.eval.eval_scorer import (
    ALL_7_DIMENSIONS,
    DIMENSION_LABELS,
    score_eval_set_quality,
    score_release_readiness,
)
from app.services.knowledge import business_kb_service


def _loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _item_to_dict(item: EvalItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "eval_set_id": item.eval_set_id,
        "item_code": item.item_code,
        "dimension": item.dimension,
        "dimension_label": DIMENSION_LABELS.get(item.dimension, item.dimension),
        "priority": item.priority,
        "is_hard_gate": bool(item.is_hard_gate),
        "title": item.title,
        "source_trace": _loads(item.source_trace_json, {}),
        "preconditions": item.preconditions,
        "target_clients": _loads(item.target_clients_json, []),
        "execution_mode": item.execution_mode,
        "executable_spec": _loads(item.executable_spec_json, {}),
        "oracle": _loads(item.oracle_json, {}),
        "review_action": item.review_action,
        "review_note": item.review_note,
        "latest_run_id": item.latest_run_id,
        "execution_outcome": item.execution_outcome,
        "execution_summary": _loads(item.execution_summary_json, {}),
    }


def _waiver_to_dict(w: EvalWaiver) -> dict[str, Any]:
    return {
        "id": w.id,
        "eval_set_id": w.eval_set_id,
        "eval_item_id": w.eval_item_id,
        "waiver_type": w.waiver_type,
        "priority_at_waive": w.priority_at_waive,
        "business_reason": w.business_reason,
        "approver_name": w.approver_name,
        "created_by": w.created_by,
        "linked_defect_id": w.linked_defect_id,
        "expires_at": w.expires_at.isoformat() if w.expires_at else None,
        "status": w.status,
        "created_at": w.created_at.isoformat() if w.created_at else None,
    }


def _patch_to_dict(p: KnowledgePatch) -> dict[str, Any]:
    return {
        "id": p.id,
        "project_id": p.project_id,
        "eval_set_id": p.eval_set_id,
        "target_version": p.target_version,
        "trigger_source": p.trigger_source,
        "operation": p.operation,
        "target_source_id": p.target_source_id,
        "card_type": p.card_type,
        "proposed_title": p.proposed_title,
        "proposed_content": p.proposed_content,
        "reason": p.reason,
        "status": p.status,
        "applied_by": p.applied_by,
        "applied_at": p.applied_at.isoformat() if p.applied_at else None,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _compute_eval_set_hash(eval_set: EvalSet, items: list[EvalItem]) -> str:
    canonical = {
        "eval_set_id": eval_set.id,
        "pack_slug": eval_set.pack_slug,
        "target_version": eval_set.target_version,
        "scope_profile": eval_set.scope_profile,
        "items": [
            {
                "code": it.item_code,
                "dim": it.dimension,
                "prio": it.priority,
                "hard": bool(it.is_hard_gate),
                "title": it.title,
                "clients": _loads(it.target_clients_json, []),
                "mode": it.execution_mode,
                "spec": _loads(it.executable_spec_json, {}),
                "oracle": _loads(it.oracle_json, {}),
            }
            for it in items
            if it.review_action != "deleted"
        ],
    }
    raw = json.dumps(canonical, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _recompute_quality_score(db: Session, eval_set: EvalSet) -> dict[str, Any]:
    items = list(
        db.scalars(select(EvalItem).where(EvalItem.eval_set_id == eval_set.id).order_by(EvalItem.id.asc())).all()
    )
    refs = _loads(eval_set.source_refs_json, {})
    acs = refs.get("acs") or []
    ac_ids = [str(a.get("id")) for a in acs if isinstance(a, dict) and a.get("id")]
    quality = score_eval_set_quality(
        [_item_to_dict(it) for it in items],
        ac_ids=ac_ids,
        scope_profile=eval_set.scope_profile,
    )
    eval_set.quality_score = float(quality["total_score"])
    eval_set.quality_breakdown_json = json.dumps(quality, ensure_ascii=False)
    db.flush()
    return quality


def recompute_release_readiness(db: Session, eval_set: EvalSet) -> dict[str, Any]:
    items = list(
        db.scalars(select(EvalItem).where(EvalItem.eval_set_id == eval_set.id).order_by(EvalItem.id.asc())).all()
    )
    waivers = list(
        db.scalars(select(EvalWaiver).where(EvalWaiver.eval_set_id == eval_set.id)).all()
    )
    res = score_release_readiness(
        [_item_to_dict(it) for it in items],
        [_waiver_to_dict(w) for w in waivers],
    )
    # Auto-mark expired waivers in DB
    expired_ids = set(res.get("expired_waiver_ids") or [])
    if expired_ids:
        for w in waivers:
            if w.id in expired_ids and w.status == "active":
                w.status = "expired"
                # Flip waived item back to FAIL so expired technical debt re-surfaces!
                for it in items:
                    if it.id == w.eval_item_id and it.execution_outcome == "WAIVED_FAIL":
                        it.execution_outcome = "FAIL"

    eval_set.release_score = float(res["release_score"])
    eval_set.release_verdict = str(res["release_verdict"])
    eval_set.release_breakdown_json = json.dumps(res, ensure_ascii=False)
    db.flush()
    return res


def serialize_eval_set_detail(db: Session, eval_set: EvalSet) -> dict[str, Any]:
    items = list(
        db.scalars(select(EvalItem).where(EvalItem.eval_set_id == eval_set.id).order_by(EvalItem.id.asc())).all()
    )
    waivers = list(
        db.scalars(select(EvalWaiver).where(EvalWaiver.eval_set_id == eval_set.id).order_by(EvalWaiver.id.desc())).all()
    )
    patches = list(
        db.scalars(
            select(KnowledgePatch)
            .where(KnowledgePatch.project_id == eval_set.project_id, KnowledgePatch.eval_set_id == eval_set.id)
            .order_by(KnowledgePatch.id.desc())
        ).all()
    )
    return {
        "id": eval_set.id,
        "project_id": eval_set.project_id,
        "version_task_id": eval_set.version_task_id,
        "pack_slug": eval_set.pack_slug,
        "target_version": eval_set.target_version,
        "title": eval_set.title,
        "scope_profile": eval_set.scope_profile,
        "status": eval_set.status,
        "eval_set_hash": eval_set.eval_set_hash,
        "source_refs": _loads(eval_set.source_refs_json, {}),
        "quality_score": eval_set.quality_score,
        "quality_breakdown": _loads(eval_set.quality_breakdown_json, {}),
        "ambiguities": _loads(eval_set.ambiguities_json, []),
        "exclusions": _loads(eval_set.exclusions_json, []),
        "release_score": eval_set.release_score,
        "release_verdict": eval_set.release_verdict,
        "release_breakdown": _loads(eval_set.release_breakdown_json, {}),
        "approved_by": eval_set.approved_by,
        "approved_at": eval_set.approved_at.isoformat() if eval_set.approved_at else None,
        "created_at": eval_set.created_at.isoformat() if eval_set.created_at else None,
        "items": [_item_to_dict(it) for it in items],
        "waivers": [_waiver_to_dict(w) for w in waivers],
        "knowledge_patches": [_patch_to_dict(p) for p in patches],
    }


def list_eval_sets(db: Session, project_id: int, *, limit: int = 30) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(EvalSet)
            .where(EvalSet.project_id == project_id)
            .order_by(EvalSet.id.desc())
            .limit(max(1, min(limit, 100)))
        ).all()
    )
    return [
        {
            "id": r.id,
            "pack_slug": r.pack_slug,
            "target_version": r.target_version,
            "title": r.title,
            "scope_profile": r.scope_profile,
            "status": r.status,
            "quality_score": r.quality_score,
            "release_score": r.release_score,
            "release_verdict": r.release_verdict,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


def get_eval_set_detail(db: Session, project_id: int, eval_set_id: int) -> dict[str, Any]:
    row = db.get(EvalSet, eval_set_id)
    if row is None or int(row.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")
    return serialize_eval_set_detail(db, row)


def update_eval_item(
    db: Session,
    project_id: int,
    eval_set_id: int,
    item_id: int,
    *,
    title: str | None = None,
    priority: str | None = None,
    is_hard_gate: bool | None = None,
    target_clients: list[str] | None = None,
    oracle: dict[str, Any] | None = None,
    review_action: str | None = None,
    review_note: str | None = None,
    propose_kb_patch: bool = False,
) -> dict[str, Any]:
    eval_set = db.get(EvalSet, eval_set_id)
    if eval_set is None or int(eval_set.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")
    if eval_set.status in {"approved_frozen", "running", "completed"}:
        raise ValueError("评测集已冻结或执行中，禁止直接修改条目内容")

    item = db.get(EvalItem, item_id)
    if item is None or int(item.eval_set_id) != int(eval_set_id):
        raise LookupError(f"评测项 #{item_id} 不存在")

    if title is not None:
        item.title = title.strip()[:240]
    if priority is not None and priority in {"P0", "P1", "P2"}:
        item.priority = priority
    if is_hard_gate is not None:
        item.is_hard_gate = bool(is_hard_gate)
    if target_clients is not None:
        item.target_clients_json = json.dumps(target_clients, ensure_ascii=False)
    if oracle is not None:
        item.oracle_json = json.dumps(oracle, ensure_ascii=False)
    if review_action is not None and review_action in {"keep", "edited", "deleted", "added_by_human"}:
        item.review_action = review_action
    elif title is not None or oracle is not None or priority is not None:
        item.review_action = "edited"
    if review_note is not None:
        item.review_note = review_note.strip()

    if propose_kb_patch:
        trace = _loads(item.source_trace_json, {})
        kb_ids = trace.get("kb_source_ids") or []
        db.add(
            KnowledgePatch(
                project_id=project_id,
                eval_set_id=eval_set.id,
                target_version=eval_set.target_version,
                trigger_source="eval_review_feedback",
                operation="supersede" if item.review_action == "deleted" else "update",
                target_source_id=int(kb_ids[0]) if kb_ids else None,
                card_type="business_rule",
                proposed_title=item.title[:180],
                proposed_content=json.dumps(_loads(item.oracle_json, {}), ensure_ascii=False),
                reason=item.review_note or f"人工审核评测项 {item.item_code} ({item.review_action}) 触发知识纠偏",
                status="pending",
            )
        )

    db.flush()
    _recompute_quality_score(db, eval_set)
    return serialize_eval_set_detail(db, eval_set)


def add_human_eval_item(
    db: Session,
    project_id: int,
    eval_set_id: int,
    *,
    dimension: str,
    title: str,
    priority: str = "P1",
    is_hard_gate: bool = False,
    preconditions: str = "",
    target_clients: list[str] | None = None,
    execution_mode: str = "react_agent",
    instruction: str = "",
    oracle_expected: str = "",
    oracle_checks: list[str] | None = None,
    propose_kb_patch: bool = False,
) -> dict[str, Any]:
    eval_set = db.get(EvalSet, eval_set_id)
    if eval_set is None or int(eval_set.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")
    if eval_set.status in {"approved_frozen", "running", "completed"}:
        raise ValueError("评测集已冻结或执行中，禁止新增条目")
    if dimension not in ALL_7_DIMENSIONS:
        raise ValueError(f"dimension 必须为 {ALL_7_DIMENSIONS} 之一")

    existing = list(db.scalars(select(EvalItem).where(EvalItem.eval_set_id == eval_set_id)).all())
    code = f"EV-{len(existing) + 1:03d}"
    oracle = {"expected": oracle_expected.strip(), "checks": list(oracle_checks or [])}
    item = EvalItem(
        eval_set_id=eval_set.id,
        item_code=code,
        dimension=dimension,
        priority=priority if priority in {"P0", "P1", "P2"} else "P1",
        is_hard_gate=bool(is_hard_gate) or priority == "P0",
        title=title.strip()[:240],
        source_trace_json=json.dumps({"ac_ref": "HUMAN", "added_by_review": True}, ensure_ascii=False),
        preconditions=preconditions.strip(),
        target_clients_json=json.dumps(target_clients or ["desktop_chromium"], ensure_ascii=False),
        execution_mode=execution_mode,
        executable_spec_json=json.dumps({"instruction": instruction.strip() or title.strip()}, ensure_ascii=False),
        oracle_json=json.dumps(oracle, ensure_ascii=False),
        review_action="added_by_human",
    )
    db.add(item)
    if propose_kb_patch:
        db.add(
            KnowledgePatch(
                project_id=project_id,
                eval_set_id=eval_set.id,
                target_version=eval_set.target_version,
                trigger_source="eval_review_feedback",
                operation="add",
                card_type="business_rule",
                proposed_title=f"人工补充规则：{title.strip()[:120]}",
                proposed_content=f"前置条件：{preconditions}\n预期 Oracle：{oracle_expected}",
                reason="评测集人工审核阶段手补遗漏边界/业务规则",
                status="pending",
            )
        )
    db.flush()
    _recompute_quality_score(db, eval_set)
    return serialize_eval_set_detail(db, eval_set)


def approve_and_dispatch_eval_set(
    db: Session,
    project_id: int,
    eval_set_id: int,
    *,
    user_id: int,
    async_mode: bool = True,
    client_override: str | None = None,
    client_targets: list[str] | None = None,
    dry_run_dispatch: bool = False,
) -> dict[str, Any]:
    """Approve, freeze eval_set_hash, and automatically dispatch active items to QA Agent / mobile devices."""
    eval_set = db.get(EvalSet, eval_set_id)
    if eval_set is None or int(eval_set.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")

    items = list(
        db.scalars(select(EvalItem).where(EvalItem.eval_set_id == eval_set.id).order_by(EvalItem.id.asc())).all()
    )
    active_items = [it for it in items if it.review_action != "deleted"]
    if not active_items:
        raise ValueError("评测集内没有有效的评测项，无法批准派发")

    eval_set.eval_set_hash = _compute_eval_set_hash(eval_set, items)
    eval_set.approved_by = user_id
    eval_set.approved_at = datetime.now(UTC)
    eval_set.status = "approved_frozen" if dry_run_dispatch else "running"

    dispatched_runs: list[dict[str, Any]] = []
    if not dry_run_dispatch:
        from app.qa_agent import mobile_devices, service as qa_service

        for it in active_items:
            if it.execution_mode == "manual_only":
                continue
            spec = _loads(it.executable_spec_json, {})
            item_clients = [c for c in _loads(it.target_clients_json, ["desktop_chromium"]) if c and c != "api"]
            if client_targets:
                resolved_clients = [c.strip() for c in client_targets if str(c or "").strip()]
            elif client_override:
                resolved_clients = [client_override.strip()]
            else:
                resolved_clients = item_clients or ["desktop_chromium"]
            dedup_clients = list(dict.fromkeys(resolved_clients)) or ["desktop_chromium"]

            item_run_ids: list[str] = []
            item_outcomes: list[str] = []
            item_client_records: list[dict[str, Any]] = []

            for chosen_client in dedup_clients:
                try:
                    if it.execution_mode == "suite_step" and spec.get("suite_id"):
                        run = qa_service.launch_suite_run(
                            db,
                            project_id=project_id,
                            user_id=user_id,
                            pack_slug=eval_set.pack_slug,
                            suite_id=str(spec["suite_id"]),
                            mode="eval_set",
                            async_mode=async_mode,
                            extra_vars={"client_target": chosen_client, "eval_set_id": str(eval_set.id)},
                        )
                        rid = str(run.get("id") or "")
                        if rid:
                            item_run_ids.append(rid)
                        if not async_mode:
                            item_outcomes.append(str(run.get("outcome") or "BLOCKED"))
                        rec: dict[str, Any] = {"item_code": it.item_code, "run_id": rid, "client": chosen_client}
                        item_client_records.append(rec)
                        dispatched_runs.append(rec)
                    elif it.execution_mode == "mobile_probe" and spec.get("url"):
                        if chosen_client != "desktop_chromium":
                            probe = mobile_devices.probe_device(chosen_client, test_url=str(spec["url"]))
                            probe_ok = bool(probe.get("ok"))
                            outcome = "PASS" if probe_ok else "BLOCKED"
                        else:
                            visit = mobile_devices.visit_browser_on_client(
                                str(spec["url"]),
                                client_target="desktop_chromium",
                                owner=f"eval:{eval_set.id}:{it.id}",
                                timeout_seconds=25,
                            )
                            http_status = int(visit.get("http_status") or 0)
                            failed_reqs = list(visit.get("failed_requests") or [])
                            console_errs = list(visit.get("console_errors") or [])
                            probe_ok = 200 <= http_status < 400 and not failed_reqs
                            outcome = "PASS" if probe_ok else ("FAIL" if http_status >= 400 or failed_reqs else "BLOCKED")
                            probe = {
                                "ok": probe_ok,
                                "client": "desktop_chromium",
                                "http_status": http_status,
                                "final_url": visit.get("final_url") or str(spec["url"]),
                                "failed_request_count": len(failed_reqs),
                                "console_error_count": len(console_errs),
                            }
                        item_outcomes.append(outcome)
                        rec = {"item_code": it.item_code, "probe_ok": probe_ok, "outcome": outcome, "client": chosen_client, "probe": probe}
                        item_client_records.append(rec)
                        dispatched_runs.append({"item_code": it.item_code, "probe_ok": probe_ok, "client": chosen_client})
                    else:
                        instr = str(spec.get("instruction") or it.title)
                        run = qa_service.launch_agent_task(
                            db,
                            project_id=project_id,
                            user_id=user_id,
                            pack_slug=eval_set.pack_slug,
                            instruction=instr,
                            environment="test",
                            async_mode=async_mode,
                            client_target=chosen_client,
                        )
                        rid = str(run.get("id") or "")
                        if rid:
                            item_run_ids.append(rid)
                        if not async_mode:
                            item_outcomes.append(str(run.get("outcome") or "BLOCKED"))
                        rec = {"item_code": it.item_code, "run_id": rid, "client": chosen_client}
                        item_client_records.append(rec)
                        dispatched_runs.append(rec)
                except Exception as exc:
                    item_outcomes.append("BLOCKED")
                    item_client_records.append({"item_code": it.item_code, "client": chosen_client, "error": str(exc)[:300]})

            if item_run_ids:
                it.latest_run_id = item_run_ids[-1]
            if item_outcomes:
                if "FAIL" in item_outcomes:
                    it.execution_outcome = "FAIL"
                elif "BLOCKED" in item_outcomes:
                    it.execution_outcome = "BLOCKED"
                else:
                    it.execution_outcome = "PASS"
            it.execution_summary_json = json.dumps(
                {
                    "run_ids": item_run_ids,
                    "clients": dedup_clients,
                    "records": item_client_records,
                },
                ensure_ascii=False,
            )

        if not async_mode:
            eval_set.status = "completed"
        recompute_release_readiness(db, eval_set)

    db.flush()
    detail = serialize_eval_set_detail(db, eval_set)
    detail["dispatched_runs"] = dispatched_runs
    return detail


def record_item_outcome(
    db: Session,
    project_id: int,
    eval_set_id: int,
    item_id: int,
    *,
    outcome: str,
    run_id: str | None = None,
    summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    eval_set = db.get(EvalSet, eval_set_id)
    if eval_set is None or int(eval_set.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")
    item = db.get(EvalItem, item_id)
    if item is None or int(item.eval_set_id) != int(eval_set_id):
        raise LookupError(f"评测项 #{item_id} 不存在")
    if outcome not in {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}:
        raise ValueError("outcome 必须为 PASS / FAIL / BLOCKED / NOT_RUN")

    item.execution_outcome = outcome
    if run_id:
        item.latest_run_id = run_id
    if summary is not None:
        item.execution_summary_json = json.dumps(summary, ensure_ascii=False)
    db.flush()
    readiness = recompute_release_readiness(db, eval_set)
    eval_set.status = "running" if readiness["counts"].get("NOT_RUN") else "completed"
    db.flush()
    return serialize_eval_set_detail(db, eval_set)


def sync_eval_set_runs(
    db: Session,
    project_id: int,
    eval_set_id: int,
) -> dict[str, Any]:
    """Pull latest QaAgentRun outcomes for dispatched items, recompute release score, and emit defect KB patches."""
    from app.models.qa_agent import QaAgentRun

    eval_set = db.get(EvalSet, eval_set_id)
    if eval_set is None or int(eval_set.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")

    items = list(
        db.scalars(select(EvalItem).where(EvalItem.eval_set_id == eval_set.id).order_by(EvalItem.id.asc())).all()
    )
    item_run_map: dict[int, list[str]] = {}
    all_run_ids: list[str] = []
    for it in items:
        summary_data = _loads(it.execution_summary_json, {})
        rids = [str(r) for r in (summary_data.get("run_ids") or []) if r]
        if it.latest_run_id and str(it.latest_run_id) not in rids:
            rids.append(str(it.latest_run_id))
        if rids:
            item_run_map[it.id] = rids
            all_run_ids.extend(rids)
    run_ids = list(dict.fromkeys(all_run_ids))
    runs_by_id: dict[str, QaAgentRun] = {}
    if run_ids:
        for r in db.scalars(select(QaAgentRun).where(QaAgentRun.id.in_(run_ids))).all():
            runs_by_id[str(r.id)] = r

    synced_count = 0
    still_running = False
    new_defect_patches = 0
    existing_patch_titles = {
        p.proposed_title
        for p in db.scalars(
            select(KnowledgePatch).where(
                KnowledgePatch.project_id == project_id,
                KnowledgePatch.eval_set_id == eval_set.id,
            )
        ).all()
    }

    for it in items:
        rids = item_run_map.get(it.id) or []
        if it.review_action == "deleted" or not rids:
            continue
        matched_runs = [runs_by_id[rid] for rid in rids if rid in runs_by_id]
        if not matched_runs:
            continue
        if any(r.status in {"RUNNING", "PENDING"} for r in matched_runs):
            still_running = True
            continue
        if it.execution_outcome != "WAIVED_FAIL":
            per_run_outcomes = [
                r.outcome if r.outcome in {"PASS", "FAIL", "BLOCKED"} else "BLOCKED"
                for r in matched_runs
            ]
            if "FAIL" in per_run_outcomes:
                mapped = "FAIL"
            elif "BLOCKED" in per_run_outcomes:
                mapped = "BLOCKED"
            else:
                mapped = "PASS"
            if it.execution_outcome != mapped:
                it.execution_outcome = mapped
                synced_count += 1
            primary_run = matched_runs[-1]
            it.execution_summary_json = json.dumps(
                {
                    "run_id": primary_run.id,
                    "run_ids": [r.id for r in matched_runs],
                    "status": primary_run.status,
                    "outcome": mapped,
                    "passed_cases": sum(int(r.passed_cases or 0) for r in matched_runs),
                    "failed_cases": sum(int(r.failed_cases or 0) for r in matched_runs),
                    "blocked_cases": sum(int(r.blocked_cases or 0) for r in matched_runs),
                },
                ensure_ascii=False,
            )
            if mapped == "FAIL":
                failed_run = next((r for r in matched_runs if r.outcome == "FAIL"), primary_run)
                ptitle = f"缺陷防复发：{it.title[:120]}"
                if ptitle not in existing_patch_titles:
                    db.add(
                        KnowledgePatch(
                            project_id=project_id,
                            eval_set_id=eval_set.id,
                            target_version=eval_set.target_version,
                            trigger_source="execution_evidence",
                            operation="add",
                            card_type="defect_pattern",
                            proposed_title=ptitle,
                            proposed_content=(
                                f"评测项 {it.item_code}（{it.priority}/{it.dimension}）实测失败（Run {failed_run.id}）。\n"
                                f"预期 Oracle：{it.oracle_json}"
                            ),
                            reason=f"实测运行 {failed_run.id} 失败，沉淀为下版本回归防复发知识",
                            status="pending",
                        )
                    )
                    existing_patch_titles.add(ptitle)
                    new_defect_patches += 1

    if run_ids and not still_running:
        pending_manual = any(
            it.execution_mode == "manual_only" and it.review_action != "deleted" and it.execution_outcome == "NOT_RUN"
            for it in items
        )
        eval_set.status = "running" if pending_manual else "completed"
    db.flush()
    recompute_release_readiness(db, eval_set)
    detail = serialize_eval_set_detail(db, eval_set)
    detail["sync_meta"] = {
        "synced_count": synced_count,
        "still_running": still_running,
        "new_defect_patches": new_defect_patches,
    }
    return detail


def waive_eval_item(
    db: Session,
    project_id: int,
    eval_set_id: int,
    item_id: int,
    *,
    user_id: int,
    waiver_type: str = "risk_waive",
    business_reason: str,
    approver_name: str = "",
    ttl_days: int = 14,
    linked_defect_id: int | None = None,
    auto_create_defect: bool = False,
    updated_oracle_text: str = "",
) -> dict[str, Any]:
    """Sign a TTL-bounded Risk Waiver (WAIVED_FAIL) or Spec Update (UPDATE_SPEC -> KB Patch)."""
    eval_set = db.get(EvalSet, eval_set_id)
    if eval_set is None or int(eval_set.project_id) != int(project_id):
        raise LookupError(f"评测集 #{eval_set_id} 不存在")
    item = db.get(EvalItem, item_id)
    if item is None or int(item.eval_set_id) != int(eval_set_id):
        raise LookupError(f"评测项 #{item_id} 不存在")

    wtype = (waiver_type or "risk_waive").strip().lower()
    if wtype not in {"risk_waive", "update_spec"}:
        raise ValueError("waiver_type 必须为 risk_waive 或 update_spec")
    if not (business_reason or "").strip():
        raise ValueError("必须填写业务可接受理由或口径变更说明")

    # Iron Rule #2: P0 / hard-gate failures cannot be risk-waived!
    if wtype == "risk_waive":
        if bool(item.is_hard_gate) or item.priority == "P0":
            raise ValueError("P0 红线评测项禁止风险豁免（NO_GO），必须修复缺陷后再上线")
        if item.priority == "P1" and not (approver_name or "").strip():
            raise ValueError("P1 级失败项豁免必须填写业务/研发确认人姓名（approver_name）")

    # Optionally auto-create a tracked technical-debt Defect when waiving a real failure
    if wtype == "risk_waive" and auto_create_defect and linked_defect_id is None:
        from app.models.defect import Defect

        defect = Defect(
            project_id=project_id,
            defect_id=f"WAIVE-{eval_set.id}-{item.item_code}",
            title=f"[豁免转缺陷] {item.title[:240]}",
            description=(
                f"来源评测集：#{eval_set.id} {eval_set.title}（版本 {eval_set.target_version or '-'}）\n"
                f"评测项：{item.item_code}（{item.priority} / {item.dimension}）\n"
                f"业务豁免理由：{business_reason.strip()}\n"
                f"业务确认人：{approver_name.strip() or '-'}\n"
                f"豁免到期时间：{(datetime.now(UTC) + timedelta(days=max(1, min(int(ttl_days), 60)))).isoformat()}"
            ),
            severity=item.priority if item.priority in {"P0", "P1", "P2", "P3"} else "P2",
            status="open",
            creator_id=user_id,
        )
        db.add(defect)
        db.flush()
        linked_defect_id = defect.id

    expires_at = datetime.now(UTC) + timedelta(days=max(1, min(int(ttl_days), 60)))
    waiver = EvalWaiver(
        project_id=project_id,
        eval_set_id=eval_set.id,
        eval_item_id=item.id,
        waiver_type=wtype,
        priority_at_waive=item.priority,
        business_reason=business_reason.strip(),
        approver_name=(approver_name or "").strip(),
        created_by=user_id,
        linked_defect_id=linked_defect_id,
        expires_at=expires_at,
        status="active",
    )
    db.add(waiver)

    # Iron Rule #1: NEVER fake PASS! Always record WAIVED_FAIL honestly.
    if item.execution_outcome in {"FAIL", "BLOCKED"}:
        item.execution_outcome = "WAIVED_FAIL"

    # Iron Rule #5: UPDATE_SPEC generates a KnowledgePatch so the KB is updated for next version!
    if wtype == "update_spec":
        trace = _loads(item.source_trace_json, {})
        kb_ids = trace.get("kb_source_ids") or []
        db.add(
            KnowledgePatch(
                project_id=project_id,
                eval_set_id=eval_set.id,
                target_version=eval_set.target_version,
                trigger_source="waiver_update_spec",
                operation="update",
                target_source_id=int(kb_ids[0]) if kb_ids else None,
                card_type="business_rule",
                proposed_title=f"口径变更：{item.title[:120]}",
                proposed_content=(updated_oracle_text or business_reason).strip(),
                reason=f"执行后确认需求口径变更（{item.item_code}）：{business_reason.strip()}",
                status="pending",
            )
        )

    db.flush()
    recompute_release_readiness(db, eval_set)
    return serialize_eval_set_detail(db, eval_set)


def list_knowledge_patches(
    db: Session,
    project_id: int,
    *,
    status: str | None = None,
    eval_set_id: int | None = None,
    limit: int = 50,
    before_id: int | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(KnowledgePatch)
        .where(KnowledgePatch.project_id == project_id)
        .order_by(KnowledgePatch.id.desc())
        .limit(max(1, min(limit, 100)))
    )
    if before_id is not None:
        stmt = stmt.where(KnowledgePatch.id < before_id)
    if status:
        stmt = stmt.where(KnowledgePatch.status == status.strip().lower())
    if eval_set_id is not None:
        stmt = stmt.where(KnowledgePatch.eval_set_id == int(eval_set_id))
    return [_patch_to_dict(p) for p in db.scalars(stmt).all()]


def apply_knowledge_patch(
    db: Session,
    project_id: int,
    patch_id: int,
    *,
    user_id: int,
    decision: str = "apply",
) -> dict[str, Any]:
    """Apply or reject a cross-version KnowledgePatch (add/update/supersede/deprecate)."""
    patch = db.get(KnowledgePatch, patch_id)
    if patch is None or int(patch.project_id) != int(project_id):
        raise LookupError(f"知识变更草案 #{patch_id} 不存在")
    if patch.status != "pending":
        raise ValueError(f"知识变更草案 #{patch_id} 当前状态为 {patch.status}，无法重复处理")

    dec = (decision or "apply").strip().lower()
    if dec == "reject":
        patch.status = "rejected"
        patch.applied_by = user_id
        patch.applied_at = datetime.now(UTC)
        db.flush()
        return {"patch": _patch_to_dict(patch), "kb_result": None}
    if dec != "apply":
        raise ValueError("decision 必须为 apply 或 reject")

    kb_result: dict[str, Any] | None = None
    if patch.operation in {"supersede", "deprecate"} and patch.target_source_id:
        old_src = db.get(KnowledgeSource, patch.target_source_id)
        if old_src and int(old_src.project_id) == int(project_id):
            old_src.status = "superseded" if patch.operation == "supersede" else "deprecated"
            kb_result = {"updated_source_id": old_src.id, "new_status": old_src.status}
    else:
        ctype = patch.card_type if patch.card_type in business_kb_service.BUSINESS_CARD_TYPES else "business_rule"
        kb_result = business_kb_service.upsert_business_card(
            db,
            project_id,
            card_type=ctype,
            title=patch.proposed_title,
            content=patch.proposed_content or patch.reason,
            module_name=patch.target_version or "vnext",
            tags=[patch.trigger_source, patch.target_version or "active"],
            metadata={"target_version": patch.target_version, "patch_id": patch.id},
        )
        if kb_result.get("source_id") and patch.target_version:
            new_src = db.get(KnowledgeSource, kb_result["source_id"])
            if new_src:
                new_src.version = patch.target_version
                new_src.status = "indexed"
        if patch.operation == "update" and patch.target_source_id:
            old_src = db.get(KnowledgeSource, patch.target_source_id)
            if old_src and int(old_src.project_id) == int(project_id) and old_src.id != kb_result.get("source_id"):
                old_src.status = "superseded"

    patch.status = "applied"
    patch.applied_by = user_id
    patch.applied_at = datetime.now(UTC)
    db.flush()
    return {"patch": _patch_to_dict(patch), "kb_result": kb_result}
