"""Export an isolated sports session and hash-verified sanitized evidence.

Reads the same session_report service as the UI. Never retries a run, changes
an approval, or copies credentials. Output must stay inside this worktree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "test-platform-v2/backend"
sys.path.insert(0, str(BACKEND))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--project-id", type=int, default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "artifacts/sports-qa"):
        parser.error("output must be inside this worktree's artifacts/sports-qa")
    from app.aiqe.models.artifact import RunArtifact
    from app.core.db import SessionLocal
    from app.services.sports_qa_report import session_report

    output.mkdir(parents=True, exist_ok=True)
    (output / "evidence").mkdir(exist_ok=True)
    with SessionLocal() as db:
        report = session_report(db, args.project_id, args.session_id)
        index = []
        extensions = {
            "SCREENSHOT": ".png",
            "PLAYWRIGHT_TRACE": ".zip",
            "DOM_SNAPSHOT": ".html",
        }
        for case in report["cases"]:
            for artifact_id in case["artifact_ids"]:
                artifact = db.get(RunArtifact, artifact_id)
                entry = {
                    "case_id": case["case_id"],
                    "id": artifact.id,
                    "type": artifact.artifact_type,
                    "sha256": artifact.sha256,
                    "status": artifact.upload_status,
                    "file": None,
                }
                if (
                    artifact.upload_status == "AVAILABLE"
                    and artifact.redaction_status == "sanitized"
                ):
                    source = Path(
                        artifact.storage_uri.removeprefix("file://")
                    ).resolve()
                    if not source.is_relative_to(ROOT):
                        raise ValueError("refusing evidence outside this worktree")
                    content = source.read_bytes()
                    if hashlib.sha256(content).hexdigest() != artifact.sha256:
                        raise ValueError("evidence hash changed while exporting")
                    suffix = extensions.get(artifact.artifact_type, ".json")
                    filename = f"{case['case_id']}-{artifact.artifact_type}-{artifact.id}{suffix}"
                    destination = output / "evidence" / filename
                    destination.write_bytes(content)
                    entry["file"] = str(destination)
                index.append(entry)
        db.commit()
    (output / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    (output / "evidence-index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [
        "# 体育Test5真实测试报告",
        "",
        f"Session：{report['session_id']}",
        f"Run：{report['run_id']}",
        f"冻结套件指纹：{report['suite_checksum']}",
        "",
        (
            f"结果：{report['outcome']}；通过{report['passed']}/{report['total']}，失败{report['failed']}，"
            f"阻塞{report['blocked']}，未执行{report['not_run']}，证据不足{report['not_proven']}。"
        ),
        "",
        "阻塞计入实际执行分母，用户明确排除项单列、不计为通过。所有通过均需断言与必要证据；本报告不自动放行版本。",
        "",
        "| 用例 | 标题 | 结果 | 原因 |",
        "|---|---|---|---|",
    ]
    for case in report["cases"]:
        diagnostic = case.get("diagnostic") or {}
        message = (
            diagnostic.get("message")
            or "；".join(case["reasons"])
            or "必需断言与证据通过"
        )
        message = message.replace("\n", " ").replace("|", "\\|")[:800]
        lines.append(
            f"| {case['case_id']} | {case['title']} | {case['outcome']} | {message} |"
        )
    if report.get("excluded_cases"):
        lines.extend(
            [
                "",
                "## 按用户决定排除",
                "",
                f"基线{report['scope_total']}项，实际执行{report['total']}项；排除项不算通过。",
            ]
        )
        for exclusion in report["excluded_cases"]:
            lines.append(
                f"- {exclusion['case_id']}：{exclusion['reason']}（{exclusion['source_ref']}）"
            )
    selection = report.get("match_selection")
    if selection:
        lines.extend(
            [
                "",
                "## 本轮自动选赛",
                "",
                selection["message"],
                "",
                f"采样时间：{selection['selected_at']}；本轮数据有效至：{selection['expires_at']}",
                f"所选赛事：{json.dumps(selection.get('match'), ensure_ascii=False)}",
                f"选赛快照SHA256：{report['manifest']['selection_checksum']}",
            ]
        )
    for case in report["cases"]:
        lines.extend(
            [
                "",
                f"## {case['case_id']} · {case['title']}",
                "",
                f"依据：{case['source_ref']}",
            ]
        )
        for assertion in case.get("assertions", []):
            if assertion["status"] != "PASS":
                lines.append(
                    f"- 断言{assertion['key']}：{assertion['status']}，"
                    f"预期 `{json.dumps(assertion['expected'], ensure_ascii=False)}`，"
                    f"实际 `{json.dumps(assertion['actual'], ensure_ascii=False)[:800]}`"
                )
        for evidence in index:
            if evidence["case_id"] == case["case_id"] and evidence["file"]:
                lines.append(
                    f"- [{evidence['type']}]({Path(evidence['file']).as_posix()}) · SHA256 `{evidence['sha256']}`"
                )
        diagnostic = case.get("diagnostic") or {}
        for key in (
            "admin_session_cleanup",
            "user_session_cleanup",
            "news_mapping",
            "login_method",
        ):
            if diagnostic.get(key):
                lines.extend(
                    [
                        "",
                        key + ":",
                        "```json",
                        json.dumps(diagnostic[key], ensure_ascii=False, indent=2),
                        "```",
                    ]
                )
        provenance = (case.get("diagnostic") or {}).get("runtime_provenance")
        if provenance:
            lines.extend(
                ["", "运行指纹：", "```json", json.dumps(provenance, indent=2), "```"]
            )
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "session_id": args.session_id,
                "outcome": report["outcome"],
                "passed": report["passed"],
                "total": report["total"],
                "evidence": len(index),
                "output": str(output),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
