"""AIQE 外部节点 Runner（浏览器/设备节点执行，M10-347c）。

用途：在具备 Chromium / Appium / 真机的机器上认领 AIQE ExecutionJob，
执行 playwright/appium/http 节点，并把结果回报给平台（平台会回写 NodeRun 状态）。

用法：
  python scripts/qa/aiqe_local_runner.py \
    --base-url http://127.0.0.1:18000 --project-id 1 \
    --node-id local-device-runner --agent-token <token> [--once] [--interval 3]

令牌获取：管理员登录后调用 POST /api/v1/ai/agents/register（需 apitest:execute），
返回一次性 token（也可用 --username/--password 自动注册，密码建议走环境变量）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import replace as replace_policy
from pathlib import Path

import httpx

REPO_BACKEND = Path(__file__).resolve().parents[2] / "test-platform-v2" / "backend"
if str(REPO_BACKEND) not in sys.path:
    sys.path.insert(0, str(REPO_BACKEND))

CAPABILITIES = [
    "api",
    "aiqe:http",
    "aiqe:playwright",
    "aiqe:appium",
    "aiqe:external_e2e",
]
VAR_RE = re.compile(r"\$\{([^{}]+)\}")


def _legacy_sports_sources():
    return {
        "auth": REPO_BACKEND / "app/services/sports_qa_auth.py",
        "business": REPO_BACKEND / "app/services/sports_qa_business.py",
        "comparison": REPO_BACKEND / "app/services/sports_qa_comparison.py",
        "completion": REPO_BACKEND / "app/services/sports_qa_completion.py",
        "public_read": REPO_BACKEND / "app/services/sports_qa_public.py",
        "context_read": REPO_BACKEND / "app/services/sports_qa_context.py",
        "navigation": REPO_BACKEND / "app/services/sports_qa_navigation.py",
        "entity_pages": REPO_BACKEND / "app/services/sports_qa_entity_pages.py",
        "read_queries": REPO_BACKEND / "app/services/sports_qa_queries.py",
        "recovery": REPO_BACKEND / "app/services/sports_qa_recovery.py",
        "service": REPO_BACKEND / "app/services/sports_qa_service.py",
        "schedule": REPO_BACKEND / "app/services/sports_qa_schedule.py",
        "match_selection": REPO_BACKEND / "app/services/sports_qa_match_selection.py",
    }


def _runtime_fingerprints():
    sources = {
        "runner": Path(__file__),
        "driver": REPO_BACKEND / "app/aiqe/drivers/playwright_driver.py",
        "executor": REPO_BACKEND / "app/aiqe/services/node_executor.py",
        "control": REPO_BACKEND / "app/aiqe/services/execution_service.py",
        "evidence": REPO_BACKEND / "app/services/sports_qa_evidence.py",
        "policy": REPO_BACKEND / "app/aiqe/security/target_policy.py",
    }
    # Standard AIQE nodes no longer ship the pre-Project-Pack sports runtime.
    sources.update({k: v for k, v in _legacy_sports_sources().items() if v.is_file()})
    return {
        f"{name}_sha256": hashlib.sha256(path.read_bytes()).hexdigest()
        for name, path in sources.items()
    }


_LOADED_RUNTIME = _runtime_fingerprints()
_LEGACY_SPORTS_READY = all(f"{k}_sha256" in _LOADED_RUNTIME for k in _legacy_sports_sources())


def _runtime_changed():
    try:
        return _runtime_fingerprints() != _LOADED_RUNTIME
    except OSError:
        return True


def _secret_value(key: str) -> str | None:
    raw = os.environ.get("AIQE_SECRETS_JSON")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and key in parsed:
                return str(parsed[key])
        except (TypeError, ValueError):
            pass
    return os.environ.get(f"AIQE_SECRET_{key}") or os.environ.get(
        f"AIQE_SECRET_{key.upper()}"
    )


def resolve_input(payload: dict, value=None):
    """在 Runner 本地解析变量；secret 只在 Runner 内存中，不回报给平台。"""
    node_outputs = payload.get("node_outputs") or {}
    fixtures = payload.get("fixtures") or {}
    environ = os.environ
    current = payload.get("input") if value is None else value

    def resolve_ref(ref: str):
        if ref.startswith("nodes."):
            parts = ref.split(".")
            if len(parts) < 4 or parts[2] != "outputs":
                raise ValueError(f"非法节点变量: {ref}")
            outputs = node_outputs.get(parts[1]) or {}
            if parts[3] not in outputs:
                raise ValueError(f"节点输出不存在: {ref}")
            return outputs[parts[3]]
        if ref.startswith("secrets."):
            key = ref.split(".", 1)[1]
            secret = _secret_value(key)
            if secret is None:
                raise ValueError(f"secret 未注入: {key}")
            return secret
        if ref.upper().startswith("SECRET:"):
            key = ref.split(":", 1)[1]
            secret = _secret_value(key)
            if secret is None:
                raise ValueError(f"secret 未注入: {key}")
            return secret
        if ref.upper().startswith("FIXTURE:"):
            key = ref.split(":", 1)[1]
            if key not in fixtures:
                raise ValueError(f"fixture 不存在: {key}")
            return fixtures[key]
        if ref.upper().startswith("ENV:"):
            key = ref.split(":", 1)[1]
            if key not in environ:
                raise ValueError(f"环境变量不存在: {key}")
            return environ[key]
        raise ValueError(f"未知变量: {ref}")

    if isinstance(current, dict):
        return {key: resolve_input(payload, item) for key, item in current.items()}
    if isinstance(current, list):
        return [resolve_input(payload, item) for item in current]
    if not isinstance(current, str):
        return current
    match = VAR_RE.fullmatch(current)
    if match:
        return resolve_ref(match.group(1))

    def replace(part: re.Match[str]):
        resolved = resolve_ref(part.group(1))
        return resolved if isinstance(resolved, str) else str(resolved)

    return VAR_RE.sub(replace, current)


def _login(client: httpx.Client, username: str, password: str) -> str:
    resp = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    resp.raise_for_status()
    return resp.json()["data"]["access_token"]


def _register_node(
    client: httpx.Client, token: str, project_id: int, node_id: str
) -> str:
    resp = client.post(
        "/api/v1/ai/agents/register",
        headers={"Authorization": f"Bearer {token}", "X-Project-Id": str(project_id)},
        json={"agent_id": node_id, "capabilities": CAPABILITIES},
    )
    resp.raise_for_status()
    return resp.json()["data"]["token"]


def _capability_heartbeat(
    client: httpx.Client, headers: dict[str, str], node_id: str
) -> dict:
    """刷新节点能力心跳；manifest 缺失/令牌失效时只记录，不退出 Runner。"""
    try:
        resp = client.post(f"/api/v1/aiqe/nodes/{node_id}/heartbeat", headers=headers)
    except Exception as exc:
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    if resp.status_code == 404:
        return {
            "status": "manifest_missing",
            "hint": "运维需先执行 capability_registry.register_manifest + mark_verified",
        }
    if resp.status_code == 401:
        return {"status": "unauthorized", "hint": "节点令牌无效或已撤销"}
    if resp.status_code == 409:
        return {"status": "conflict", "detail": resp.text[:300]}
    if resp.status_code >= 400:
        return {
            "status": "http_error",
            "code": resp.status_code,
            "detail": resp.text[:300],
        }
    return dict(resp.json().get("data") or {})


def _claim(client: httpx.Client, headers: dict[str, str], node_id: str) -> dict | None:
    resp = client.post(
        "/api/v1/execution-jobs/claim", headers=headers, json={"node_id": node_id}
    )
    resp.raise_for_status()
    return resp.json().get("data")


def _payload(
    client: httpx.Client, headers: dict[str, str], node_id: str, job_id: int
) -> dict:
    resp = client.get(
        f"/api/v1/execution-jobs/{job_id}/payload",
        headers=headers,
        params={"node_id": node_id},
    )
    if resp.status_code == 409:
        # V16-001：服务端策略未授权时不会下发可执行载荷；Runner 只能上报 BLOCKED。
        detail = (resp.json() or {}).get("detail") or {}
        return {
            "_blocked": True,
            "code": str(detail.get("code") or "TARGET_POLICY_DENIED"),
            "target_policy": detail.get("policy"),
        }
    resp.raise_for_status()
    return resp.json()["data"]["payload"]


def _policy_from_payload(payload: dict):
    """Runner 侧策略强制：没有服务端策略或非 ALLOW 时禁止执行任何节点。"""
    from app.aiqe.security.target_policy import PolicyDecision, TargetPolicy

    raw = payload.get("target_policy")
    if not isinstance(raw, dict):
        return None
    policy = TargetPolicy.from_snapshot(raw)
    if policy.decision is not PolicyDecision.ALLOW:
        return policy
    if payload.get("sports_qa"):
        # The legacy snapshot loader omits resource limits. Sports execution
        # must retain the server's budget, including values below the default.
        policy = replace_policy(policy, **{
            key: int(raw.get(key, getattr(policy, key)))
            for key in ("max_request_bytes", "max_response_bytes", "connect_timeout_ms", "read_timeout_ms")
        })
    return policy


def _report(
    client: httpx.Client,
    headers: dict[str, str],
    node_id: str,
    job_id: int,
    *,
    ok: bool,
    result: dict,
    error: str,
    fencing_token: int | None = None,
) -> None:
    resp = client.post(
        f"/api/v1/execution-jobs/{job_id}/report",
        headers=headers,
        json={
            "node_id": node_id,
            "status": "completed" if ok else "failed",
            "summary": "aiqe local runner",
            "result": result,
            "error_message": error,
            # V16-005：写结果必须携带 claim 时的 attempt 作为 fencing token。
            "fencing_token": fencing_token,
        },
    )
    resp.raise_for_status()


def _upload_evidence(
    client: httpx.Client,
    headers: dict[str, str],
    node_id: str,
    job_id: int,
    execution,
    fencing_token: int | None = None,
) -> bool:
    files = []
    for item in getattr(execution, "evidence", []) or []:
        if item.content:
            files.append(("files", (item.name, item.content, item.mime_type)))
    if not files:
        return False
    resp = client.post(
        f"/api/v1/execution-jobs/{job_id}/evidence",
        headers=headers,
        params={
            "node_id": node_id,
            **({"fencing_token": fencing_token} if fencing_token else {}),
        },
        files=files,
    )
    resp.raise_for_status()
    return True


def run_once(
    client: httpx.Client,
    headers: dict[str, str],
    node_id: str,
    *,
    upload_evidence: bool = True,
) -> dict:
    from types import SimpleNamespace

    from app.aiqe.services import node_executor

    job = _claim(client, headers, node_id)
    if not job:
        return {"claimed": False}
    job_id = int(job["id"])
    fencing_token = int(job.get("attempt") or 0) or None
    payload = _payload(client, headers, node_id, job_id)
    policy = _policy_from_payload(payload)
    try:
        resolved_input = {} if payload.get("_blocked") else resolve_input(payload)
        resolve_error = ""
    except Exception as exc:
        resolved_input = {}
        resolve_error = f"{type(exc).__name__}: {exc}"
    node = SimpleNamespace(
        driver_key=str(payload.get("driver") or "http"),
        input_ref=dict(payload.get("input") or {}),
        node_key=payload.get("node_key"),
    )
    if payload.get("_blocked"):
        execution = node_executor.NodeExecution(
            status="BLOCKED",
            error_class=str(payload.get("code") or "TARGET_POLICY_DENIED"),
            detail={"reason": "服务端 TargetPolicy 未授权，Runner 拒绝执行"},
            data={"blocked": True},
        )
    elif policy is None:
        execution = node_executor.NodeExecution(
            status="BLOCKED",
            error_class="TARGET_POLICY_MISSING_BINDING",
            detail={"reason": "服务端未下发 TargetPolicy 快照"},
            data={"blocked": True},
        )
    elif resolve_error:
        execution = node_executor.NodeExecution(
            status="BLOCKED",
            error_class="VARIABLE_NOT_FOUND",
            detail={"reason": resolve_error},
            data={"error": resolve_error},
        )
    elif payload.get("sports_qa") and not _LEGACY_SPORTS_READY:
        execution = node_executor.NodeExecution(
            status="BLOCKED",
            error_class="LEGACY_SPORTS_RUNTIME_MISSING",
            detail={"error_message": "当前节点未安装完整的旧版体育执行模块，请用 QA Agent 项目包执行。"},
            data={"blocked": True},
        )
    elif payload.get("sports_qa") and _runtime_changed():
        execution = node_executor.NodeExecution(
            status="BLOCKED",
            error_class="RUNNER_CODE_CHANGED",
            detail={
                "error_message": "节点源码自启动后已变化；请重启体育专用节点，避免手动与Agent运行使用不同版本。"
            },
            data={"blocked": True},
        )
    elif payload.get("sports_qa") and resolved_input.get("_sports_blocked_reason"):
        execution = node_executor.NodeExecution(
            status="BLOCKED",
            error_class="BASELINE_PRECONDITION_MISSING",
            detail={"error_message": resolved_input["_sports_blocked_reason"]},
            data={"blocked": True},
        )
    else:
        admin_lease = None
        admin_proof = {}
        admin_client = None
        try:
            if payload.get("sports_qa"):
                resolved_input["_sports_readonly"] = True
                from app.services.sports_qa_auth import admin_session

                candidate_lease = admin_session(resolved_input, policy)
                resolved_input, admin_client, admin_proof = candidate_lease.__enter__()
                admin_lease = candidate_lease

            def execute_current_node():
                if payload.get("sports_qa") and resolved_input.get(
                    "sports_business_check"
                ):
                    from app.services.sports_qa_business import execute_business_check

                    return execute_business_check(resolved_input, policy, admin_client)
                return node_executor.execute_node(
                    node, policy_context=policy, input_override=resolved_input
                )

            if payload.get("sports_qa") and resolved_input.get("live_guard"):
                from app.services.sports_qa_comparison import execute_live_page

                execution = execute_live_page(
                    execute_current_node, resolved_input["live_guard"], policy
                )
            else:
                execution = execute_current_node()
            if payload.get("sports_qa") and resolved_input.get("sports_comparison"):
                from app.services.sports_qa_comparison import compare_page_with_api

                execution = compare_page_with_api(
                    execution, resolved_input["sports_comparison"], policy, resolved_input.get("sync_observation")
                )
            if payload.get("sports_qa") and resolved_input.get("read_followup"):
                from app.services.sports_qa_comparison import followup_news

                execution = followup_news(
                    execution, resolved_input["read_followup"], policy
                )
            if payload.get("sports_qa") and resolved_input.get("select_entity"):
                from app.services.sports_qa_comparison import select_api_entity

                execution = select_api_entity(
                    execution, resolved_input["select_entity"]
                )
        except Exception as exc:
            auth_failure = False
            if payload.get("sports_qa") and _LEGACY_SPORTS_READY and not isinstance(exc, ImportError):
                from app.services.sports_qa_auth import SportsAuthError

                auth_failure = isinstance(exc, SportsAuthError)
            execution = node_executor.NodeExecution(
                status="BLOCKED" if auth_failure else "ERROR",
                error_class=str(exc).split(":", 1)[0]
                if auth_failure
                else "AUTOMATION/WORKER_FAILURE",
                detail={"error_message": str(exc)}
                if auth_failure
                else {"error": f"{type(exc).__name__}: {exc}"},
                data={"worker_failure": True},
            )
        finally:
            if admin_lease is not None:
                try:
                    admin_lease.__exit__(None, None, None)
                except Exception as exc:
                    execution.status, execution.error_class = (
                        "BLOCKED",
                        "AUTH_LOGOUT_UNVERIFIED",
                    )
                    execution.detail["error_message"] = str(exc)
                execution.detail["admin_session_cleanup"] = admin_proof
                if admin_proof.get("required"):
                    from app.aiqe.schemas.contracts import EvidenceFile

                    execution.evidence.append(
                        EvidenceFile(
                            name="admin-session-lifecycle.json",
                            artifact_type="log",
                            mime_type="application/json",
                            content=json.dumps(admin_proof).encode(),
                        )
                    )
    if payload.get("sports_qa"):
        execution.detail["runtime_provenance"] = {
            **_LOADED_RUNTIME,
            "auth_fixture": "managed-test5"
            if os.environ.get("SPORTS_QA_ADMIN_PROFILE")
            else "static-state",
        }
        from app.services.sports_qa_evidence import redact_runner_execution

        execution = redact_runner_execution(execution, resolved_input)
    ok = execution.status == "PASSED"
    result = {
        "status": execution.status,
        "driver_status": (
            "SUCCEEDED"
            if execution.status == "PASSED"
            else "BLOCKED"
            if execution.status == "BLOCKED"
            else "ERROR"
            if execution.status == "ERROR"
            else "FAILED"
        ),
        "error_class": execution.error_class,
        "detail": execution.detail,
        "data": execution.data,
    }
    evidence_uploaded = False
    if upload_evidence:
        try:
            evidence_uploaded = _upload_evidence(
                client, headers, node_id, job_id, execution, fencing_token=fencing_token
            )
        except Exception as exc:
            result["evidence_upload_error"] = f"{type(exc).__name__}: {exc}"
            if payload.get("sports_qa"):
                response = getattr(exc, "response", None)
                result["detail"]["evidence_upload_error"] = (
                    f"HTTP {response.status_code}: {response.text[:400]}" if response is not None else str(exc)[:400]
                )
    _report(
        client,
        headers,
        node_id,
        job_id,
        ok=ok,
        result=result,
        error=execution.error_class,
        fencing_token=fencing_token,
    )
    return {
        "claimed": True,
        "job_id": job_id,
        "driver": node.driver_key,
        "node_status": execution.status,
        "error_class": execution.error_class,
        "evidence_uploaded": evidence_uploaded,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:18000")
    parser.add_argument("--project-id", type=int, required=True)
    parser.add_argument("--node-id", default="local-device-runner")
    parser.add_argument(
        "--agent-token", default=os.environ.get("CAMELTV_NODE_TOKEN", "")
    )
    parser.add_argument("--username", default="")
    parser.add_argument("--password", default=os.environ.get("CAMELTV_PASSWORD", ""))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=3.0)
    parser.add_argument("--max-iterations", type=int, default=0)
    parser.add_argument("--no-evidence", action="store_true")
    parser.add_argument(
        "--capability-heartbeat-interval",
        type=float,
        default=15.0,
        help="节点能力心跳间隔（秒，应小于平台 30s TTL）",
    )
    args = parser.parse_args()

    with httpx.Client(
        base_url=args.base_url.rstrip("/"), timeout=120, trust_env=False
    ) as client:
        token = args.agent_token
        if not token:
            if not args.username or not args.password:
                print(
                    json.dumps(
                        {"error": "需要 --agent-token 或 --username/--password"},
                        ensure_ascii=False,
                    )
                )
                return 2
            login_token = _login(client, args.username, args.password)
            token = _register_node(client, login_token, args.project_id, args.node_id)
        headers = {
            "X-AI-Agent-Token": token,
            "X-Project-Id": str(args.project_id),
        }
        print(
            json.dumps({"node_id": args.node_id, "base_url": args.base_url}), flush=True
        )
        heartbeat_interval = max(1.0, float(args.capability_heartbeat_interval))
        last_heartbeat = 0.0
        iterations = 0
        while True:
            now = time.monotonic()
            if now - last_heartbeat >= heartbeat_interval:
                heartbeat = _capability_heartbeat(client, headers, args.node_id)
                print(
                    json.dumps({"capability_heartbeat": heartbeat}, ensure_ascii=False),
                    flush=True,
                )
                last_heartbeat = now
            try:
                report = run_once(
                    client, headers, args.node_id, upload_evidence=not args.no_evidence
                )
            except Exception as exc:
                report = {"error": f"{type(exc).__name__}: {exc}"}
            print(json.dumps(report, ensure_ascii=False, default=str), flush=True)
            iterations += 1
            if args.once or (args.max_iterations and iterations >= args.max_iterations):
                break
            time.sleep(max(0.5, args.interval))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
