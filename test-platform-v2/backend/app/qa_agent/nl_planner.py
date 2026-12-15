"""Natural-Language Task Planner for the Senior QA AI Agent (/tasks one-sentence dispatch)."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.qa_agent.risk_policy import compute_effective_risk
from app.qa_agent.schema import ProjectPackConfig
from app.qa_agent.verification.planning import business_plan, dependency_steps, outside_product
from app.services import ai_client

_NL_PLANNER_PROMPT = """你是一名资深测试工程师 AI Agent 的任务调度大脑。
用户会用一句话描述测试需求（例如“冒烟测试首页和核心接口”、“巡检9个镜像站和广告合规”、“探索一下篮球页面有没有报错”、“测试收藏写后回滚”）。
你会收到当前项目配置包（Project Pack）中所有可用声明式套件（suites）和环境地址。

请严格只输出一个 JSON 对象：
{
  "intent": "run_suites | explore | hybrid",
  "summary": "<一句话中文执行计划摘要>",
  "plan_steps": ["步骤1：...", "步骤2：..."],
  "selected_suite_ids": ["<必须来自可用套件列表中的 suite_id>"],
  "explore_url": "<仅当需要 AI 探索页面时填写，否则为空字符串>",
  "explore_max_pages": 5,
  "risk_level": "L0 | L1 | L2",
  "requires_confirm": false
}

规则：
1. 只能选择给定 suites 中真实存在的 suite_id，不得编造不存在的 suite_id。
2. 若用户要求“探索/逛页面/找未知问题/视觉检查新页面”，设置 intent="explore" 或 "hybrid"，并填入合法起始 URL。
3. 若选中了任意 L1 或 L2 套件，必须设置 risk_level="L1" 或 "L2"，且 requires_confirm=true。
"""


def _deterministic_nl_plan(pack: ProjectPackConfig, instruction: str) -> dict[str, Any]:
    text = (instruction or "").strip().lower()
    scoped = business_plan(pack, instruction)
    if scoped:
        return scoped
    available = {s.suite_id: s for s in pack.suites.values() if "local-mock-only" not in s.tags}
    if pack.slug == "cameltv-sports" and outside_product(text):
        available = {}
        text = ""
    selected: list[str] = []
    requested_steps: dict[str, list[str]] = {}
    review: list[str] = []
    explore_url = ""
    intent = "run_suites"

    keyword_map = [
        (("后台巡检", "巡检后台", "后台菜单", "菜单巡检", "admin-66-menus"), "admin-66-menus"),
        (("镜像", "多语言", "多站", "i18n", "rtl", "阿语"), "multi-site-i18n"),
        (("广告", "弹窗", "遮挡", "合规", "ads", "popunder"), "ads-compliance"),
        (("27个场景", "全场景", "全量回归"), "sports-extended-27"),
        (("冒烟", "smoke", "核心回归", "主链路"), "smoke-core"),
    ]
    for kws, sid in keyword_map:
        if sid in available and any(k in text for k in kws):
            if sid not in selected:
                selected.append(sid)
    for sid, suite in available.items():
        if sid.lower() in text and sid not in selected:
            selected.append(sid)
        if sid in selected or compute_effective_risk(pack, suite) != "L0":
            continue
        matched = {s.id for s in suite.steps if any(word.lower() in text for word in s.goals)}
        if matched:
            selected.append(sid)
            requested_steps[sid] = [s.id for s in dependency_steps(suite, matched)]
            if any(k in text for k in ("前东家", "转会", "排名", "积分榜", "技术统计")):
                review.append("资料查询仅提供相邻证据，仍需核实转会时点、排名或统计口径")

    if any(k in text for k in ("探索", "逛", "自由", "explore", "视觉", "白屏")):
        env_test = pack.environments.get("test")
        explore_url = (env_test.web_url if env_test else "") or ""
        if "篮球" in text and explore_url:
            explore_url = f"{explore_url.rstrip('/')}/basketball"
        elif "新闻" in text or "资讯" in text:
            if explore_url:
                explore_url = f"{explore_url.rstrip('/')}/q/news"
        intent = "hybrid" if selected else "explore"

    risks = [compute_effective_risk(pack, pack.suites[s]) for s in selected]
    risk = "L2" if "L2" in risks else ("L1" if "L1" in risks else "L0")
    steps = [f"执行声明式套件：{pack.suites[s].name}（{pack.suites[s].risk_level}）" for s in selected if s in pack.suites]
    if explore_url:
        steps.append(f"启动 AI 自主探索巡航：{explore_url}（最多 5 页）")
    for sid, ids in requested_steps.items():
        steps.append(f"只运行目标及依赖 {', '.join(ids)}，共 {len(ids)}/{len(available[sid].steps)} 步")
    steps.extend(review)
    return {
        "intent": intent,
        "summary": f"已为指令「{instruction[:40]}」规划目标和依赖" if steps else "没有匹配的可执行目标，请补充业务对象与预期",
        "coverage": "review" if not steps else ("partial" if review else "planned"),
        "review": review,
        "suite_steps": requested_steps,
        "plan_steps": steps,
        "selected_suite_ids": selected,
        "explore_url": explore_url,
        "explore_max_pages": 5,
        "risk_level": risk,
        "requires_confirm": risk != "L0",
        "ai_used": False,
    }


def plan_natural_language_task(
    db: Session | None,
    project_id: int,
    pack: ProjectPackConfig,
    *,
    instruction: str,
) -> dict[str, Any]:
    """Translate a one-sentence user prompt into a safe, executable QA Agent plan."""
    clean = (instruction or "").strip()
    if not clean:
        raise ValueError("请输入测试任务描述")

    fallback = _deterministic_nl_plan(pack, clean)
    if db is None or pack.slug == "cameltv-sports" or fallback.get("suite_steps"):
        return fallback

    catalog = [
        {
            "suite_id": s.suite_id,
            "name": s.name,
            "category": s.category,
            "risk_level": s.risk_level,
            "tags": s.tags,
            "description": s.description[:140],
        }
        for s in pack.suites.values()
        if s.suite_id in fallback["selected_suite_ids"]
    ]
    env_test = pack.environments.get("test")
    payload = {
        "pack_slug": pack.slug,
        "pack_name": pack.display_name,
        "test_web_url": env_test.web_url if env_test else "",
        "available_suites": catalog,
        "user_instruction": clean,
    }
    try:
        resp = ai_client.chat_completions_full(
            db,
            project_id,
            system_prompt=_NL_PLANNER_PROMPT,
            user_message=json.dumps(payload, ensure_ascii=False)[:14000],
            max_tokens=2048,
            temperature=0.1,
            json_mode=True,
        )
        parsed = ai_client.parse_json_object(resp["content"])
        valid_ids = list(dict.fromkeys(sid for sid in (parsed.get("selected_suite_ids") or []) if sid in fallback["selected_suite_ids"]))
        intent = str(parsed.get("intent") or "run_suites")
        explore_url = str(parsed.get("explore_url") or "").strip()
        if set(valid_ids) != set(fallback["selected_suite_ids"]) or explore_url != fallback["explore_url"]:
            return fallback
        risks = [pack.suites[s].risk_level for s in valid_ids]
        risk = "L2" if "L2" in risks else ("L1" if "L1" in risks else "L0")
        return {
            "intent": intent if intent in {"run_suites", "explore", "hybrid"} else ("hybrid" if (valid_ids and explore_url) else ("explore" if explore_url else "run_suites")),
            "summary": str(parsed.get("summary") or fallback["summary"]),
            "plan_steps": [str(x) for x in (parsed.get("plan_steps") or fallback["plan_steps"])][:8],
            "selected_suite_ids": valid_ids,
            "explore_url": explore_url,
            "explore_max_pages": max(1, min(15, int(parsed.get("explore_max_pages") or 5))),
            "risk_level": risk,
            "requires_confirm": risk != "L0",
            "ai_used": True,
            "model": resp.get("model_name", ""),
        }
    except Exception:
        return fallback
