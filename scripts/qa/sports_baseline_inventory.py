"""Audit sports coverage and produce NON-EXECUTABLE profile plans; never dispatch."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs/sports-qa/platform-baseline-catalog.json"
EFFECTS = {
    "READ_ONLY",
    "NEGATIVE_QUERY",
    "USER_SESSION",
    "ADMIN_READ_SESSION",
    "MEDIA_STREAM",
    "STATE_WRITE",
    "FINANCIAL_WRITE",
    "EXTERNAL_NAVIGATION",
    "TELEMETRY",
    "DEVICE",
}


def load_catalog(path=CATALOG):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_catalog(value)
    return value


def validate_catalog(value):
    if value.get("schema_version") != "1.0":
        raise ValueError("Unsupported catalog version")
    modules = {m["module_id"]: m for m in value["modules"]}
    if len(modules) != len(value["modules"]):
        raise ValueError("Duplicate module")
    baseline = json.loads(
        (ROOT / "docs/sports-qa/suite.test5-completion.json").read_text(encoding="utf8")
    )
    existing = {c["case_id"]: c for c in baseline["cases"]}
    expected_effect = {
        key: (
            "READ_ONLY"
            if key in {"S01", "S02", "S04", "S06", "S07", "S08", "S09", "S15"}
            else "NEGATIVE_QUERY"
            if key == "S03"
            else "USER_SESSION"
            if key in {"S05", "S10"}
            else "ADMIN_READ_SESSION"
        )
        for key in existing
    }
    seen = set()
    verified = set()
    for case in value["checks"]:
        key = case["case_id"]
        if key in seen or case["module_id"] not in modules:
            raise ValueError("Invalid check identity")
        seen.add(key)
        if (
            case["effect"] not in EFFECTS
            or not case["expected"]
            or not case["source_ref"]
        ):
            raise ValueError("Missing effect/oracle/source")
        if case["implementation_status"] == "LIVE_VERIFIED_TEST5":
            old = existing.get(case["existing_case_id"])
            if (
                old is None
                or key != old["case_id"]
                or case["title"] != old["title"]
                or case["source_ref"] != old["source_ref"]
            ):
                raise ValueError(
                    "New checks cannot inherit verification from the original 15"
                )
            if case["effect"] != expected_effect[key]:
                raise ValueError("Original 15 side-effect scope cannot be widened")
            verified.add(key)
        elif (
            case["implementation_status"] != "PLANNED"
            or case["existing_case_id"] is not None
        ):
            raise ValueError("Invalid planned check")
        if case["production_status"] not in {
            "CANDIDATE_NOT_AUTHORIZED",
            "EXCLUDED_FROM_PUBLIC_PRODUCTION",
        }:
            raise ValueError("No production verification exists")
        if (
            case["production_status"] == "CANDIDATE_NOT_AUTHORIZED"
            and case["effect"] != "READ_ONLY"
        ):
            raise ValueError(
                "Session/write/media checks cannot enter anonymous production"
            )
    if verified != set(existing):
        raise ValueError("Existing 15 must be retained exactly once")
    for item in value["contract_inventory"]:
        source = ROOT / item["file"]
        if (
            not source.resolve().is_relative_to(ROOT)
            or hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != item["sha256"]
        ):
            raise ValueError(
                "Contract snapshot changed; review and rebuild the inventory"
            )
    profile = value["profiles"]["production_public"]
    if (
        profile["origins"]
        or profile["schedule_enabled"]
        or profile["frequency"] is not None
        or profile["budget"] is not None
    ):
        raise ValueError("Production origins, cadence and budget are not authorized")


def contract_safety(method, path, description=""):
    # HTTP GET is not proof of a read-only operation. No result grants execution.
    if (
        re.search(
            r"(?:^|[/_-])(sync|refresh|start|stop|add|save|update|delete|del|remove|send|upload|withdraw|pay|recharge|login|logout|reset|test)",
            path,
            re.IGNORECASE,
        )
        or "测试" in description
    ):
        return "SIDE_EFFECT_OR_TEST_SIGNAL_REQUIRES_BLOCK"
    return (
        "READ_SEMANTICS_UNREVIEWED"
        if method.upper() in {"GET", "HEAD"}
        else "METHOD_AND_SEMANTICS_UNREVIEWED"
    )


def summary(value):
    verified = [
        c
        for c in value["checks"]
        if c["implementation_status"] == "LIVE_VERIFIED_TEST5"
    ]
    covered = {c["module_id"] for c in verified}
    warnings = []
    for item in value["contract_inventory"]:
        if item["status"] != "PARSED_NOT_SEMANTICALLY_REVIEWED":
            continue
        source = json.loads((ROOT / item["file"]).read_text(encoding="utf8"))
        for path, verbs in source.get("paths", {}).items():
            for method, op in verbs.items():
                if (
                    method.lower() == "get"
                    and contract_safety(method, path, str(op.get("summary") or ""))
                    == "SIDE_EFFECT_OR_TEST_SIGNAL_REQUIRES_BLOCK"
                ):
                    warnings.append(
                        {"source": item["file"], "method": "GET", "path": path}
                    )
    return {
        "module_groups": len(value["modules"]),
        "frontend_historical_groups": sum(
            m["surface"] == "frontend" for m in value["modules"]
        ),
        "admin_observed_groups": sum(m["surface"] == "admin" for m in value["modules"]),
        "admin_menu_entries": sum(
            len(m["coverage_units"])
            for m in value["modules"]
            if m["surface"] == "admin"
        ),
        "check_templates": len(value["checks"]),
        "live_verified_test5": len(verified),
        "planned": len(value["checks"]) - len(verified),
        "modules_with_partial_live_checks": len(covered),
        "fully_covered_modules": 0,
        "functional_coverage_percent": None,
        "production_verified": 0,
        "get_operations_with_side_effect_signals": warnings,
        "unusable_contracts": [
            x
            for x in value["contract_inventory"]
            if x["status"] in {"INVALID_JSON", "NO_OPERATIONS"}
        ],
    }


def profile_plan(value, profile):
    modules = {m["module_id"]: m for m in value["modules"]}

    def selected(c):
        if profile == "production_public":
            return (
                c["effect"] == "READ_ONLY"
                and c["production_status"] == "CANDIDATE_NOT_AUTHORIZED"
                and modules[c["module_id"]]["surface"] == "frontend"
            )
        if profile == "daily_test5":
            return c["effect"] in {
                "READ_ONLY",
                "NEGATIVE_QUERY",
                "USER_SESSION",
                "ADMIN_READ_SESSION",
                "MEDIA_STREAM",
            }
        return c["effect"] != "DEVICE"

    cases = [c for c in value["checks"] if selected(c)]
    return {
        "kind": "NON_EXECUTABLE_BASELINE_PLAN",
        "profile": profile,
        "workflow_created": False,
        "schedule_created": False,
        "execution_ready": False,
        "check_ids": [c["case_id"] for c in cases],
        "pending_implementation": [
            c["case_id"]
            for c in cases
            if c["implementation_status"] != "LIVE_VERIFIED_TEST5"
        ],
        "withheld": [
            {"check_id": c["case_id"], "effect": c["effect"]}
            for c in value["checks"]
            if not selected(c)
        ],
        "production_origins": [],
        "production_backend_support": "PRODUCTION_DENIED remains; separate production read-only mode is not implemented",
        "note": "Only original 15 have Test5 runtime verification; this plan must not be imported or counted as a passing suite",
    }


def markdown(value):
    info = summary(value)
    by_module = {m["module_id"]: [] for m in value["modules"]}
    for c in value["checks"]:
        by_module[c["module_id"]].append(c)
    lines = [
        "# 体育全平台基线覆盖账本与扩充路线",
        "",
        "这是覆盖盘点和开发资产，不是已跑通的全平台套件。T13/T15/T16尚未展开；T14只有单账号生命周期，其余未展开。当前唯一真实验证的执行基线仍为原15项。",
        "",
        f"已知范围：{info['frontend_historical_groups']}个前端候选模块（旧站点报告，待当前Test5复核）、{info['admin_observed_groups']}个本轮Test5后台菜单域、{info['admin_menu_entries']}个菜单条目；共{info['check_templates']}项检查模板，其中15项已实现验证、104项待接入。后台按菜单参数展开后实际用例数可能更多，不能用模板数代替功能覆盖率。",
        "",
        "现有15项只在7个模块域有部分检查，完整模块覆盖数0；不计算全平台覆盖百分比。后台菜单出现不等于其功能通过；历史站点页面也不能直接当成当前产品行为。",
        "",
        "## 三套基线",
        "",
        "| 基线 | 用途 | 当前状态 |",
        "| --- | --- | --- |",
        "| Test5日常回归 | 核心用户链路、公开数据、专用账号读取及后台配置映射；按模块拆套件 | 原15项可执行，扩充项待开发/冻结/批准 |",
        "| Test5提测回归 | 上述加状态变化、权限、异常、恢复；涉及写入必须有隔离资源和业务规则 | 写操作仍需T14，金融/奖励须明确Sandbox |",
        "| 生产公开只读巡检 | 独立生产目标、匿名只读、限频/预算、第三方请求约束、故障分级 | 未实现/未授权/未启用；现有后端PRODUCTION_DENIED保持 |",
        "",
        "生产后台若需监测，另行配置真正的专用读取身份及授权；不自动复用Test5运营账号。生产巡检不包括注册/短信/反馈提交、收藏修改、下注/预测提交、充值提现、奖励发放、广告点击、推流/缓存刷新等副作用。",
        "",
        "## 模块缺口",
        "",
        "| 模块 | 来源可信度 | 当前真实检查 | 待接入模板 | 菜单/范围 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for m in value["modules"]:
        current = [
            c["case_id"]
            for c in by_module[m["module_id"]]
            if c["implementation_status"] == "LIVE_VERIFIED_TEST5"
        ]
        lines.append(
            f"| {m['module_id']} {m['name']} | {'本轮后台菜单证据' if m['surface'] == 'admin' else '旧报告，待现站复核'} | {', '.join(current) or '无'} | {sum(c['implementation_status'] == 'PLANNED' for c in by_module[m['module_id']])} | {'、'.join(m['coverage_units'])} |"
        )
    lines += [
        "",
        "## 检查模板明细",
        "",
        "所有新增预期仍须对照当前页面/API及业务规则确认；跨端一致只证明一致，不证明数据源本身正确。只看HTTP200、页面打开或菜单可见不能判功能覆盖。",
        "",
        "| ID | 检查点 | 预期/数据要求 | 副作用分类 | 状态 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for c in value["checks"]:
        lines.append(
            "| "
            + " | ".join(
                str(x).replace("|", "/").replace("\n", " ")
                for x in [
                    c["case_id"],
                    c["title"],
                    c["expected"],
                    c["effect"],
                    c["implementation_status"],
                ]
            )
            + " |"
        )
    lines += [
        "",
        "## 开发顺序与交付门槛",
        "",
        "1. 复核当前Test5页面及后台菜单，补齐接口契约和业务预期；冻结模块、子功能、球类、语种、角色及数据维度。",
        "2. 优先接入赛事全状态/足球篮球、联赛球队球员、回放、资讯分类投放、搜索球员、FAQ及多语言；实体每轮发现后固定，保留合法空态和真实失败。",
        "3. 逐后台菜单接入列表/筛选/详情及前台配置映射，专用账号每次退出。需要修改和恢复的部分单列T14，不混入只读回归。",
        "4. 各模块分别受控检查、冻结并人工批准、真实运行，再组合日常/提测基线；报告展示模块和检查点缺口，不把未实现项从覆盖分母消失。",
        "5. Test5基线稳定后实现单独生产只读通道、目标及频率预算授权、监控流量约束、空数据分级、证据脱敏与暂停机制；先小范围验证再配置定时。当前不启动生产任务。",
        "",
        "T13在真实变更来源具备后利用此模块账本选择回归；T15仍需原生设备；T16只输出有旧失败/差异/依赖回归证明的修复候选，不能自行修改业务断言。",
        "",
        "## 已发现的资产问题",
        "",
        f"有{len(info['unusable_contracts'])}份契约快照无可用操作或不是有效JSON，其中admin-service.openapi.json无效；必须补齐，不能宣称后台接口资产完整。",
        f"静态检查发现{len(info['get_operations_with_side_effect_signals'])}个GET操作带同步/刷新/测试/鉴权等副作用信号。HTTP GET不是生产只读证明，所有新接口仍需逐项语义复核。",
        "",
        "现有S09关于Test5搜索比赛模块跳转指向生产的已知问题继续遵守：不把该跳转加入默认执行或自动判通过。无进行中比赛时赛事依赖项阻塞，其余独立检查继续；缺夹具、缺权限、未实现和产品失败分别记录。",
        "",
        "来源：F:/CamelTv/doc/camel1tv-线上站点探索报告与测试方案.md（2026-08历史探索）；本轮S11 DOM证据c6d4036a-c6d0-4e95-b2c0-7c456ed0fd06；原15项冻结套件；仓库Test5 OpenAPI快照。未读取或复制账号密码，未访问生产，未新增Workflow或周期授权。",
    ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        choices=["daily_test5", "release_test5", "production_public"],
        default="daily_test5",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "artifacts/sports-qa"):
        parser.error("Output must stay inside sports artifacts")
    value = load_catalog()
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage-summary.json").write_text(
        json.dumps(summary(value), ensure_ascii=False, indent=2), encoding="utf8"
    )
    (out / (args.profile + "-plan.json")).write_text(
        json.dumps(profile_plan(value, args.profile), ensure_ascii=False, indent=2),
        encoding="utf8",
    )
    (out / "全平台基线覆盖账本.md").write_text(markdown(value), encoding="utf8")
    print(
        json.dumps(
            {
                "templates": len(value["checks"]),
                "verified_test5": 15,
                "production_verified": 0,
                "profile": args.profile,
                "execution_ready": False,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
