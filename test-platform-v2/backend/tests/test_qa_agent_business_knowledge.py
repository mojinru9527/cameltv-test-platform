"""CamelTv QA planning, AIQE binding and business evidence regression (offline)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.aiqe.agents.base import _bounded_evidence
from app.aiqe.agents.protocol import AgentContext
from app.aiqe.agents.registry import get_agent
from app.aiqe.agents.tool_executor import ToolExecutor
from app.aiqe.models.tool import ToolExecutionAudit
from app.aiqe.services.tool_impls import read_project_context
from app.aiqe.services.tool_registry import build_bound_registry
from app.core.exceptions import APIException
from app.models.knowledge import KnowledgeChunk, KnowledgeSource
from app.models.lanhu_evidence import LanhuEvidenceJob, LanhuEvidencePage, LanhuOcrBlock
from app.models.project import Project
from app.models.qa_agent import QaAgentPack
from app.models.requirement import RequirementDocument
from app.qa_agent import project_knowledge, react_agent, service
from app.qa_agent.business_knowledge import (
    document_hits,
    load_pack_knowledge_context,
    scenario_matches,
)
from app.qa_agent.change_detector import load_lanhu_and_requirement_context
from app.qa_agent.dataset_relations import compare_catalogues
from app.qa_agent.knowledge_index import sync_scenarios
from app.qa_agent.nl_planner import plan_natural_language_task
from app.qa_agent.pack_loader import load_pack_from_dir
from app.qa_agent.requirement_planner import plan_requirement_test_cases
from app.qa_agent.risk_policy import evaluate_autonomy
from app.qa_agent.runner import DeclarativeScenarioRunner
from app.qa_agent.schema import BusinessScenario, StepSpec
from app.services import ai_client

ROOT = Path(__file__).resolve().parents[3]
PACK = ROOT / "packs" / "cameltv-sports"


@pytest.fixture(scope="module")
def pack():
    return load_pack_from_dir(PACK)


@pytest.fixture
def db(db_session):
    db_session.add_all([
        Project(id=1, name="Sports", code="cameltv"),
        Project(id=2, name="Sports (unrelated)", code="other"),
        QaAgentPack(project_id=1, slug="cameltv-sports", display_name="Sports", pack_dir="unused"),
    ])
    db_session.flush()
    return db_session


def test_pack_references_and_retrieval_examples():
    spec = importlib.util.spec_from_file_location("kb_eval", ROOT / "scripts/qa/evaluate_business_knowledge.py")
    evaluate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evaluate)
    result = evaluate.report()
    coverage, questions = result["coverage"], result["questions"]
    assert coverage["scenarios"] >= 96
    assert coverage["mapped"]["case_refs"] >= 672
    assert coverage["distinct_case_ids"] >= 668
    assert result["exact_case_refs"] == coverage["mapped"]["case_refs"]
    assert result["legacy_titles"]["single"] == 204 and result["final_titles"]["single"] == 142
    assert coverage["mapped"]["konfi"] >= 27 and coverage["mapped"]["admin"] >= 69
    assert questions["top1"] == questions["single"]
    assert questions["no_result"] == questions["negative"] >= 10
    assert questions["all_in_top3"] == questions["multiple"] >= 12
    for group, baseline in (("archived_titles", 180), ("sport_v16_titles", 57)):
        assert not result[group]["mismatches"]
        assert result[group]["top1"] >= baseline


def test_bundle_ids_metadata_and_budget(pack, tmp_path):
    def ids(query):
        return [r["id"] for r in scenario_matches(pack, query)]

    assert ids("CT-NEWS-RELATED")[0] == "CT-NEWS-RELATED"
    assert ids("TC16-UX-003")[0] == "CT-SWITCH-RACE"
    assert ids("FINAL-MATCH-017")[0] == "CT-TEXT-LIVE"
    assert ids("L:TC110-LIVE-010")[0] == "CT-MICROPHONE"
    assert ids("TC220-UX-001")[0] == "CT-MATCH-FILTER"
    for question in ["未开始篮球比赛赛况", "CBA 篮球比分", "Basketball 比赛详情", "NBA Box Score"]:
        assert "CT-FOOTBALL-LIVE" not in ids(question)
        plan = plan_natural_language_task(None, 1, pack, instruction=question)
        assert "smoke-core" not in plan["selected_suite_ids"]
    assert ids("足球上半场比分")[0] == "CT-FOOTBALL-LIVE"
    assert len(ids("SP-LIVE-001")) == 2
    assert ids("C:userend/live#SP-LIVE-001")[0] != ids("C:admin/admin-live#SP-LIVE-001")[0]
    assert ids("sports_live_hot_team")
    assert "CT-NEWS" in ids("/camel-service/ee/news/list_visible")
    ctx = load_pack_knowledge_context(pack, query="银钻每日任务", scenarios_only=True, max_chars=860)
    assert "CT-TASK" in ctx and "多端" in ctx and len(ctx) <= 860
    assert not load_pack_knowledge_context(pack, query="CT-NEWS", max_chars=10)
    assert not load_pack_knowledge_context(pack, query="报销差旅审批", scenarios_only=True)
    for field, section in (
        ("ptPtTitle", "赛事回放管理"), ("popUnderCoolDownMinDuration", "广告活动管理"),
        ("unlockWay", "UGC 文章列表"), ("news_id", "资讯列表"),
        ("sports_favorite", "业务数据库取证"), ("traceId 服务日志", "服务日志和平台运行日志"),
    ):
        hit = document_hits(pack, field, limit=1)[0]
        assert section in hit["section"] and field.split()[0] in hit["excerpt"]
    doc = tmp_path / "knowledge"
    doc.mkdir()
    copy = pack.model_copy(deep=True)
    copy.pack_dir = str(tmp_path)
    for item in ["test.md", "unlisted.md", "learned_memory.md"]:
        (doc / item).write_text("# Check\n\n银钻任务 token=private-string", encoding="utf-8")
    copy.sources.knowledge_docs = ["knowledge/test.md", "knowledge/learned_memory.md", "../unlisted.md"]
    hits = document_hits(copy, "银钻")
    assert [h["file"] for h in hits] == ["test.md"]
    assert "private-string" not in str(hits)


def test_bundle_validation_rejects_duplicate_or_extra_actions(tmp_path, pack):
    rule = scenario_matches(pack, "CT-NEWS")[0]
    with pytest.raises(ValidationError):
        BusinessScenario.model_validate({**rule, "execute": "untrusted"})
    (tmp_path / "project.yaml").write_text("slug: example\ndisplay_name: Example", encoding="utf-8")
    directory = tmp_path / "knowledge/rules"
    directory.mkdir(parents=True)
    file = directory / "bad.yaml"
    file.write_text(json.dumps({"business_rules": [rule, rule]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate"):
        load_pack_from_dir(tmp_path)
    file.write_text(json.dumps({"business_rules": [rule]}), encoding="utf-8")
    assert load_pack_from_dir(tmp_path).sources.business_rules[0]["id"] == "CT-NEWS"


def test_retrieve_requirement_lanhu_ocr_project_and_rank_before_limit(db):
    db.add_all([
        RequirementDocument(id=1, project_id=1, title="篮球首发名单", content="文档" * 900 + "篮球首发名单 末尾依据"),
        RequirementDocument(id=2, project_id=2, title="篮球首发名单", content="other-project"),
        LanhuEvidenceJob(id=1, project_id=1, document_name="用户端"),
        LanhuEvidenceJob(id=2, project_id=2, document_name="other-project"),
        LanhuEvidencePage(id=1, project_id=1, job_id=1, page_name="体育", merged_text="旧内容",
                          ocr_text="篮球首发名单 OCR"),
        LanhuEvidencePage(id=2, project_id=1, job_id=2, merged_text="篮球首发名单 wrong-job"),
        LanhuEvidencePage(id=3, project_id=2, job_id=1, merged_text="篮球首发名单 wrong-page"),
        LanhuEvidencePage(id=4, project_id=1, job_id=1, page_name="图层"),
        LanhuOcrBlock(page_id=4, asset_id=0, job_id=1, project_id=1, text="篮球首发名单 BLOCK"),
        LanhuOcrBlock(page_id=4, asset_id=0, job_id=1, project_id=2, text="篮球首发名单 wrong-block"),
        LanhuOcrBlock(page_id=4, asset_id=0, job_id=2, project_id=1, text="篮球首发名单 wrong-block-job"),
    ])
    db.add_all(RequirementDocument(project_id=1, title="篮球", content="无关") for _ in range(40))
    db.flush()
    hits = project_knowledge.project_hits(db, 1, "篮球首发名单", 3)
    assert not hits["unavailable_sources"]
    assert hits["requirement_hits"][0]["id"] == 1
    assert "末尾依据" in hits["requirement_hits"][0]["excerpt"]
    assert len(hits["lanhu_jobs"]) == 2
    for job_id in (None, 1):
        context = load_lanhu_and_requirement_context(db, 1, query="篮球首发名单", lanhu_job_id=job_id)
        assert "OCR" in str(context) and "BLOCK" in str(context)
        assert "other-project" not in str(context) and "wrong-" not in str(context)
    assert not load_lanhu_and_requirement_context(db, 1, requirement_id=2, lanhu_job_id=2)["snippets"]
    assert "wrong-" not in str(load_lanhu_and_requirement_context(db, 1, lanhu_job_id=1))


def test_rag_project_active_content_only_and_versioned_sync(db, pack, monkeypatch):
    def sync(**kwargs):
        return sync_scenarios(db, project_id=1, pack=pack, **kwargs)

    with pytest.raises(ValueError, match="未启用"):
        sync_scenarios(db, project_id=2, pack=pack, apply=True)
    preview = sync()
    assert preview["action"] == "preview" and db.scalar(select(func.count(KnowledgeChunk.id))) == 0
    imported = sync(apply=True)
    assert imported["created"] == preview["chunks"]
    assert sync(apply=True)["action"] == "unchanged"
    assert db.scalar(select(func.count(KnowledgeSource.id))) == 1
    hits = project_knowledge.rag_hits(db, 1, "银钻每日任务", 3)
    assert hits and "CT-TASK" in hits[0]["title"] and "银钻" in hits[0]["excerpt"]
    assert not project_knowledge.rag_hits(db, 1, "系统审批报销", 3)
    assert project_knowledge.rag_hits(db, 1, "CT-NEWS", 3)[0]["title"].startswith("[CT-NEWS]")
    assert project_knowledge.rag_hits(db, 1, "sports_live_hot_team", 3)
    assert project_knowledge.rag_hits(db, 1, "TC16-UX-003", 3)
    assert all("CT-FOOTBALL-LIVE" not in h["title"]
               for h in project_knowledge.rag_hits(db, 1, "未开始篮球比赛赛况", 10))
    assert not project_knowledge.rag_hits(db, 2, "银钻", 3)
    assert not project_knowledge.rag_hits(db, 1, "银钻", 3, pack_slug="other")
    alt = pack.model_copy(deep=True)
    scenario_matches(alt, "CT-TASK")[0]["detail"] += " 本版的注释"
    with pytest.raises(ValueError, match="previous_hash"):
        sync_scenarios(db, project_id=1, pack=alt, apply=True)
    revised = sync_scenarios(db, project_id=1, pack=alt, expected_hash=imported["hash"], apply=True)
    assert revised["hash"] != imported["hash"] and revised["source_id"] != imported["source_id"]
    assert db.get(KnowledgeSource, imported["source_id"]).status == "superseded"
    current = db.get(KnowledgeSource, revised["source_id"])
    assert all(hit["source_ref"].startswith(f"knowledge:{current.id}:")
               for hit in project_knowledge.rag_hits(db, 1, "银钻", 3))
    with pytest.raises(ValueError, match="归档"):
        sync(apply=True, expected_hash=revised["hash"])
    chunk = db.scalar(select(KnowledgeChunk).where(KnowledgeChunk.source_id == current.id))
    chunk.content += " 人工更改"
    db.flush()
    with pytest.raises(ValueError, match="人工改动"):
        sync_scenarios(db, project_id=1, pack=alt, apply=True)
    current.is_deleted = True
    db.flush()
    assert not project_knowledge.rag_hits(db, 1, "银钻", 3)


def test_rag_scopes_both_rankers_before_budget_without_hiding_history(db, monkeypatch):
    from app.services.knowledge import search_service
    from app.services.knowledge.vector_store import get_vector_store

    pack_slug = "cameltv-sports"
    store = get_vector_store()
    monkeypatch.setattr(search_service.embedding_service, "embed_query", lambda _: [1.0, 0.0])
    for i in range(12):
        source = KnowledgeSource(
            project_id=1, source_type="qa_scenario", status="parsed" if i >= 9 else "superseded",
            source_ref=f"qa-pack:{'unbound' if i in (9, 10) else pack_slug}:business-scenarios",
            content_hash=str(i),
        )
        db.add(source)
        db.flush()
        chunk = KnowledgeChunk(
            project_id=1, source_id=source.id, title="当前规则" if i == 11 else "银钻旧规则",
            content="银钻", status="active", embedding_id=str(i), content_hash=str(i),
        )
        db.add(chunk)
        db.flush()
        store.upsert(db, chunk_id=chunk.id, project_id=1, model="fixture", dim=2,
                     vec=[0.8, 0.6] if i == 11 else [1.0, 0.0])
    for mode in ("keyword", "vector"):
        assert search_service.hybrid_search(db, project_id=1, query="银钻", mode=mode, top_k=1)[0].title == "银钻旧规则"
    hits = project_knowledge.rag_hits(db, 1, "银钻", 1, pack_slug=pack_slug)
    assert [h["title"] for h in hits] == ["当前规则"]
    assert not project_knowledge.rag_hits(db, 1, "无关课题", 2)


def test_partial_retrieval_error_leaves_other_sources_usable(db, pack, monkeypatch):
    def unavailable(*_, **__):
        raise RuntimeError("secret content")

    monkeypatch.setattr(project_knowledge, "rag_hits", unavailable)
    result = react_agent.search_knowledge_and_requirements(db, 1, pack, "银钻每日任务")
    assert "CT-TASK" in result["business_rules"][0]
    assert result["unavailable_sources"] == ["rag_hits"] and "secret content" not in str(result)


def test_project_notes_persist_locally_without_overwriting_curated_rules(db):
    args = dict(db=db, project_id=1, user_id=1, pack_slug="cameltv-sports", packs_root=PACK.parent)
    service.upsert_business_rule(**args, rule_id="MY-NOTE", title="本项目约定", detail="测试 token=do-not-copy")
    def rules(pid):
        config, _ = service._load_effective_pack(db, pid, "cameltv-sports", packs_root=PACK.parent)
        return {r["id"]: r for r in config.sources.business_rules}

    assert "do-not-copy" not in str(rules(1)["MY-NOTE"])
    assert "MY-NOTE" not in rules(2)
    row = db.scalar(select(QaAgentPack))
    assert "CT-NEWS" not in str(row.config_override_json)
    with pytest.raises(APIException):
        service.upsert_business_rule(**args, rule_id="CT-NEWS", title="不能覆盖", detail="new")
    with pytest.raises(APIException):
        service.delete_business_rule(**args, rule_id="CT-NEWS")
    assert rules(1)["CT-NEWS"]["scope"] == "read_only"
    service.delete_business_rule(**args, rule_id="MY-NOTE")
    assert "MY-NOTE" not in rules(1)


def test_aiqe_bound_project_and_agent_prompts(db, monkeypatch):
    monkeypatch.setenv("QA_AGENT_PACKS_DIR", str(PACK.parent))
    registry = build_bound_registry(db, project_id=1, actor_id=1, task_id="business-test")
    prompts = []

    def llm(system, prompt):
        prompts.append(prompt)
        return json.dumps({
            "summary": "收藏核验", "risks": [],
            "acceptance_criteria": [{"id": "AC1", "text": "确认收藏状态", "source_ref": "PRD:favorites"}],
        })

    for key in ("A1", "A2", "A3"):
        executor = ToolExecutor(registry=registry, agent_key=key, task_id="business-test")
        agent = get_agent(key, llm)
        query = "测试赛事收藏后的跨端同步"
        if key == "A1":
            context = AgentContext(project_id=1, tools=registry, tool_executor=executor)
            result = agent.execute(context, query)
            assert result.status == "COMPLETED", result.warnings
            assert "CT-FAVORITE" in prompts[0] and "[TOOL_EVIDENCE]" in prompts[0]
        else:
            agent.execute(AgentContext(project_id=1, tools=registry, tool_executor=executor), query)
            assert "CT-FAVORITE" in prompts[-1] and "[TOOL_EVIDENCE]" in prompts[-1]
        assert query not in str(executor.tool_calls())
    assert len(prompts) == 3
    audits = list(db.scalars(select(ToolExecutionAudit).where(ToolExecutionAudit.tool_name == "read_project_context")))
    assert len(audits) == 3
    assert all("跨端同步" not in str(a.args_summary_json) for a in audits)
    assert "business_context" not in read_project_context(db, project_id=2, business_query="赛事收藏")
    assert "business_context" not in read_project_context(db, project_id=1, business_query="报销差旅审批")
    row = db.scalar(select(QaAgentPack))
    row.is_active = False
    db.flush()
    assert "business_context" not in read_project_context(db, project_id=1, business_query=query)
    row.is_active = True
    db.add(QaAgentPack(project_id=1, slug="futurewayu", display_name="Other"))
    db.flush()
    result = read_project_context(db, project_id=1, business_query=query)
    assert result["business_context_status"] == "multiple_active_packs" and "business_context" not in result


def test_bounded_evidence_keeps_valid_json_and_more_than_one_source():
    evidence = {
        "project": {"data": {"business_context": "CT-NEWS"}},
        "api": {"data": {"items": ["a" * 300, "z" * 10000]}},
        "req": {"data": {"items": ["b" * 300, "x" * 10000]}},
    }
    raw = _bounded_evidence(evidence, 1000)
    result = json.loads(raw)
    assert len(raw) <= 1000 and "CT-NEWS" in raw
    assert all(len(result[key]["data"]["items"]) == 1 for key in ["api", "req"])
    assert len(evidence["api"]["data"]["items"]) == 2


def test_nl_review_no_mock_no_fallback_and_approved_scope(db, pack, monkeypatch):
    for query in [
        "报销差旅审批", "银钻任务重复发放", "反馈必填", "收藏后另一台手机能看到吗", "首单不中退币",
        "检查公司首页实习生招聘的岗位描述", "整理本周团队例会的纪要，按日期汇总",
        "看一下酒店房间列表的早餐权益能不能按周导出",
    ]:
        plan = plan_natural_language_task(None, 1, pack, instruction=query)
        assert plan["selected_suite_ids"] == [] and plan["coverage"] == "review"
    plan = plan_natural_language_task(None, 1, pack, instruction="帮我巡检 9 个镜像站多语言和广告合规")
    assert set(plan["selected_suite_ids"]) == {"multi-site-i18n", "ads-compliance"}

    def stub(*args, **kwargs):
        assert "CT-NEWS" in kwargs["user_message"]
        return {"content": json.dumps({"selected_suite_ids": ["nonexistent", "l1-favorites-cycle", "admin-66-menus"]})}

    monkeypatch.setattr(ai_client, "chat_completions_full", stub)
    plan = plan_natural_language_task(db, 1, pack, instruction="运营后台置顶资讯，核对新闻列表")
    assert plan["coverage"] == "partial"
    assert plan["selected_suite_ids"] == ["cross-end-sync"] and plan["knowledge_refs"][0]["id"] == "CT-NEWS"
    result = service.nl_dispatch(db, project_id=1, user_id=1, pack_slug=pack.slug,
                                 instruction="银钻任务重复发放", execute=True, human_confirmed=True)
    assert not result["executed"] and not result["runs"]


def test_long_request_and_trailing_constraints(pack):
    from app.api.v1.qa_agent_ai import NlDispatchIn

    req = "分析本轮前置条件 " * 160
    req = req.ljust(1570, "前") + " CT-CHAT-RECALL 视觉检查撤回"
    assert 1500 < len(req) <= 1600
    body = NlDispatchIn(pack_slug=pack.slug, instruction=req)
    plan = plan_natural_language_task(None, 1, pack, instruction=body.instruction)
    assert plan["knowledge_refs"][0]["id"] == "CT-CHAT-RECALL"
    assert not plan["explore_url"] and plan["coverage"] == "review"
    with pytest.raises(ValidationError):
        NlDispatchIn(pack_slug=pack.slug, instruction="球" * 1601)


def test_nl_dispatch_http_contract_and_preview(client, db_session, auth_headers, monkeypatch):
    """Check the public JSON shape via real dependencies and a disposable test project."""
    from app.models.qa_agent import QaAgentRun

    url = "/api/v1/qa-agent/nl-dispatch"
    spec = json.loads((ROOT / "docs/sports-qa/fixtures/qa-agent-nl-dispatch.openapi.json").read_text("utf-8"))
    published = client.app.openapi()
    assert spec["components"]["schemas"]["NlDispatchIn"] == published["components"]["schemas"]["NlDispatchIn"]
    assert spec["paths"][url]["post"] == published["paths"][url]["post"]
    monkeypatch.setenv("QA_AGENT_PACKS_DIR", str(PACK.parent))

    def offline(*_, **__):
        raise RuntimeError("Offline planning test")

    monkeypatch.setattr(ai_client, "chat_completions_full", offline)
    monkeypatch.setattr(service, "launch_suite_run", lambda *a, **kw: pytest.fail("Unexpected launch"))
    monkeypatch.setattr(service, "launch_exploration", lambda *a, **kw: pytest.fail("Unexpected exploration"))
    body = {"pack_slug": "cameltv-sports", "instruction": "仅核对现有样本 " * 100 + "进行中的篮球与热门联赛命中"}
    preview = client.post(url, headers=auth_headers, json=body)
    assert preview.status_code == 200
    result = preview.json()["data"]
    plan = result["plan"]
    assert not result["executed"] and plan["coverage"] == "partial"
    assert plan["selected_suite_ids"] == ["live-basketball-hot"] and len(plan["plan_key"]) == 64
    assert any(r["id"] == "CT-LIVE-GROUP" for r in plan["knowledge_refs"])

    confirm = dict(body, execute=True, human_confirmed=True, expected_plan_key=plan["plan_key"])
    confirm["instruction"] = "进行中的足球与热门联赛命中"
    stale = client.post(url, headers=auth_headers, json=confirm).json()["data"]
    assert stale["plan_changed"] and not stale["executed"] and not stale["runs"]
    malformed = dict(confirm, expected_plan_key="invalid")
    assert client.post(url, headers=auth_headers, json=malformed).status_code == 422
    unrelated = dict(body, instruction="明天的天气预报", execute=True, human_confirmed=True)
    review = client.post(url, headers=auth_headers, json=unrelated).json()["data"]
    assert review["plan"]["coverage"] == "review" and not review["executed"]
    assert db_session.scalar(select(func.count()).select_from(QaAgentRun)) == 0


def test_dispatch_reuses_identical_preview_and_blocks_stale_confirmation(db, monkeypatch, pack):
    calls = []
    launched = []

    def model(*_, **__):
        calls.append(1)
        return {"content": json.dumps({"selected_suite_ids": ["cross-end-sync"]})}

    monkeypatch.setattr(ai_client, "chat_completions_full", model)
    monkeypatch.setattr(service, "launch_suite_run", lambda *a, **kw: launched.append(kw["suite_id"]) or {})
    dispatch = dict(db=db, project_id=1, user_id=1, pack_slug=pack.slug, instruction="核对置顶资讯")
    preview = service.nl_dispatch(**dispatch)
    key = preview["plan"]["plan_key"]
    result = service.nl_dispatch(**dispatch, execute=True, expected_plan_key=key)
    assert result["executed"] and len(calls) == 1 and launched == ["cross-end-sync"]
    changed = service.nl_dispatch(**{**dispatch, "instruction": "检查广告素材"},
                                  execute=True, expected_plan_key=key, human_confirmed=True)
    assert not changed["executed"] and changed["plan_changed"] and len(launched) == 1


def test_requirement_fallback_and_untrusted_suggestions(db, pack, monkeypatch):
    def unavailable(*_, **__):
        raise RuntimeError("offline")

    monkeypatch.setattr(ai_client, "chat_completions_full", unavailable)
    result = plan_requirement_test_cases(db, 1, pack, requirement_text="对照账本查首单不中退币")
    assert not result["ai_used"]
    assert result["knowledge_refs"][0]["id"] == "CT-UGC-REFUND"
    assert {p["category"] for p in result["test_points"]} >= {"positive", "negative", "boundary", "cross_end_ui"}
    assert not any(p["selected"] for p in result["test_points"])
    assert all(p["review_only"] for p in result["test_points"] if "CT-UGC-REFUND" in p["title"])
    assert "/health" not in str(result)
    hits = react_agent._search_catalog(react_agent.load_pack_api_catalog(pack), "广告素材下发", pack=pack)
    assert hits[0]["path"] == "/account-service/ee/ads/activity/get"
    assert not react_agent._is_readonly_api_allowed(pack, "/sample/query", "POST", [{"readonly_hint": True}])[0]
    monkeypatch.setattr(ai_client, "chat_completions_full", lambda *a, **k: {
        "content": json.dumps({"test_points": [{"title": "Untrusted", "selected": True}]}),
    })
    plan = plan_requirement_test_cases(db, 1, pack, requirement_text="收藏写后回滚")
    assert plan["ai_used"] and not plan["test_points"][0]["selected"]


def test_response_checks_follow_observed_envelopes(pack):
    snap = json.loads((PACK / "knowledge/evidence/test5-20261214.json").read_text(encoding="utf-8"))
    for name, row in snap["queries"].items():
        result = react_agent._business_result(pack, row["method"], row["path"], row)
        assert result["outcome"] == ("FAIL" if name == "ads" else "PASS")
    path = "/camel-service/ee/sports_live/loadAnchorsByMatchId"
    assert react_agent._business_result(pack, "GET", path, {"code": 0})["outcome"] == "BLOCKED"
    assert react_agent._business_result(pack, "GET", path, {"code": 0, "success": False})["outcome"] == "FAIL"


def test_react_requires_evidence_and_cannot_write_to_pack(db, pack, monkeypatch, tmp_path):
    sandbox = pack.model_copy(deep=True)
    sandbox.pack_dir = str(tmp_path)
    memory = tmp_path / "knowledge/learned_memory.md"
    memory.parent.mkdir()
    memory.write_text("private", encoding="utf-8")

    def run(steps, *, payload=None):
        turns = iter(steps)
        monkeypatch.setattr(ai_client, "chat_completions_full", lambda *a, **k: {"content": json.dumps(next(turns))})
        mock = httpx.MockTransport(lambda req: httpx.Response(200, json=payload or {"status": 200}))
        return react_agent.run_react_qa_session(
            db, 1, sandbox, run_id="kb-test", instruction="测试资讯审核置顶", artifacts_root=tmp_path,
            http_client_factory=lambda timeout: httpx.Client(transport=mock),
        )

    fetch = {"action": "call_readonly_api", "args": {"path": "/camel-service/ee/news/get_visible"}}
    knowledge = {"action": "search_knowledge_and_requirements", "args": {"query": "资讯审核"}}
    finish = {"action": "finish", "args": {"verdict": "PASS", "learned_facts": ["仅为本次运行参考 token=secret-value"]}}
    res = run([knowledge, finish])
    assert res.outcome == "BLOCKED" and res.blocked_cases and res.summary["evidence_gap"]
    assert not res.summary["learned_facts_saved"] and "secret-value" not in str(res.summary["learning_candidates"])
    assert memory.read_text(encoding="utf-8") == "private"
    assert run([fetch]).outcome == "FAIL"  # model stopped after a successful tool call
    assert run([fetch, finish], payload={"status": 400}).outcome == "FAIL"
    assert run([fetch, finish], payload={"data": []}).outcome == "BLOCKED"
    assert run([fetch, {"action": "finish", "args": {"outcome": "INFO"}}]).outcome == "BLOCKED"
    assert run([fetch, finish]).outcome == "PASS"


@pytest.mark.parametrize("variant,expected", [
    ("complete", "PASS"), ("wrong_admin_key", "FAIL"), ("wrong_group", "FAIL"),
    ("no_mobile_sample", "PARTIAL"), ("blank_title", "PARTIAL"),
])
def test_cross_end_join_on_keys_not_position(pack, tmp_path, monkeypatch, variant, expected):
    monkeypatch.setenv("SPORTS_ADMIN_COOKIE", "session=not-a-real-cookie")
    requests = []
    views = []

    def visit(url, *, viewport, actions, **kwargs):
        views.append((viewport["width"], actions[0].get("key")))
        mobile = viewport["width"] < 500
        link = {"key": "public-1", "title": "Story   one"}
        if mobile and variant == "no_mobile_sample":
            link = None
        if mobile and variant == "blank_title":
            link["title"] = " "
        return {"http_status": 200, "final_url": url, "link": link}

    def handler(req):
        requests.append(req)
        data = {
            "id": "record-91", "news_id": "public-1", "language": "en", "groupId": "group-5",
            "sport_live_news_title": "Story one", "not_for_artifacts": "non-public-content",
        }
        if req.url.path.endswith("News/query"):
            if variant == "wrong_admin_key":
                data["news_id"] = "unrelated"
            data = {"records": [data]}
        elif variant == "wrong_group":
            data["groupId"] = "other"
        return httpx.Response(200, json={"status": 200, "data": data})

    transport = httpx.MockTransport(handler)
    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path, browser_visitor=visit,
        http_client_factory=lambda timeout: httpx.Client(transport=transport),
    )
    suite = pack.suites["cross-end-sync"]
    assert evaluate_autonomy(pack, suite).auto_approved
    result = runner.run_suite(pack, suite, run_id=variant)
    assert result.outcome == expected, result.cases
    assert views == [(1440, None), (390, "public-1")]
    assert requests[0].headers["content-type"].startswith("application/x-www-form-urlencoded")
    assert parse_qs(requests[0].content.decode()) == {"news_id": ["public-1"], "page": ["1"], "limit": ["3"]}
    if variant == "wrong_admin_key":
        assert len(requests) == 1
    else:
        assert requests[1].url.params["id"] == "record-91" and "cookie" not in requests[1].headers
        assert len(result.cases[-1]["assertions"]) == 9
    for artifact in result.artifacts:
        raw = Path(artifact["path"]).read_text(encoding="utf-8")
        assert "not-a-real-cookie" not in raw and "non-public-content" not in raw


@pytest.mark.parametrize("status,image,expected", [
    (400, "https://camel-test5.elelive.cn/error.png", "FAIL"),
    (200, "", "BLOCKED"), (200, "https://example.org/outside.png", "BLOCKED"),
    (200, "https://camel-test5.elelive.cn/ok.png", "PASS"),
])
def test_ads_api_only_never_claims_browser_or_out_of_scope_assets(pack, tmp_path, status, image, expected):
    requests = []

    def handler(req):
        requests.append(req)
        if req.method == "HEAD":
            return httpx.Response(200)
        return httpx.Response(200, json={
            "status": status, "data": {"displayPage": "INDEX", "adPagePositionData": {"banner": image}},
        })

    suite = pack.suites["ads-compliance"].model_copy(deep=True)
    suite.steps[0].patrol_config.page_urls = []
    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path,
        http_client_factory=lambda timeout: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = runner.run_suite(pack, suite, run_id="ads")
    assert res.outcome == expected
    assert requests[0].headers.get("deviceId")
    assert len(requests) == (2 if expected == "PASS" else 1)
    assert not {"no_element_occlusion", "no_popup_domains"} & {a["kind"] for a in res.cases[0]["assertions"]}


def test_typed_joins_distinguish_role_name_sport_and_missing_data(pack):
    relations = pack.sources.dataset_relations
    league, team = relations["football-leagues"], relations["football-teams"]
    match = {"id": "004", "home_team_id": "t1", "away_team_id": "t2", "home_name": "Shared"}
    game = {"data": {"living_group": [{"competition": {"id": "L1"}, "match": [match]}]}}
    directory = {"data": {"list": [{"id": "L1", "competitions": [{"id": "004", "name": "Shared"}]}]}}
    teams = {"data": [{"id": "L1", "name": "Shared"}]}
    sources = {league.subject_api: game, league.reference_api: directory, team.reference_api: teams}
    spec = {"league": league, "teams": team}
    # Same bare ID as a match, same ID as the parent group and same name all have the wrong roles.
    result = compare_catalogues(spec, sources)
    assert result["outcome"] == "PASS" and result["combinations"] == {"none": 1}
    assert result["matched_count"] == 0
    mixed = react_agent.cross_check_datasets(
        game, directory, pack=pack, left_api=relations["basketball-leagues"].subject_api,
        right_api=league.reference_api, left_path="data.living_group", right_path="data",
    )
    assert mixed["outcome"] == "BLOCKED" and mixed["has_match"] is None
    assert compare_catalogues(spec, {league.subject_api: game})["outcome"] == "BLOCKED"
    directory["data"]["list"][0]["competitions"].append({"id": "L1"})
    teams["data"].extend([{"id": "t1"}, {"id": "t2"}])
    rows = game["data"]["living_group"][0]["match"]
    rows.extend({**match, "id": str(i)} for i in range(301))
    rows.append(match)
    result = compare_catalogues(spec, sources)
    assert result["raw_rows"] == 303 and result["left_count"] == result["matched_count"] == 302
    assert result["duplicates"] == 1 and result["combinations"] == {"away+home+league": 302}
    assert result["examples_limited"] and len(result["matched_items"]) == 25
    rows[0]["competition_id"] = "L2"
    assert compare_catalogues(spec, sources)["outcome"] == "FAIL"
    rows.clear()
    result = compare_catalogues(spec, sources)
    assert result["outcome"] == "BLOCKED" and result["left_count"] == 0 and result["has_match"] is None


def test_typed_join_suites_and_natural_language_routing(pack, tmp_path):
    response = {
        "home_match": {"living_group": [{"competition": {"id": 5}, "match": [
            {"id": "9", "home_team_id": "123", "away_team_id": 1},
            {"id": "10", "home_team_id": "234", "away_team_id": 1},
        ]}]},
        "grouped_hot_competition": {"list": [{"competitions": [{"id": "5"}]}]},
        "list_competition": {"hotRecords": [{"id": "6"}]},
        "hot_team": [{"id": "123"}],
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(
        200, json={"status": 200, "data": response[req.url.path.rsplit("/", 1)[-1]]},
    ))
    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path, http_client_factory=lambda timeout: httpx.Client(transport=transport),
    )
    for sport, sid in (("篮球", "live-basketball-hot"), ("足球", "live-football-hot")):
        plan = plan_natural_language_task(None, 1, pack, instruction=f"对比{sport}进行中的比赛和热门球队")
        assert plan["selected_suite_ids"] == [sid]
        suite = pack.suites[sid]
        assert evaluate_autonomy(pack, suite).auto_approved
        result = runner.run_suite(pack, suite, run_id=sid)
        assert result.outcome == "PASS"
        counts = result.cases[-1]["detail"]["role_counts"]
        assert counts == {"home": 1, "away": 0, "league": 2 if sport == "足球" else 0}
        assert "living_group" not in str(result.cases[0]["detail"])


def test_mirror_probe_uses_site_language_isolation_and_safe_redirects(pack, tmp_path):
    suite = pack.suites["multi-site-i18n"].model_copy(deep=True)
    cfg = suite.steps[0].patrol_config
    assert len(cfg.sites) == 9 and sum(len(site.locales) for site in cfg.sites) == 29
    site = cfg.sites[1]
    site.locales = ["en", "es", "id", "ar", "pt-BR", "tr", "bn"]
    cfg.sites = [site]
    requests = []

    def handler(req):
        requests.append(req)
        assert req.headers["node"] == site.node and req.url.host in site.test_url
        assert "cookie" not in req.headers
        if req.url.path == "/en":
            return httpx.Response(307, headers={"location": "/?discard=private-value"})
        if req.url.path == "/":
            return httpx.Response(200, text='<html lang="EN">', headers={"set-cookie": "lang=en"})
        if req.url.path == "/es":
            return httpx.Response(307, headers={"location": "https://example.org/cross-origin"})
        if req.url.path == "/id":
            return httpx.Response(308)
        if req.url.path == "/ar":
            return httpx.Response(200, text='<html lang="ar" data-dir="rtl" dir="ltr">')
        if req.url.path == "/pt-BR":
            return httpx.Response(200, text='<html data-lang="pt-BR" lang="pt-PT">')
        if req.url.path == "/tr":
            return httpx.Response(307, headers={"location": "/tr"})
        return httpx.Response(404)

    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path,
        http_client_factory=lambda timeout: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
    )
    result = runner.run_suite(pack, suite, run_id="matrix")
    rows = result.cases[0]["detail"]["rows"]
    assert len(requests) == 11 and requests[1].headers["accept-language"] == "en"
    assert rows[0]["status"] == "PASS" and rows[0]["chain"][-1] == {"path": "/", "status": 200}
    assert "private-value" not in str(rows)
    assert "cross-origin" in rows[1]["error"] and "missing Location" in rows[2]["error"]
    assert not rows[3]["rtl_ok"] and rows[4]["html_lang"] == "pt-PT"
    assert "limit" in rows[5]["error"] and rows[6]["error"] == "HTTP 404"
    assert result.outcome == "FAIL" and result.cases[0]["detail"]["failed_checks"] == 6


def test_readonly_retest_rebuilds_identity_and_checks_downstream(db, pack, tmp_path):
    suite = pack.suites["live-football-hot"]
    sid = suite.suite_id
    assert service._replay_steps(pack, suite, "test", {"COMPARE"}, trial=True) == suite.steps
    assert service._replay_steps(pack, suite, "test", {"TEAM"}, trial=True) == suite.steps[:3]
    assert service._replay_steps(pack, suite, "prod", {"COMPARE"}) == suite.steps[-1:]
    with pytest.raises(APIException, match="REPLAY_TARGET_CHANGED"):
        service._replay_steps(pack, suite, "test", {"gone"})
    calls = []
    response = {
        "home_match": {"living_group": [{"competition": {"id": 1}, "match": [
            {"id": "9", "home_team_id": "123", "away_team_id": 1},
        ]}]},
        "grouped_hot_competition": {"list": [{"competitions": [{"id": 1}]}]},
        "hot_team": [{"id": "123"}],
    }

    def handler(req):
        key = req.url.path.rsplit("/", 1)[1]
        calls.append(key)
        return httpx.Response(200, json={"status": 500 if len(calls) == 2 else 200, "data": response[key]})

    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path,
        http_client_factory=lambda timeout: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    first = service.launch_suite_run(db, project_id=1, user_id=1, pack_slug=pack.slug, suite_id=sid, runner=runner)
    assert first["outcome"] == "FAIL" and len(calls) == 2
    retest = service.retest_failed_cases(db, project_id=1, user_id=1, run_id=first["id"], runner=runner)
    assert retest["run"]["outcome"] == "PASS" and len(calls) == 5
    assert retest["round_diff"]["replay_step_ids"] == [s.id for s in suite.steps]
    assert retest["round_diff"]["fixed_cases"] == [suite.steps[1].id]


@pytest.mark.parametrize("variant,expected", [
    ("same", "PASS"), ("no_sample", "PARTIAL"), ("other_match", "FAIL"), ("bad_date_accepted", "FAIL"),
    ("self_compare", "PARTIAL"), ("missing_mobile", "PARTIAL"),
])
def test_smoke_requires_separate_match_observations(pack, tmp_path, variant, expected):
    suite = pack.suites["smoke-core"].model_copy(deep=True)
    if variant == "self_compare":
        suite.steps[-1].patrol_config.field_mappings[0]["right"] = "match_id"
    subset = service._replay_steps(pack, suite, "test", {"S07"})
    assert [s.id for s in subset] == ["R01", "S05", "S06", "S07-DETAIL", "S07"]
    calls = []

    def handler(req):
        calls.append(req.url.path)
        code = 200
        if req.url.path.endswith("home_match"):
            if req.url.params.get("day") == "INVALID_DATE":
                code = 200 if variant == "bad_date_accepted" else 400
            data = {"living_group": [{"match": [{"id": 42, "status_id": 2}]}]}
            if variant == "no_sample":
                data = {"living_group": []}
        elif req.url.path.endswith("detail_live"):
            assert req.url.params["matchId"] == "42"
            data = {"id": 43 if variant == "other_match" else 42}
        elif req.url.path.endswith("list_visible"):
            data = {"current": 1, "size": 5, "records": []}
        else:
            data = {"ip": "private-value"}
        return httpx.Response(200, json={"status": code, "data": data})

    def visit(url, *, viewport, actions, **kwargs):
        assert actions[0]["type"] == "observe_link"
        key = actions[0]["key"]
        assert key == ("" if variant == "no_sample" else "42")
        link = {"key": key, "title": "title"} if key else None
        if variant == "missing_mobile" and viewport["width"] == 390:
            link = None
        return {"http_status": 200, "final_url": url, "link": link}

    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path, browser_visitor=visit,
        http_client_factory=lambda timeout: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = runner.run_suite(
        pack, suite, run_id=variant, extra_vars={"match_id": 999, "mobile_match_key": "42"},
    )
    assert result.outcome == expected, result.cases
    assert "private-value" not in str(result.cases)
    if variant == "no_sample":
        assert not any("detail_live" in path for path in calls)
        assert result.cases[-2]["error_code"] == "OBSERVATION_REQUIRED"
        assert result.cases[-1]["error_code"] == "CROSS_END_UNVERIFIABLE"
        assert all(a["status"] == "BLOCKED" for a in result.cases[-1]["assertions"])
    if variant == "bad_date_accepted":
        assert [c["case_id"] for c in result.cases if c["outcome"] == "FAIL"] == ["S02"]
    for artifact in result.artifacts:
        assert "private-value" not in Path(artifact["path"]).read_text("utf-8")


def test_form_body_strict_read_post_and_template_changes(pack):
    suite = pack.suites["cross-end-sync"].model_copy(deep=True)
    step = suite.steps[2]
    with pytest.raises(ValidationError):
        StepSpec.model_validate({**step.model_dump(), "json_body": {}})
    step.url += "/other"
    assert not evaluate_autonomy(pack, suite).allowed
    step.url = step.url.removesuffix("/other")
    step.method = "PUT"
    assert not evaluate_autonomy(pack, suite).allowed
    suite.teardown_steps = [step.model_copy(deep=True)]
    original = evaluate_autonomy(pack, suite)
    step.form_body["page"] = 2
    changed = evaluate_autonomy(pack, suite, approved_template_hashes={original.template_hash})
    assert not changed.allowed and changed.template_hash != original.template_hash
    suite.teardown_steps[0].url += "/rollback"
    assert evaluate_autonomy(pack, suite).template_hash != changed.template_hash


@pytest.mark.parametrize(("variant", "expected", "requests"), [
    ("one_visible", "PASS", 2), ("unknown", "BLOCKED", 2), ("over_limit", "BLOCKED", 2),
    ("untrusted_nav", "BLOCKED", 0), ("login_redirect", "BLOCKED", 1), ("no_nav", "BLOCKED", 1),
    ("denied", "BLOCKED", 1), ("login_form", "BLOCKED", 2), ("menu_redirect", "BLOCKED", 2),
    ("business_error", "FAIL", 2), ("empty", "FAIL", 2),
])
def test_role_intersection_and_no_fallback(pack, monkeypatch, tmp_path, variant, expected, requests):
    monkeypatch.setenv("SPORTS_ADMIN_COOKIE", "session=mock-role-cookie")
    suite = pack.suites["admin-66-menus"].model_copy(deep=True)
    cfg = suite.steps[0].patrol_config
    item = cfg.menus[0]
    item.api_probe, item.api_method = "/other", "POST"
    if variant == "untrusted_nav":
        cfg.nav_api_url = "https://another.invalid/nav"
    cfg.max_menus = 1 if variant == "over_limit" else 80
    calls = []

    def handler(req):
        calls.append(req.url.path)
        assert req.method == "GET" and req.url.path in {"/nav", item.path}
        assert req.headers["Cookie"] == "session=mock-role-cookie"
        assert req.headers["Referer"].endswith("/main")
        if req.url.path == "/nav":
            if variant == "no_nav":
                return httpx.Response(200, text="<html>Sign in</html>")
            if variant == "login_redirect":
                return httpx.Response(302, headers={"Location": "/login"})
            links = [{"name": item.menu_name, "path": item.path[1:]}, {"name": "duplicate", "path": item.path}]
            if variant == "unknown":
                for href in ("//another.invalid", "/unknown", item.path + "?code=never-store", "/logout"):
                    links.append({"name": "unapproved", "href": href})
            if variant == "over_limit":
                links.append({"name": "other", "url": cfg.menus[1].path})
            return httpx.Response(200, json={"success": variant != "denied", "data": {
                "title": "root", "child": [{"title": item.domain_name, "items": links}],
            }})
        if variant == "login_form":
            return httpx.Response(200, text='<form><input TYPE="password"></form>')
        if variant == "menu_redirect":
            return httpx.Response(302, headers={"Location": "https://another.invalid"})
        if variant == "business_error":
            return httpx.Response(200, json={"code": 0, "status": 500, "msg": "never-store"})
        return httpx.Response(200, text="" if variant == "empty" else "<html>ok</html>")

    runner = DeclarativeScenarioRunner(
        artifacts_root=tmp_path,
        http_client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
    )
    result = runner.run_suite(pack, suite, run_id=variant)
    assert result.outcome == expected
    assert len(calls) == requests and result.summary["auth_cleanup"] == []
    detail = result.cases[0]["detail"]
    assert detail["skipped_menus"] == {"unknown": 4, "over_limit": 1}.get(variant, 0)
    for art in result.artifacts:
        assert "never-store" not in Path(art["path"]).read_text(encoding="utf-8")


@pytest.mark.parametrize(("variant", "outcome"), [
    ("expired", "PASS"), ("still_logged_in", "BLOCKED"), ("redirect_elsewhere", "BLOCKED"),
    ("logout_failed", "BLOCKED"), ("teardown_failed", "FAIL"),
])
def test_owned_session_and_teardown_evidence(pack, tmp_path, monkeypatch, variant, outcome):
    monkeypatch.setenv("SPORTS_ADMIN_COOKIE", "session=mock-initial")
    pack = pack.model_copy(deep=True)
    pack.auth_profiles["admin_test"].login_url = "${env.admin_url}/login"
    suite = pack.suites["admin-66-menus"].model_copy(deep=True)
    suite.steps = [StepSpec(
        id="READ", title="read", kind="http", auth_profile="admin_test", url="${env.admin_url}/read",
        assertions=[{"kind": "status_in", "expected": [200]}],
    )]
    if variant == "teardown_failed":
        suite.teardown_steps = [suite.steps[0].model_copy(update={"id": "REVERT", "url": "${env.admin_url}/undo"})]

    def handler(req):
        path = req.url.path
        if path == "/login":
            return httpx.Response(200, headers={"Set-Cookie": "session=mock-owned"}, json={"success": True})
        if path == "/logout":
            return httpx.Response(500 if variant == "logout_failed" else 302,
                                  headers={"Location": "/login", "Set-Cookie": "session=mock-cleared"})
        if path == "/nav":
            assert req.headers["Cookie"] == "session=mock-owned"
            if variant == "still_logged_in":
                return httpx.Response(200, json={"items": [{}]})
            return httpx.Response(302, headers={"Location": "/other" if variant == "redirect_elsewhere" else "/login"})
        return httpx.Response(500 if path == "/undo" else 200, json={"status": 200})

    result = DeclarativeScenarioRunner(
        artifacts_root=tmp_path,
        http_client_factory=lambda t: httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
    ).run_suite(pack, suite, run_id=variant)
    assert result.passed_cases == 1
    assert result.outcome == outcome
    assert bool(result.summary["cleanup_errors"]) == (outcome != "PASS")
    assert result.summary["auth_cleanup"][0]["logout_verified"] == (outcome != "BLOCKED")
