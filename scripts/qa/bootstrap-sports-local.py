"""Prepare an isolated sports worktree instance and a DRAFT Test5 pilot suite.

No Workflow is approved and no sports business test is launched by this command.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "test-platform-v2/backend"
RUNTIME = ROOT / "artifacts/sports-qa/local-runtime.private.json"


def response_budget_policy(policy: dict, maximum: int) -> dict:
    if not 512 * 1024 <= maximum <= 8 * 1024 * 1024:
        raise ValueError("体育响应预算必须在512 KiB至8 MiB之间")
    return {**policy, "max_response_bytes": maximum}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-cidr", action="append", default=[], help="Explicit single-address Test5 network exception")
    parser.add_argument("--response-budget-only", action="store_true", help="Only version the existing local sports response budget")
    parser.add_argument("--max-response-bytes", type=int)
    args = parser.parse_args()
    if args.response_budget_only != (args.max_response_bytes is not None):
        parser.error("response-budget-only与max-response-bytes需要同时提供")
    if args.max_response_bytes is not None:
        response_budget_policy({}, args.max_response_bytes)
    for value in args.test_cidr:
        network = ipaddress.ip_network(value, strict=True)
        if network.num_addresses != 1 or network.network_address.is_loopback or network.network_address.is_link_local:
            parser.error("test-cidr must name one non-loopback, non-link-local test address")
    metadata = json.loads((ROOT / ".ai-worktree.json").read_text(encoding="utf-8-sig"))
    if metadata["branch"] != "feature/sports-qa-agent" or metadata["ports"] != {
        "frontend": 5367,
        "backend": 8367,
    }:
        raise RuntimeError(
            "This bootstrap only supports the isolated sports worktree on ports 5367/8367"
        )
    database = (BACKEND / "data/platform-sports-qa-agent.db").resolve()
    if not database.is_relative_to(ROOT):
        raise RuntimeError("database escaped worktree")
    RUNTIME.parent.mkdir(parents=True, exist_ok=True)
    private = (
        json.loads(RUNTIME.read_text(encoding="utf-8-sig"))
        if RUNTIME.exists()
        else {
            "username": "sports_qa_local",
            "password": secrets.token_urlsafe(24),
            "secret_key": secrets.token_hex(32),
            "project_id": 1,
            "node_id": "sports-local",
        }
    )
    config = {
        "DATABASE_URL": f"sqlite:///{database.as_posix()}",
        "SPORTS_QA_PROJECT_IDS": "1",
        "ENVIRONMENT": "development",
        "ADMIN_USERNAME": private["username"],
        "ADMIN_PASSWORD": private["password"],
        "SECRET_KEY": private["secret_key"],
        "SEED_DEMO_USERS": "false",
        "AUTO_CREATE_TABLES": "false",
        "ALLOWED_ORIGINS": "http://localhost:5367,http://127.0.0.1:5367",
        "WORKER_EXECUTION_ENABLED": "false",
        "AIQE_INPROCESS_EXECUTOR_ENABLED": "false",
        "LANHU_EVIDENCE_WORKER_ENABLED": "false",
        "AIQE_RECONCILER_ENABLED": "true",
        "AIQE_RECONCILER_POLL_SECONDS": "15",
    }
    os.environ.update(config)
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    import app.models  # noqa: F401
    from app.aiqe.security import upsert_target_policy
    from app.aiqe.services.capability_registry import register_manifest
    from app.core.db import Base, SessionLocal, engine
    from app.models.api_asset import ApiEndpoint, ApiService
    from app.models.environment import Environment
    from app.models.project import Project
    from app.models.user import User
    from app.models.version_task import VersionTask
    from app.schemas.sports_qa import SportsSuiteIn
    from app.seed import run_seed
    from app.services.ai_agent_service import register_agent
    from app.services.sports_qa_service import create_suite, list_suites
    from sqlalchemy import select

    if args.response_budget_only:
        from app.aiqe.models.security import TargetPolicyRecord

        with SessionLocal() as db:
            current = db.scalar(select(TargetPolicyRecord).where(
                TargetPolicyRecord.project_id == 1,
                TargetPolicyRecord.environment_id == private.get("environment_id"),
                TargetPolicyRecord.active.is_(True),
            ))
            user = db.scalar(select(User).where(User.username == private["username"]))
            if current is None or user is None or not private.get("environment_id"):
                raise RuntimeError("缺少体育环境现有策略或本机管理员，未创建或放开目标")
            before = dict(current.policy_json)
            updated = response_budget_policy(before, args.max_response_bytes)
            if before.get("max_response_bytes", 512 * 1024) == args.max_response_bytes:
                print(json.dumps({"status": "SPORTS_RESPONSE_BUDGET_UNCHANGED", "policy_version": current.version}))
                return 0
            row = upsert_target_policy(
                db, project_id=1, environment_id=current.environment_id, policy=updated,
                name=current.name, created_by=user.id, base_version=current.version,
            )
            db.commit()
            print(json.dumps({"status": "SPORTS_RESPONSE_BUDGET_UPDATED", "policy_version": row.version,
                              "previous_max_bytes": before.get("max_response_bytes", 512 * 1024),
                              "max_response_bytes": args.max_response_bytes,
                              "changed_fields": ["max_response_bytes"]}))
        return 0

    Base.metadata.create_all(engine)
    run_seed()
    with SessionLocal() as db:
        project = db.get(Project, 1)
        if project is None:
            raise RuntimeError("Local seed did not create a project")
        project.name = "CamelTv 体育 Test5（独立本地验收）"
        user = db.scalar(select(User).where(User.username == private["username"]))
        env = db.scalar(
            select(Environment).where(
                Environment.project_id == 1, Environment.name == "体育 Test5"
            )
        )
        if env is None:
            env = Environment(
                project_id=1,
                name="体育 Test5",
                env_type="test",
                base_url="https://camel-test5.elelive.cn",
            )
            db.add(env)
            db.flush()
        if "node_token" not in private:
            _, private["node_token"] = register_agent(
                db, private["node_id"], 1, ["api", "aiqe:http", "aiqe:playwright"]
            )
        proof = ROOT / "artifacts/sports-qa/controlled-demo-report.json"
        if (
            proof.exists()
            and json.loads(proof.read_text(encoding="utf-8"))["outcome"] == "PASS"
        ):
            register_manifest(
                db,
                node_id=private["node_id"],
                driver_key="playwright",
                capabilities=["aiqe:http", "aiqe:playwright"],
                evidence_ref=f"file://{proof.as_posix()}",
            )
        upsert_target_policy(
            db,
            project_id=1,
            environment_id=env.id,
            created_by=user.id,
            policy={
                "allowed_hosts": [
                    "camel-test5.elelive.cn",
                    "camelive-g3-test5.elelive.cn",
                    "camel-admintest5.elelive.cn",
                ],
                "allowed_ports": [443],
                "allowed_methods": ["GET", "HEAD"],
                "allow_private_cidrs": args.test_cidr,
            },
            name="sports-test5-readonly",
        )
        assets = db.scalar(
            select(ApiService).where(
                ApiService.project_id == 1, ApiService.name == "sports-test5"
            )
        )
        if assets is None:
            assets = ApiService(
                project_id=1, name="sports-test5", display_name="体育 Test5 已核对接口"
            )
            db.add(assets)
            db.flush()
            db.add_all(
                [
                    ApiEndpoint(
                        project_id=1,
                        service_id=assets.id,
                        method="GET",
                        path=path,
                        summary=title,
                        version="test5-observed-20261202",
                        source="confirmed-test5-readonly",
                        response_schema=json.dumps(
                            {
                                "type": "object",
                                "required": ["status"],
                                "properties": {"status": {"type": "integer"}},
                            }
                        ),
                    )
                    for path, title in [
                        ("/account-service/ee/client/general", "客户端基础配置"),
                        ("/camel-service/ee/sports_live/home_match", "首页赛事"),
                    ]
                ]
            )
        task = db.scalar(
            select(VersionTask).where(
                VersionTask.project_id == 1,
                VersionTask.title == "体育 Test5 首批只读冒烟",
            )
        )
        if task is None:
            task = VersionTask(
                project_id=1,
                title="体育 Test5 首批只读冒烟",
                version="test5-20261202",
                environment_id=env.id,
            )
            db.add(task)
            db.flush()

        def assertion(key, kind, expected, **extra):
            return {
                "assertion_key": key,
                "type": kind,
                "expected": expected,
                "oracle_layer": "REQ",
                "oracle_ref": "SPORTS-TEST5-PILOT-20261202-REVIEW",
                "severity": "P0",
                **extra,
            }

        def api_case(key, title, path, status):
            return {
                "case_id": key,
                "title": title,
                "platform": "api",
                "source_ref": "体育接口契约与Test5只读核查，待负责人审核",
                "node": {
                    "driver": "http",
                    "input": {"url": "https://camel-test5.elelive.cn" + path},
                    "assertions": [
                        assertion("http", "http_status", 200),
                        assertion("business", "jsonpath", status, path="$.status"),
                    ],
                },
            }

        def page_case(key, title, platform, url, expected, authenticated=False):
            inputs = {
                "url": url,
                "actions": [
                    {"type": "assert_text", "selector": "body", "expected": expected}
                ],
            }
            if authenticated:
                inputs["sports_storage_state"] = "${SECRET:SPORTS_ADMIN_STATE}"
            return {
                "case_id": key,
                "title": title,
                "platform": platform,
                "source_ref": "体育模块文档与Test5页面，待负责人审核",
                "node": {
                    "driver": "playwright",
                    "input": inputs,
                    "assertions": [assertion("content", "text_contains", expected)],
                },
            }

        data = SportsSuiteIn.model_validate(
            {
                "name": "体育 Test5 首批7项只读冒烟（待审核）",
                "environment_id": env.id,
                "runner_node_id": private["node_id"],
                "origins": [
                    "https://camel-test5.elelive.cn",
                    "https://camelive-g3-test5.elelive.cn",
                    "https://camel-admintest5.elelive.cn",
                ],
                "cases": [
                    api_case(
                        "P01",
                        "客户端配置业务响应",
                        "/account-service/ee/client/general",
                        200,
                    ),
                    api_case(
                        "P02",
                        "指定日期赛事查询",
                        "/camel-service/ee/sports_live/home_match?day=20261202",
                        200,
                    ),
                    api_case(
                        "P03",
                        "错误日期格式被业务校验拒绝",
                        "/camel-service/ee/sports_live/home_match?day=2026-12-02",
                        400,
                    ),
                    page_case(
                        "P04",
                        "首页体育主标题",
                        "web",
                        "https://camelive-g3-test5.elelive.cn/",
                        "Football Today",
                    ),
                    page_case(
                        "P05",
                        "首页资讯入口",
                        "web",
                        "https://camelive-g3-test5.elelive.cn/",
                        "All News",
                    ),
                    page_case(
                        "P06",
                        "后台已登录内容管理入口",
                        "admin",
                        "https://camel-admintest5.elelive.cn/main",
                        "内容管理",
                        True,
                    ),
                    page_case(
                        "P07",
                        "后台已登录体育直播入口",
                        "admin",
                        "https://camel-admintest5.elelive.cn/main",
                        "体育直播",
                        True,
                    ),
                ],
            }
        )
        suites = list_suites(db, 1)
        existing = next((item for item in suites if item["name"] == data.name), None)
        suite = create_suite(db, 1, user.id, data) if existing is None else None
        private.update(
            {
                "suite_id": suite.id if suite else existing["id"],
                "environment_id": env.id,
                "version_task_id": task.id,
                "frontend_url": f"http://127.0.0.1:5367/sports-qa?versionTaskId={task.id}",
            }
        )
        db.commit()
    (BACKEND / ".env").write_text(
        "\n".join(f"{key}={value}" for key, value in config.items()) + "\n",
        encoding="utf-8",
    )
    RUNTIME.write_text(json.dumps(private, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "DRAFT_READY",
                "suite_id": private["suite_id"],
                "frontend_url": private["frontend_url"],
                "credentials_file": str(RUNTIME),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
