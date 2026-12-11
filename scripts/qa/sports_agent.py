"""Sports QA operator: doctor, import, run/watch and periodic approved-suite execution.

Credentials come from CAMELTV_JWT or a password prompt. Never auto-approves a suite.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx


def request(client: httpx.Client, method: str, path: str, **kwargs):
    response = client.request(method, "/api/v1" + path, **kwargs)
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != 0:
        raise RuntimeError(payload.get("msg") or "平台拒绝请求")
    return payload.get("data")


def save_report(report: dict, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / f"{report['session_id']}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    lines = [
        f"# 体育测试报告 {report['session_id']}",
        "",
        f"结论：{report['outcome']}",
        f"通过：{report['passed']}/{report['total']}；首轮：{report['first_passed']}/{report['total']}",
        f"执行 Run：{report['run_id']}",
        "",
        "| 用例 | 端 | 结论 | 原因 |",
        "| --- | --- | --- | --- |",
    ]
    for case in report["cases"]:
        title = case["title"].replace("|", "\\|").replace("\n", " ")
        reasons = "; ".join(case["reasons"]).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {title} | {case['platform']} | {case['outcome']} | {reasons} |"
        )
    lines.extend(
        ["", report["release_recommendation"], "", "本报告不包含原生 App 覆盖。"]
    )
    (output / f"{report['session_id']}.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def wait_run(
    client: httpx.Client, session_id: str, timeout: float, poll: float, output: Path
) -> int:
    deadline = time.monotonic() + timeout
    while True:
        report = request(client, "GET", f"/sports-qa/sessions/{session_id}")
        if report["terminal"]:
            save_report(report, output)
            print(
                json.dumps(
                    {
                        key: report[key]
                        for key in (
                            "session_id",
                            "status",
                            "outcome",
                            "passed",
                            "total",
                        )
                    },
                    ensure_ascii=False,
                )
            )
            return 0 if report["outcome"] == "PASS" else 1
        if time.monotonic() >= deadline:
            request(client, "POST", f"/sports-qa/sessions/{session_id}/cancel")
            report = request(client, "GET", f"/sports-qa/sessions/{session_id}")
            save_report(report, output)
            print(
                "等待执行超时，已取消任务。请检查 Runner 与任务预检。", file=sys.stderr
            )
            return 3
        time.sleep(min(poll, max(0.01, deadline - time.monotonic())))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["doctor", "import", "run", "watch", "loop", "batch"]
    )
    parser.add_argument("--control-url", default="http://127.0.0.1:8367")
    parser.add_argument("--project-id", type=int, required=True)
    parser.add_argument("--username", default="")
    parser.add_argument("--suite-id", default="")
    parser.add_argument("--suite-file", type=Path)
    parser.add_argument("--session-id", default="")
    parser.add_argument("--version-task-id", type=int)
    parser.add_argument("--idempotency-key", default="")
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--poll", type=float, default=3)
    parser.add_argument("--interval", type=float, default=3600)
    parser.add_argument("--max-runs", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("artifacts/sports-qa"))
    args = parser.parse_args()
    if args.mode == "batch" and args.max_runs > 20:
        parser.error("连续验收每批最多20轮；请明确本批轮数")
    if (
        args.timeout <= 0
        or not 0 < args.poll <= 60
        or args.interval < 1
        or not 1 <= args.max_runs <= 1000
    ):
        parser.error("timeout/poll/interval/max-runs 超出有效范围")
    target = urlsplit(args.control_url)
    if (
        target.scheme not in {"http", "https"}
        or not target.hostname
        or target.username
        or target.password
    ):
        parser.error("控制平台地址无效")
    headers = {"X-Project-Id": str(args.project_id)}
    token = os.environ.get("CAMELTV_JWT", "")
    try:
        with httpx.Client(
            base_url=args.control_url.rstrip("/"),
            headers=headers,
            timeout=60,
            trust_env=False,
        ) as client:
            if not token:
                if not args.username:
                    parser.error("请设置 CAMELTV_JWT 或提供 --username")
                password = os.environ.get("CAMELTV_PASSWORD") or getpass.getpass(
                    "平台密码："
                )
                token = request(
                    client,
                    "POST",
                    "/auth/login",
                    json={"username": args.username, "password": password},
                )["access_token"]
            client.headers["Authorization"] = f"Bearer {token}"
            status = request(client, "GET", "/sports-qa/status")
            if not status["enabled"]:
                raise RuntimeError(
                    "当前项目未启用体育 Agent：请配置 SPORTS_QA_PROJECT_IDS"
                )
            if args.mode == "import":
                if not args.suite_file:
                    parser.error("import 需要 --suite-file")
                result = request(
                    client,
                    "POST",
                    "/sports-qa/suites",
                    json=json.loads(args.suite_file.read_text(encoding="utf-8-sig")),
                )
                print(
                    json.dumps(
                        {
                            "suite_id": result["id"],
                            "status": "DRAFT",
                            "checksum": result["checksum"],
                        }
                    )
                )
                return 0
            if args.mode == "watch":
                if not args.session_id:
                    parser.error("watch 需要 --session-id")
                return wait_run(
                    client, args.session_id, args.timeout, args.poll, args.output
                )
            if not args.suite_id:
                parser.error("doctor/run/loop/batch 需要 --suite-id")
            if args.mode == "batch":
                from sports_batch import run_batch

                return run_batch(client, args, request, save_report)
            exit_code = 0
            for iteration in range(args.max_runs if args.mode == "loop" else 1):
                preflight = request(
                    client, "GET", f"/sports-qa/suites/{args.suite_id}/preflight"
                )
                if args.mode == "doctor" or not preflight["ok"]:
                    print(json.dumps(preflight, ensure_ascii=False))
                    return 0 if preflight["ok"] else 2
                result = request(
                    client,
                    "POST",
                    "/sports-qa/sessions",
                    json={
                        "suite_id": args.suite_id,
                        "version_task_id": args.version_task_id,
                        "idempotency_key": args.idempotency_key
                        if args.mode == "run" and args.idempotency_key
                        else str(uuid.uuid4()),
                    },
                )
                code = wait_run(
                    client, result["session_id"], args.timeout, args.poll, args.output
                )
                exit_code = max(exit_code, code)
                if iteration + 1 < args.max_runs and args.mode == "loop":
                    end = time.monotonic() + args.interval
                    while time.monotonic() < end:
                        time.sleep(min(30, end - time.monotonic()))
            return exit_code
    except KeyboardInterrupt:
        print("已停止等待。运行状态仍可在平台查看或取消。", file=sys.stderr)
        return 130
    except (httpx.HTTPError, RuntimeError, OSError, ValueError) as exc:
        # Never print request headers or credential-bearing exception payloads.
        print(
            f"体育 Agent 停止：{type(exc).__name__}: {str(exc)[:300]}", file=sys.stderr
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
