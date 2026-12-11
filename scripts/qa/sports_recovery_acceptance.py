"""Bounded fault-injection acceptance on this worktree's approved read-only suite.

Stops only its owned worker during an unauthenticated web node. Never kills the
API/frontend or interrupts an admin/user session. All injected runs are retained.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
from sports_agent import request, save_report
from sports_batch import checkpoint, journal_lock

ROOT = Path(__file__).resolve().parents[2]
TERMINAL = {
    "PASSED",
    "SUCCEEDED",
    "COMPLETED",
    "FAILED",
    "ERROR",
    "BLOCKED",
    "SKIPPED",
    "CANCELED",
}


def running_jobs(run_id):
    database = ROOT / "test-platform-v2/backend/data/platform-sports-qa-agent.db"
    # RUNNING nodes can be queued; the claimed job identifies the actual worker step.
    with sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        return [
            dict(row)
            for row in db.execute(
                "SELECT id,node_run_id,node_id,attempt,lease_expires_at FROM execution_jobs "
                "WHERE project_id=1 AND run_id=? AND status='running'",
                (run_id,),
            )
        ]


def nodes(client, run_id):
    result = request(client, "GET", f"/aiqe/runs/{run_id}/nodes")
    return [
        {
            "node": {
                key: item["node"].get(key)
                for key in ("id", "node_key", "status", "attempt_count", "error_class")
            },
            "attempts": [
                {
                    key: attempt.get(key)
                    for key in ("id", "attempt_no", "status", "error")
                }
                for attempt in item["attempts"]
            ],
        }
        for item in result["nodes"]
    ]


def worker(action):
    if action not in {"start-worker", "stop-worker", "worker-status"}:
        raise ValueError("不支持的Worker操作")
    shell = (
        Path.home()
        / ".cache/codex-runtimes/codex-primary-runtime/dependencies/native/powershell/pwsh.exe"
    )
    if not shell.is_file():
        raise RuntimeError("未找到当前工作环境的PowerShell7，不改动系统执行策略")
    log_path = (
        ROOT / "artifacts/sports-qa" / f"worker-control-{action}-{time.time_ns()}.log"
    )
    with log_path.open("w", encoding="utf-8") as log:
        result = subprocess.run(
            [
                str(shell),
                "-NoProfile",
                "-Command",
                "& './scripts/qa/start-sports-local.ps1' -Action " + action,
            ],
            cwd=ROOT,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
    if result.returncode:
        raise RuntimeError(
            "体育Worker操作失败：" + action + f"（退出码{result.returncode}）"
        )
    return log_path.read_text(encoding="utf-8", errors="replace").strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite-id", required=True)
    parser.add_argument(
        "--mode", choices=["interrupt", "cancel-running"], required=True
    )
    parser.add_argument("--rounds", type=int, default=2, choices=[1, 2])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "artifacts/sports-qa"):
        parser.error("output必须位于体育工作区的artifacts/sports-qa")
    branch = subprocess.check_output(
        ["git", "branch", "--show-current"], cwd=ROOT, text=True
    ).strip()
    if branch != "feature/sports-qa-agent":
        parser.error("仅支持体育分支")
    private = json.loads(
        (ROOT / "artifacts/sports-qa/local-runtime.private.json").read_text(
            encoding="utf-8-sig"
        )
    )
    if private["project_id"] != 1:
        parser.error("本机体育项目不匹配")
    output.mkdir(parents=True, exist_ok=True)
    with (
        journal_lock(output / "state.json"),
        httpx.Client(
            base_url="http://127.0.0.1:8367",
            headers={"X-Project-Id": "1"},
            timeout=60,
            trust_env=False,
        ) as client,
    ):
        token = request(
            client,
            "POST",
            "/auth/login",
            json={"username": private["username"], "password": private["password"]},
        )["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        state_path = output / "state.json"
        state = (
            json.loads(state_path.read_text(encoding="utf-8"))
            if state_path.exists()
            else {
                "mode": args.mode,
                "suite_id": args.suite_id,
                "planned_rounds": args.rounds,
                "rounds": [],
            }
        )
        if (state["mode"], state["suite_id"], state["planned_rounds"]) != (
            args.mode,
            args.suite_id,
            args.rounds,
        ):
            parser.error("恢复参数与既有故障注入记录不符")
        for index in range(args.rounds):
            if len(state["rounds"]) <= index:
                state["rounds"].append(
                    {
                        "stage": "LAUNCHING",
                        "request": {
                            "suite_id": args.suite_id,
                            "version_task_id": 1,
                            "idempotency_key": "sports-fault-" + str(uuid.uuid4()),
                            "build_ref": "FAULT-INJECTION:" + args.mode,
                        },
                    }
                )
                checkpoint(state_path, state)
            item = state["rounds"][index]
            if item["stage"] == "COMPLETED":
                continue
            if not item.get("session_id"):
                active_runs = [
                    r
                    for r in request(client, "GET", "/sports-qa/sessions")
                    if r["status"] in {"RUNNING", "QUEUED", "PENDING"}
                ]
                if active_runs:
                    raise RuntimeError("先等待其他体育运行结束，不能中断另一轮任务")
                preflight = request(
                    client, "GET", f"/sports-qa/suites/{args.suite_id}/preflight"
                )
                if not preflight["ok"]:
                    raise RuntimeError("故障注入套件预检未通过")
                launch = request(
                    client, "POST", "/sports-qa/sessions", json=item["request"]
                )
                duplicate = request(
                    client, "POST", "/sports-qa/sessions", json=item["request"]
                )
                item.update(
                    session_id=launch["session_id"],
                    run_id=launch["run_id"],
                    duplicate_launch_same_session=duplicate["session_id"]
                    == launch["session_id"],
                    stage="WAITING_TARGET",
                )
                checkpoint(state_path, state)
            if item["stage"] == "WAITING_TARGET":
                deadline = time.monotonic() + 240
                while True:
                    snapshot = nodes(client, item["run_id"])
                    jobs = running_jobs(item["run_id"])
                    active_ids = {job["node_run_id"] for job in jobs}
                    active = [n for n in snapshot if n["node"]["id"] in active_ids]
                    safe = [
                        n for n in active if n["node"]["node_key"] == "S09"
                    ]
                    if safe and len(active) == 1:
                        item.update(
                            before=snapshot,
                            target=safe[0]["node"]["node_key"],
                            claimed_jobs=jobs,
                        )
                        checkpoint(state_path, state)
                        if args.mode == "interrupt":
                            item["worker_stop"] = worker("stop-worker")
                            item["stage"] = "WORKER_STOPPED"
                            checkpoint(state_path, state)
                            try:
                                item["after_stop"] = nodes(client, item["run_id"])
                            finally:
                                item["worker_start"] = worker("start-worker")
                        else:
                            request(
                                client,
                                "POST",
                                f"/sports-qa/sessions/{item['session_id']}/cancel",
                            )
                            request(
                                client,
                                "POST",
                                f"/sports-qa/sessions/{item['session_id']}/cancel",
                            )
                        item["stage"] = "OBSERVING"
                        checkpoint(state_path, state)
                        break
                    if time.monotonic() >= deadline or all(
                        n["node"]["status"] in TERMINAL for n in snapshot
                    ):
                        raise RuntimeError(
                            "未取得可安全中断的未登录Web节点；未停止持有账号的节点"
                        )
                    time.sleep(0.15)
            if item["stage"] == "WORKER_STOPPED":
                status = json.loads(worker("worker-status"))
                item["worker_start"] = (
                    "Observed existing owned worker after supervisor recovery"
                    if status["exists"]
                    else worker("start-worker")
                )
                item["stage"] = "OBSERVING"
                checkpoint(state_path, state)
            deadline = time.monotonic() + 900
            while True:
                report = request(
                    client, "GET", f"/sports-qa/sessions/{item['session_id']}"
                )
                if report["terminal"]:
                    break
                if time.monotonic() >= deadline:
                    raise RuntimeError("故障注入运行仍未结束；已保留原任务，不额外派发")
                time.sleep(2)
            after = nodes(client, item["run_id"])
            target = next(n for n in after if n["node"]["node_key"] == item["target"])
            no_running = all(n["node"]["status"] in TERMINAL for n in after)
            # Old attempts must also terminate; a passing replacement cannot hide a stuck attempt.
            attempts_terminal = all(
                a["status"] in TERMINAL for n in after for a in n["attempts"]
            )
            verified = (
                item["duplicate_launch_same_session"]
                and no_running
                and attempts_terminal
            )
            resource_errors = [
                case["case_id"]
                for case in report["cases"]
                if (
                    (
                        (
                            case.get("diagnostic", {}).get("admin_session_cleanup")
                            or {}
                        ).get("required")
                        and not (case["diagnostic"]["admin_session_cleanup"]).get(
                            "logout_verified"
                        )
                    )
                    or (
                        case.get("diagnostic", {}).get("user_session_cleanup")
                        is not None
                        and not case["diagnostic"]["user_session_cleanup"].get(
                            "verified"
                        )
                    )
                )
            ]
            verified = verified and not resource_errors
            if args.mode == "interrupt":
                verified = (
                    verified
                    and target["node"]["attempt_count"] >= 2
                    and target["node"]["status"] in {"PASSED", "SUCCEEDED"}
                )
            else:
                verified = (
                    verified
                    and report["status"] == "CANCELED"
                    and report["outcome"] != "PASS"
                )
            save_report(report, output)
            item.update(
                stage="COMPLETED",
                after=after,
                report=report,
                verified=bool(verified),
                resource_errors=resource_errors,
                note="故障注入结果与正常业务冒烟分开；中断轮不冒充首次通过",
            )
            checkpoint(state_path, state)
            print(
                json.dumps(
                    {
                        "round": index + 1,
                        "mode": args.mode,
                        "session_id": item["session_id"],
                        "verified": bool(verified),
                        "status": report["status"],
                        "outcome": report["outcome"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        return 0 if all(item["verified"] for item in state["rounds"]) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (httpx.HTTPError, RuntimeError, OSError) as exc:
        print("恢复验收停止：" + type(exc).__name__, file=sys.stderr)
        raise SystemExit(2) from None
