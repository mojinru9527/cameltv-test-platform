"""Comprehensive V4.5 ReAct Agent & Requirement-Driven Testing Unit Suite.

Covers all V4.5 capabilities and V4 gap closures:
1. search_knowledge_and_requirements (pack knowledge/*.md + RequirementDocument + RAG hook)
2. browser_execute_flow (multi-step click/fill/press/wait_ms) + cross_check_datasets + crystallize_to_suite
3. call_authenticated_api guardrails (denied path block, L1 write requires teardown_path, guaranteed finally teardown)
4. Two-stage Requirement Planner (plan_requirement_tests: AI mode + deterministic fallback)
5. service.launch_agent_task triggers DingTalk/Webhook notify_run_result + service.crystallize_agent_run promotes suite
6. CamelTv sports-channels-and-basketball.yaml schema validation + local-mock-only suite tagging
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.project import Project
from app.models.requirement import RequirementDocument
from app.models.user import User
from app.qa_agent import react_agent, service
from app.qa_agent.pack_loader import discover_packs, parse_suite_yaml
from app.services import ai_client

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKS_ROOT = REPO_ROOT / "packs"
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00"
    b"\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture()
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'qa_agent_v45.db'}", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    try:
        db.add_all(
            [
                User(id=1, username="qa_lead", password="x", nickname="QA Lead"),
                Project(id=1, name="CamelTv Sports", code="cameltv"),
            ]
        )
        db.commit()
        yield db
    finally:
        db.close()
        engine.dispose()


def _mock_client_factory(handler):
    transport = httpx.MockTransport(handler)
    return lambda timeout=20: httpx.Client(transport=transport, timeout=timeout)


def test_search_knowledge_and_requirements(db_session):
    packs = discover_packs(PACKS_ROOT)
    pack = packs["cameltv-sports"]
    req = RequirementDocument(
        project_id=1,
        creator_id=1,
        title="篮球首页与录像回放新需求",
        file_type="md",
        content="篮球频道使用 /basketball-service/ee/sports_live/home_match 返回 living_group 和 hot_group。",
    )
    db_session.add(req)
    db_session.commit()

    res = react_agent.search_knowledge_and_requirements(
        db_session,
        1,
        pack,
        query="basketball 篮球",
        top_k=5,
    )
    assert len(res["requirement_hits"]) >= 1
    assert any("篮球" in h["title"] for h in res["requirement_hits"])
    assert len(res["pack_knowledge_hits"]) >= 1


def test_react_browser_flow_crosscheck_and_crystallize(db_session, tmp_path, monkeypatch):
    def _http_handler(req: httpx.Request) -> httpx.Response:
        if "home_match" in req.url.path:
            return httpx.Response(
                200,
                json={
                    "status": 200,
                    "data": {
                        "living_group": [
                            {
                                "competition": {"id": "comp-1", "name": "NBA"},
                                "match": [{"id": "m-100", "home_team": {"id": "t-1", "name": "Lakers"}}],
                            }
                        ]
                    },
                },
            )
        if "list_competition" in req.url.path:
            return httpx.Response(200, json={"status": 200, "data": {"hotRecords": [{"id": "comp-1", "name": "NBA"}]}})
        return httpx.Response(200, json={"code": 0, "data": {}})

    visited_calls: list[dict[str, Any]] = []

    def _fake_browser(url, *, viewport=None, actions=None, timeout_seconds=25, **kw):
        visited_calls.append({"url": url, "viewport": viewport, "actions": actions or []})
        return {
            "status_code": 200,
            "title": "CamelTv Basketball",
            "body_text": "NBA Lakers Live",
            "console_errors": [],
            "http_errors": [],
            "failed_images": [],
            "iframes": [],
            "popups": [],
            "action_log": [f"executed:{len(actions or [])}"],
            "screenshot_png": TINY_PNG,
        }

    turns = iter(
        [
            {
                "thought": "先检索篮球知识与需求",
                "action": "search_knowledge_and_requirements",
                "args": {"query": "basketball"},
            },
            {
                "thought": "调用篮球首页接口",
                "action": "call_readonly_api",
                "args": {"save_as": "bask_home", "method": "GET", "path": "/basketball-service/ee/sports_live/home_match"},
            },
            {
                "thought": "调用热门联赛接口",
                "action": "call_readonly_api",
                "args": {"save_as": "hot_comp", "method": "GET", "path": "/basketball-service/ee/sports_live/list_competition"},
            },
            {
                "thought": "交叉核对进行中篮球赛是否命中热门联赛",
                "action": "cross_check_datasets",
                "args": {
                    "left_key": "bask_home",
                    "left_path": "data.living_group",
                    "right_key": "hot_comp",
                    "right_path": "data",
                    "label": "bask_home × hot_comp",
                },
            },
            {
                "thought": "执行用户端篮球页交互流",
                "action": "browser_execute_flow",
                "args": {
                    "start_url_or_path": "/basketball",
                    "viewport": "desktop",
                    "actions": [{"type": "wait_ms", "ms": 200}, {"type": "click", "selector": "a[href='/tips']"}],
                },
            },
            {
                "thought": "将验证通过的链路固化为回归套件",
                "action": "crystallize_to_suite",
                "args": {
                    "suite_id": "gen-bask-v45",
                    "name": "AI 固化篮球核验回归",
                    "description": "由 V4.5 ReAct 自动固化",
                },
            },
            {
                "thought": "全部核验通过，输出结论",
                "action": "finish",
                "args": {
                    "outcome": "PASS",
                    "summary": "篮球首页 1 场进行中赛事命中热门联赛 NBA，页面交互零报错",
                    "answer_markdown": "## 核验结论\n- NBA 进行中赛事正常命中\n- `/basketball` 交互流 PASS",
                    "findings": [],
                    "learned_facts": [],
                },
            },
        ]
    )

    monkeypatch.setattr(
        ai_client,
        "chat_completions_full",
        lambda *a, **kw: {"content": json.dumps(next(turns), ensure_ascii=False), "model_name": "deepseek-v4-flash"},
    )

    notified: list[dict[str, Any]] = []
    monkeypatch.setattr(
        service,
        "notify_run_result",
        lambda cfg, *, pack_name, run, **kw: notified.append({"pack_name": pack_name, "outcome": run["outcome"]}) or {"sent": True, "channel": "dingtalk_app"},
    )

    run = service.launch_agent_task(
        db_session,
        project_id=1,
        user_id=1,
        pack_slug="cameltv-sports",
        instruction="核验篮球首页进行中比赛及热门联赛并检查页面交互",
        async_mode=False,
        artifacts_root=tmp_path / "artifacts",
        packs_root=PACKS_ROOT,
        http_client_factory=_mock_client_factory(_http_handler),
        browser_visitor=_fake_browser,
    )
    db_session.commit()

    assert run["outcome"] == "PASS"
    assert len(visited_calls) == 1
    assert len(visited_calls[0]["actions"]) == 2
    assert len(notified) == 1
    assert notified[0]["outcome"] == "PASS"
    assert run["summary"]["notification"]["sent"] is True
    assert "suite_id: gen-bask-v45" in run["summary"].get("crystallized_yaml", "")

    # Verify service.crystallize_agent_run persists & promotes to pack
    cryst = service.crystallize_agent_run(
        db_session,
        project_id=1,
        user_id=1,
        run_id=run["id"],
        promote_to_pack=True,
        packs_root=PACKS_ROOT,
    )
    db_session.commit()
    assert cryst["suite_id"] == "gen-bask-v45"
    assert cryst["promoted"] is True
    assert cryst["step_count"] >= 3
    parsed = parse_suite_yaml(cryst["yaml"])
    assert len(parsed.steps) == cryst["step_count"]


def test_call_authenticated_api_guardrails_and_teardown(db_session, tmp_path, monkeypatch):
    called_paths: list[str] = []

    def _http_handler(req: httpx.Request) -> httpx.Response:
        called_paths.append(f"{req.method} {req.url.path}")
        if "login" in req.url.path:
            return httpx.Response(200, json={"code": 0, "data": {"userId": "u-99", "token": "tok-secret-123456"}})
        return httpx.Response(200, json={"code": 0, "data": {"ok": True}})

    monkeypatch.setenv("TEST5_USER_COUNTRY_CODE", "86")
    monkeypatch.setenv("TEST5_USER_MOBILE", "13800138000")
    monkeypatch.setenv("TEST5_USER_PASSWORD", "testpass123")

    turns = iter(
        [
            # 1. Denied payment path -> must be blocked
            {
                "thought": "尝试调用禁止的支付接口",
                "action": "call_authenticated_api",
                "args": {"label": "bad_pay", "auth_profile": "user_test5_live", "method": "POST", "path": "/payment-service/pay"},
            },
            # 2. L1 write without teardown_path -> must be blocked
            {
                "thought": "尝试不带回滚路径执行写接口",
                "action": "call_authenticated_api",
                "args": {"save_as": "bad_write", "auth_profile": "user_test5_live", "method": "POST", "path": "/account-service/ee/favorites/team/favor"},
            },
            # 3. Valid L1 write WITH teardown_path -> must succeed AND auto-rollback in finally!
            {
                "thought": "带回滚路径执行收藏写操作",
                "action": "call_authenticated_api",
                "args": {
                    "save_as": "good_write",
                    "auth_profile": "user_test5_live",
                    "method": "POST",
                    "path": "/account-service/ee/favorites/team/favor",
                    "json_body": {"targetId": "team-1"},
                    "teardown_method": "POST",
                    "teardown_path": "/account-service/ee/favorites/team/cancel",
                    "teardown_json": {"targetId": "team-1"},
                },
            },
            {
                "thought": "完成校验",
                "action": "finish",
                "args": {
                    "outcome": "PASS",
                    "summary": "L1 写操作受控执行且回滚已登记",
                    "answer_markdown": "OK",
                    "findings": [],
                    "learned_facts": [],
                },
            },
        ]
    )
    monkeypatch.setattr(
        ai_client,
        "chat_completions_full",
        lambda *a, **kw: {"content": json.dumps(next(turns), ensure_ascii=False), "model_name": "deepseek-v4-flash"},
    )

    run = service.launch_agent_task(
        db_session,
        project_id=1,
        user_id=1,
        pack_slug="cameltv-sports",
        instruction="验证受控收藏写入与自动回滚红线",
        async_mode=False,
        artifacts_root=tmp_path / "artifacts",
        packs_root=PACKS_ROOT,
        http_client_factory=_mock_client_factory(_http_handler),
    )
    trace = run["summary"]["react_trace"]
    assert trace[0]["status"] == "BLOCKED"
    assert trace[1]["status"] == "BLOCKED"
    assert trace[2]["status"] == "PASS"
    # Guaranteed finally teardown MUST have called favorites/team/cancel!
    assert any("favorites/team/cancel" in p for p in called_paths), f"Expected teardown call, got {called_paths}"
    assert run["summary"]["teardown_results"][0]["verified"] is True


def test_requirement_planner_ai_and_fallback(db_session, monkeypatch):
    # 1. AI mode
    ai_plan = {
        "requirement_summary": "篮球首页新增热门联赛筛选",
        "risk_level": "L0",
        "test_points": [
            {"id": "TP-01", "category": "positive", "title": "篮球首页接口返回热门分组", "method": "api", "target_hint": "/basketball-service/ee/sports_live/home_match", "expected": "data.hot_group 非空", "requires_auth": False, "selected": True},
            {"id": "TP-02", "category": "negative", "title": "非法日期参数容错", "method": "api", "target_hint": "/basketball-service/ee/sports_live/home_match", "expected": "拒绝非法日期且无 500", "requires_auth": False, "selected": True},
            {"id": "TP-03", "category": "boundary", "title": "无进行中比赛空态展示", "method": "browser", "target_hint": "/basketball", "expected": "空态展示正常无报错", "requires_auth": False, "selected": True},
        ],
        "ambiguities": ["请确认非赛季期间热门联赛为空时是否隐藏筛选栏"],
        "recommended_instruction": "逐条验证篮球首页接口与页面展示",
    }
    monkeypatch.setattr(
        ai_client,
        "chat_completions_full",
        lambda *a, **kw: {"content": json.dumps(ai_plan, ensure_ascii=False), "model_name": "deepseek-v4-flash"},
    )
    plan = service.plan_requirement_tests(
        db_session,
        project_id=1,
        pack_slug="cameltv-sports",
        requirement_text="新增篮球首页热门联赛筛选功能",
        packs_root=PACKS_ROOT,
    )
    assert plan["ai_used"] is True
    assert len(plan["test_points"]) == 3
    assert len(plan["ambiguities"]) == 1

    # 2. Deterministic fallback when AI raises
    monkeypatch.setattr(ai_client, "chat_completions_full", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("offline")))
    fb = service.plan_requirement_tests(
        db_session,
        project_id=1,
        pack_slug="cameltv-sports",
        requirement_text="新增篮球首页热门联赛筛选功能",
        packs_root=PACKS_ROOT,
    )
    assert fb["ai_used"] is False
    cats = {p["category"] for p in fb["test_points"]}
    assert {"positive", "negative", "boundary"}.issubset(cats)


def test_basketball_suite_and_mock_suite_isolation():
    packs = discover_packs(PACKS_ROOT)
    pack = packs["cameltv-sports"]
    assert "sports-channels-and-basketball" in pack.suites
    bask = pack.suites["sports-channels-and-basketball"]
    assert bask.risk_level == "L0"
    assert len(bask.steps) == 10
    assert any("basketball-service/ee/sports_live/home_match" in (s.url or "") for s in bask.steps)

    for mock_sid in ("l1-favorites-cycle", "l1-feedback-validation", "l1-admin-news-sync-rollback"):
        assert mock_sid in pack.suites
        assert "local-mock-only" in pack.suites[mock_sid].tags
