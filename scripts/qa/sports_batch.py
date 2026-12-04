"""Bounded acceptance rounds with a durable launch key and exclusive journal."""

from __future__ import annotations

import json
import os
import time
import uuid
from collections import Counter
from contextlib import contextmanager
from pathlib import Path


def checkpoint(path: Path, state: dict) -> None:
    temporary = path.with_name(path.name + "." + str(uuid.uuid4()) + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def journal_lock(path: Path):
    """OS releases the lock after crashes; the persistent lock file is harmless."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + ".lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("同一连续验收正在运行，请勿重复启动") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def trial_progress(state: dict) -> dict:
    """Separate execution closure from product outcomes; never infer release readiness."""
    reports = [
        item["report"]
        for item in state["rounds"]
        if item.get("report", {}).get("terminal")
    ]
    outcomes = Counter(report["outcome"] for report in reports)
    samples = Counter()
    versions = set()
    provenance_complete = bool(reports)
    for report in reports:
        cases = report.get("cases", [])
        provenance_complete = provenance_complete and bool(cases)
        for case in cases:
            if (
                case.get("outcome") in {"PASS", "FAIL"}
                and case.get("assertions")
                and case.get("artifact_ids")
            ):
                samples[case["case_id"]] += 1
            hashes = {
                key: value
                for key, value in (
                    (case.get("diagnostic") or {}).get("runtime_provenance") or {}
                ).items()
                if key.endswith("_sha256")
            }
            required = {
                f"{key}_sha256"
                for key in (
                    "runner",
                    "driver",
                    "executor",
                    "auth",
                    "business",
                    "comparison",
                    "match_selection",
                    "policy",
                )
            }
            provenance_complete = provenance_complete and required.issubset(hashes)
            versions.add(tuple(sorted(hashes.items())))
    tracked = "operator_events" in state
    same_version = provenance_complete and len(versions) == 1
    complete_batch = (
        state["status"] == "COMPLETED" and len(reports) == state["target"]["rounds"]
    )
    case_ids = state.get("case_ids", [])
    scope_complete = bool(case_ids) and all(
        {case["case_id"] for case in report.get("cases", [])} == set(case_ids)
        for report in reports
    )
    unique_sessions = all(report.get("session_id") for report in reports) and len(
        {report["session_id"] for report in reports}
    ) == len(reports)
    observed = (
        complete_batch
        and len(reports) >= 3
        and same_version
        and scope_complete
        and unique_sessions
        and tracked
        and not state["operator_events"]
        and all(
            report.get("status") == "COMPLETED" and not cleanup_unverified(report)
            for report in reports
        )
    )
    enough = (
        len(reports) >= 20
        and same_version
        and scope_complete
        and unique_sessions
        and all(samples[key] >= 10 for key in case_ids)
    )
    return {
        "completed_rounds": len(reports),
        "planned_rounds": state["target"]["rounds"],
        "business_outcomes": dict(outcomes),
        "same_execution_version": bool(same_version),
        "interruption_tracking": "RECORDED" if tracked else "UNKNOWN",
        "operator_events": state.get("operator_events"),
        "three_round_execution_observed": bool(observed),
        "case_samples_with_assertions_and_evidence": {
            key: samples[key] for key in case_ids
        },
        "sample_threshold_reached": enough,
        "long_term_stability": "待复核样本可比性"
        if enough
        else "待验证：至少20个有效任务、每项至少10次可比执行",
        "release_decision": "仍需负责人确认基线与业务放行；本报告不计算稳定率、不自动放行",
    }


def summarize(state: dict, output: Path) -> None:
    progress = trial_progress(state)
    checkpoint(output / "trial-progress.json", progress)
    lines = [
        "# 体育连续验收",
        "",
        f"进度：{state['status']}；计划 {state['target']['rounds']} 轮。",
        f"套件：{state['target']['suite_id']}；指纹：{state['checksum']}",
        "",
        "排除项不计为通过；本报告不自动放行版本。",
        "",
        (
            f"自动执行进度：{progress['completed_rounds']}/{progress['planned_rounds']} 轮结束；"
            f"业务结果 {json.dumps(progress['business_outcomes'], ensure_ascii=False)}。"
        ),
        (
            f"同一执行版本：{'已核对' if progress['same_execution_version'] else '未证实'}；"
            f"中断/恢复记录：{len(progress['operator_events']) if progress['operator_events'] is not None else '历史记录未知'}。"
        ),
        f"同版本三轮自行完成：{'已观察到' if progress['three_round_execution_observed'] else '尚未证实'}。",
        f"长期稳定性：{progress['long_term_stability']}。",
        progress["release_decision"],
        "",
    ]
    for index, item in enumerate(state["rounds"], 1):
        lines.extend([f"## 第 {index} 轮", ""])
        report = item.get("report")
        if not report:
            lines.extend([f"状态：{item['status']}；恢复时使用原派发标识。", ""])
            continue
        sid = report["session_id"]
        lines.extend(
            [
                (
                    f"结果：{report['outcome']}；通过 {report['passed']}/{report['total']}；"
                    f"失败 {report.get('failed', 0)}；阻塞 {report.get('blocked', 0)}。"
                ),
                f"[完整报告]({sid}.md) · [原始诊断与证据索引]({sid}.json)",
                "",
            ]
        )
        selection = report.get("match_selection") or {}
        selected = {
            key: selection.get(key)
            for key in (
                "status",
                "selected_at",
                "expires_at",
                "match",
                "day",
                "calendar_day",
                "calendar_note",
                "message",
            )
        }
        lines.append("本轮选赛：`" + json.dumps(selected, ensure_ascii=False) + "`")
        for excluded in report.get("excluded_cases", []):
            lines.append(f"- 排除 {excluded['case_id']}：{excluded['reason']}")
        for case in report.get("cases", []):
            cleanup = (case.get("diagnostic") or {}).get("admin_session_cleanup") or {}
            if cleanup.get("required"):
                lines.append(
                    f"- {case['case_id']} 后台退出确认：{cleanup.get('logout_verified', False)}"
                )
            if case["outcome"] != "PASS":
                lines.append(
                    f"- {case['case_id']} {case['outcome']}：{'；'.join(case.get('reasons', []))}"
                )
                for assertion in case.get("assertions", []):
                    if assertion.get("status") != "PASS":
                        lines.append(
                            "  断言：`"
                            + json.dumps(assertion, ensure_ascii=False)
                            + "`"
                        )
                lines.append(
                    "  诊断：`"
                    + json.dumps(case.get("diagnostic", {}), ensure_ascii=False)
                    + "`"
                )
                lines.append(
                    "  证据：`"
                    + json.dumps(case.get("evidence", []), ensure_ascii=False)
                    + "`"
                )
        lines.append("")
    if state.get("stop_reason"):
        lines.extend(["停止原因：" + state["stop_reason"], ""])
    (output / "连续验收汇总.md").write_text("\n".join(lines), encoding="utf-8")


def cleanup_unverified(report: dict) -> bool:
    for case in report.get("cases", []):
        proof = (case.get("diagnostic") or {}).get("admin_session_cleanup") or {}
        if proof.get("required") and not proof.get("logout_verified"):
            return True
    return False


def run_batch(client, args, request, save_report) -> int:
    """Resume before any new launch; never approve or silently switch a suite."""
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    path = output / "batch-state.json"
    target = {
        "control_url": args.control_url.rstrip("/"),
        "project_id": args.project_id,
        "suite_id": args.suite_id,
        "version_task_id": args.version_task_id,
        "rounds": args.max_runs,
        "interval": args.interval,
    }
    with journal_lock(path):
        suites = request(client, "GET", "/sports-qa/suites")
        suite = next((s for s in suites if s["id"] == args.suite_id), None)
        if suite is None:
            raise RuntimeError("指定体育套件不存在")
        if path.exists():
            state = json.loads(path.read_text(encoding="utf-8"))
            if state.get("schema_version") != 1 or state.get("target") != target:
                raise RuntimeError("恢复参数与验收记录不同，请使用原参数或新的输出目录")
            if state.get("checksum") != suite["checksum"]:
                raise RuntimeError("套件指纹已变更，不能恢复原验收")
            if state["status"] != "COMPLETED" and "operator_events" in state:
                state["operator_events"].append({"kind": "RESUMED", "at": time.time()})
        else:
            state = {
                "schema_version": 1,
                "target": target,
                "checksum": suite["checksum"],
                "status": "RUNNING",
                "rounds": [],
                "case_ids": [
                    case["case_id"]
                    for case in suite.get("definition", {}).get("cases", [])
                ],
                "operator_events": [],
            }
            checkpoint(path, state)
        state.pop("stop_reason", None)
        summarize(state, output)
        try:
            while True:
                item = state["rounds"][-1] if state["rounds"] else None
                if item is None or item["status"] == "COMPLETED":
                    if item and cleanup_unverified(item["report"]):
                        state["status"] = "STOPPED"
                        state["stop_reason"] = (
                            "后台退出尚未确认，停止后续轮次；请在平台核对原运行的释放证据。"
                        )
                        return 2
                    if len(state["rounds"]) == args.max_runs:
                        state["status"] = "COMPLETED"
                        break
                    if item:
                        remaining = item["finished_at"] + args.interval - time.time()
                        if remaining > 0:
                            time.sleep(min(30, remaining))
                            continue
                    preflight = request(
                        client, "GET", f"/sports-qa/suites/{args.suite_id}/preflight"
                    )
                    if not preflight["ok"]:
                        state["status"] = "STOPPED"
                        state["stop_reason"] = json.dumps(preflight, ensure_ascii=False)
                        return 2
                    item = {"status": "LAUNCHING", "idempotency_key": str(uuid.uuid4())}
                    state["rounds"].append(item)
                    state["status"] = "RUNNING"
                    checkpoint(path, state)  # Must reach disk before the POST.
                if not item.get("session_id"):
                    report = request(
                        client,
                        "POST",
                        "/sports-qa/sessions",
                        json={
                            "suite_id": args.suite_id,
                            "version_task_id": args.version_task_id,
                            "idempotency_key": item["idempotency_key"],
                        },
                    )
                    item.update(session_id=report["session_id"], status="RUNNING")
                    checkpoint(path, state)
                deadline = time.monotonic() + args.timeout
                while True:
                    report = request(
                        client, "GET", f"/sports-qa/sessions/{item['session_id']}"
                    )
                    if report.get("suite_checksum") != state["checksum"]:
                        raise RuntimeError("运行报告与批准套件指纹不符")
                    if report["terminal"]:
                        save_report(report, output)
                        item.update(
                            status="COMPLETED", report=report, finished_at=time.time()
                        )
                        checkpoint(path, state)
                        summarize(state, output)
                        print(
                            json.dumps(
                                {
                                    "round": len(state["rounds"]),
                                    "session_id": report["session_id"],
                                    "outcome": report["outcome"],
                                    "passed": report["passed"],
                                    "total": report["total"],
                                },
                                ensure_ascii=False,
                            ),
                            flush=True,
                        )
                        break
                    if time.monotonic() >= deadline:
                        # Keep the active session; resume observes it instead of releasing
                        # an exclusive account while the runner could still be using it.
                        state["status"] = "WAITING"
                        if "operator_events" in state:
                            state["operator_events"].append(
                                {"kind": "WAIT_TIMEOUT", "at": time.time()}
                            )
                        state["stop_reason"] = (
                            "等待超时；原任务继续运行。用相同命令恢复，或在平台取消并确认后台退出。"
                        )
                        return 3
                    time.sleep(args.poll)
            failed = any(r["report"]["outcome"] != "PASS" for r in state["rounds"])
            print(
                json.dumps(
                    {
                        "batch_status": "COMPLETED",
                        "outcome": "FAIL" if failed else "PASS",
                        "completed_rounds": len(state["rounds"]),
                        "summary": str(output / "连续验收汇总.md"),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            return int(failed)
        except KeyboardInterrupt:
            state["status"] = "INTERRUPTED"
            if "operator_events" in state:
                state["operator_events"].append(
                    {"kind": "INTERRUPTED", "at": time.time()}
                )
            raise
        except Exception:
            state["status"] = "INTERRUPTED"
            if "operator_events" in state:
                state["operator_events"].append(
                    {"kind": "CONNECTION_OR_EXECUTION_ERROR", "at": time.time()}
                )
            state["stop_reason"] = "连接或执行中断；保留原派发标识，使用相同命令恢复。"
            raise
        finally:
            checkpoint(path, state)
            summarize(state, output)
