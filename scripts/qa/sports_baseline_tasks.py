"""Compile the coverage ledger into development tickets and existing runnable suites.

Offline only: no credentials, imports into the platform, approvals or dispatch.
New scenarios are implementation tickets, never placeholder passing test nodes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.qa.sports_baseline_inventory import CATALOG, load_catalog

BASELINE = ROOT / "docs/sports-qa/suite.test5-completion.json"
IMPLEMENTATION = ROOT / "docs/sports-qa/public-read-implementation.json"
CONTEXT_IMPLEMENTATION = ROOT / "docs/sports-qa/context-read-implementation.json"
NAVIGATION_IMPLEMENTATION = ROOT / "docs/sports-qa/navigation-implementation.json"
ENTITY_PAGES_IMPLEMENTATION = ROOT / "docs/sports-qa/entity-pages-implementation.json"
DEFAULT_OUTPUT = ROOT / "docs/sports-qa/executable-baselines"
PRIORITY_MODULES = {"M01", "M02", "M03", "M04", "M06", "M09", "A06", "A07", "A08"}
RESTRICTED = {
    "STATE_WRITE",
    "FINANCIAL_WRITE",
    "EXTERNAL_NAVIGATION",
    "TELEMETRY",
    "DEVICE",
    "MEDIA_STREAM",
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def dump(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def implementation_ticket(case, module):
    """Each admin template has independent leaf-level acceptance, not menu presence."""
    identity = case["case_id"]
    units = (
        module["coverage_units"] if module["surface"] == "admin" else [case["title"]]
    )
    prerequisites = ["FOUNDATION-CONTRACT", "FOUNDATION-DATA"]
    if case["effect"] in {"USER_SESSION", "ADMIN_READ_SESSION"}:
        prerequisites.append("FOUNDATION-SESSION")
    if case["effect"] in RESTRICTED:
        prerequisites.append("FOUNDATION-ISOLATION")
    first = f"REG-{module['module_id']}-01"
    if identity != first:
        prerequisites.append("DEV-" + first)
    acceptance = [
        case["expected"],
        "预期来源核实到当前Test5；HTTP200、菜单出现或截图存在均不能单独判业务通过。",
        "缺数据/权限/未实现分别记录BLOCKED，实际不符记录FAIL；不删除失败或自动重试冲绿。",
        "完成受控测试后生成模块草稿，由人批准冻结范围后真实运行，导出首轮结果与脱敏证据。",
    ]
    if module["surface"] == "admin":
        acceptance.append(
            "每个菜单逐一取证，配置/列表/详情以同一记录ID核对；zz账号正常登录后finally退出并验证。"
        )
    if module["module_id"] == "M04" or module["module_id"] == "A06":
        acceptance.append(
            "资讯按实际node、后台news站点配置、球类及语言映射；不把跨站点或不同记录当一致。"
        )
    if module["module_id"] == "M06":
        acceptance.append(
            "校验联赛、球队、资讯等结果；保留Test5比赛跳转生产的已知排除，不点击比赛跳转。"
        )
    if module["module_id"] in {"M02", "M03"}:
        acceptance.append(
            "每轮发现符合条件的实体后固定ID；赛事按状态/足球篮球独立取样，不回退到过期固定场次。"
        )
    if case["effect"] in RESTRICTED:
        acceptance.append(
            "先明确隔离资源、流量/副作用边界和恢复证明；未具备时不得进入默认日常基线或生产。"
        )
    return {
        "task_id": "DEV-" + identity,
        "module_id": module["module_id"],
        "title": case["title"],
        "priority": "P2"
        if case["effect"] in RESTRICTED
        else "P0"
        if module["module_id"] in PRIORITY_MODULES
        else "P1",
        "state": "NOT_STARTED",
        "kind": "IMPLEMENTATION_TASK_NOT_A_TEST",
        "execution_ready": False,
        "effect": case["effect"],
        "depends_on": prerequisites,
        "source_ref": case["source_ref"],
        "oracle_status": case["oracle_status"],
        "data_strategy": case["data_strategy"],
        "steps": [
            "逐范围复核当前页面路由、调用接口、字段和业务预期；登记只读语义，禁止仅按GET放行。",
            "实现每轮数据发现、同轮固定实体及空态判定；记录选取依据，不携带静态过期ID。",
            "接入现有体育执行器与报告，加入必需断言、错误阶段、请求响应或截图Trace。",
            "补齐成功、业务失败、缺夹具及清理失败验证；产出模块套件和真实首轮证据。",
        ],
        "acceptance": acceptance,
        "subchecks": [
            {
                "check_id": f"{identity}-U{n:02}",
                "scope": unit,
                "state": "NOT_IMPLEMENTED",
                "expected": case["expected"],
            }
            for n, unit in enumerate(units, 1)
        ],
        "deliverables": [
            "可复核的接口/页面契约",
            "执行器与断言及受控测试",
            "模块套件JSON",
            "真实结果及失败证据索引",
        ],
    }


def build_bundle(catalog):
    baseline = json.loads(BASELINE.read_text(encoding="utf8"))
    existing = {c["case_id"]: c for c in baseline["cases"]}
    modules = {m["module_id"]: m for m in catalog["modules"]}
    implementation = json.loads(IMPLEMENTATION.read_text(encoding="utf8"))
    if implementation["suite_file"] != "docs/sports-qa/suite.test5-public-reads.json":
        raise ValueError("Unexpected partial implementation suite")
    partial_suite = json.loads(
        (ROOT / implementation["suite_file"]).read_text(encoding="utf8")
    )
    if implementation["production_enabled"] or {
        c["case_id"] for c in partial_suite["cases"]
    } != {s["case_id"] for s in implementation["slices"]}:
        raise ValueError(
            "Partial implementation manifest does not match its draft suite"
        )
    context = json.loads(CONTEXT_IMPLEMENTATION.read_text(encoding="utf8"))
    if (
        context["suite_file"] != "docs/sports-qa/suite.test5-context.json"
        or context["production_enabled"]
    ):
        raise ValueError("Unexpected context implementation scope")
    context_suite = json.loads(
        (ROOT / context["suite_file"]).read_text(encoding="utf8")
    )
    if {c["case_id"] for c in context_suite["cases"]} != {
        s["case_id"] for s in context["slices"]
    }:
        raise ValueError("Context slices do not match the draft suite")
    implementation["slices"] += context["slices"]
    implementation["context_suite_file"] = context["suite_file"]
    navigation = json.loads(NAVIGATION_IMPLEMENTATION.read_text(encoding="utf8"))
    if navigation["suite_file"] not in {
        "docs/sports-qa/suite.test5-navigation.json", "docs/sports-qa/suite.test5-navigation-v2.json",
    } or navigation["production_enabled"]:
        raise ValueError("Unexpected navigation implementation scope")
    navigation_suite = json.loads((ROOT / navigation["suite_file"]).read_text(encoding="utf8"))
    if {c["case_id"] for c in navigation_suite["cases"]} != {s["case_id"] for s in navigation["slices"]}:
        raise ValueError("Navigation slices do not match their draft suite")
    implementation["slices"] += navigation["slices"]
    implementation["navigation_suite_file"] = navigation["suite_file"]
    implementation["navigation_combined_suite_file"] = navigation["combined_suite_file"]
    entity_pages = json.loads(ENTITY_PAGES_IMPLEMENTATION.read_text(encoding="utf8"))
    if entity_pages["suite_file"] != "docs/sports-qa/suite.test5-entity-pages.json" or entity_pages["production_enabled"]:
        raise ValueError("Unexpected entity page implementation scope")
    entity_suite = json.loads((ROOT / entity_pages["suite_file"]).read_text(encoding="utf8"))
    if {case["case_id"] for case in entity_suite["cases"]} != {s["case_id"] for s in entity_pages["slices"]}:
        raise ValueError("Entity page slices do not match their draft suite")
    implementation["slices"] += entity_pages["slices"]
    implementation["entity_pages_suite_file"] = entity_pages["suite_file"]
    implementation["status"] = (
        "PARTIAL_SLICES_LIVE_VERIFIED_TEST5"
        if all(s["state"] == "LIVE_VERIFIED_TEST5" for s in implementation["slices"])
        else "MIXED_LIVE_VERIFIED_AND_PENDING_SLICES"
    )
    suites = {"daily-test5.json": deepcopy(baseline)}
    tickets = []
    foundation = [
        (
            "FOUNDATION-CONTRACT",
            "复核当前页面和接口契约",
            [],
            "补齐后台无效OpenAPI，按菜单核实路由/字段/预期；带副作用信号的GET不放行。",
        ),
        (
            "FOUNDATION-DATA",
            "通用每轮数据发现与维度清单",
            ["FOUNDATION-CONTRACT"],
            "按模块、球类、站点node、语言、状态独立发现并固定实体；有效空态与缺夹具分开。",
        ),
        (
            "FOUNDATION-SESSION",
            "扩充账号生命周期验证",
            [],
            "复用已有Test5前端/运营账号登录退出；逐新增模块验证退出和互斥，不要求额外只读账号。",
        ),
        (
            "FOUNDATION-ISOLATION",
            "T14写入与副作用隔离",
            ["ACCEPT-DAILY"],
            "为写入、金融、媒体、遥测和外链分别明确隔离数据、预算、授权及恢复；无证明保持阻塞。",
        ),
        (
            "FOUNDATION-PRODUCTION",
            "独立生产公开只读执行通道",
            ["ACCEPT-DAILY"],
            "实现生产专属目标、接口语义白名单、流量预算、第三方约束、脱敏、暂停与故障分级；另行人工授权。",
        ),
    ]
    for key, title, deps, expected in foundation:
        tickets.append(
            {
                "task_id": key,
                "title": title,
                "kind": "FOUNDATION",
                "state": "NOT_STARTED",
                "depends_on": deps,
                "acceptance": [expected],
            }
        )
    for case in catalog["checks"]:
        if case["implementation_status"] == "PLANNED":
            ticket = implementation_ticket(case, modules[case["module_id"]])
            slices = [
                s
                for s in implementation["slices"]
                if case["case_id"] in s["parent_templates"]
            ]
            if slices:
                ticket.update(state="IN_PROGRESS", implementation_slices=slices)
            tickets.append(ticket)
    # Isolated module suites retain original node definitions, oracles and IDs.
    for mid in modules:
        ids = {
            c["case_id"]
            for c in catalog["checks"]
            if c["module_id"] == mid and c["case_id"] in existing
        }
        if not ids:
            continue
        # Close cross-case dependencies and comparisons rather than silently drop them.
        while True:
            before = set(ids)
            for key in list(ids):
                ids.update(existing[key]["node"].get("depends_on", []))
            for rule in baseline.get("consistency_rules", []):
                if {rule["left_case"], rule["right_case"]} & ids:
                    ids.update([rule["left_case"], rule["right_case"]])
            if ids == before:
                break
        suite = deepcopy(baseline)
        suite["name"] = f"体育Test5模块 {mid}：{modules[mid]['name']}（现有已实现范围）"
        suite["cases"] = [c for c in suite["cases"] if c["case_id"] in ids]
        suite["consistency_rules"] = [
            r for r in suite.get("consistency_rules", []) if r["left_case"] in ids
        ]
        if "${SPORTS_MATCH:" not in dump(suite["cases"]):
            suite.pop("match_selection", None)
        suites[f"module-{mid.lower()}-test5.json"] = suite
    # Separate profile gates: production never becomes a SportsSuiteIn asset here.
    reads = [
        t["task_id"]
        for t in tickets
        if t.get("kind") == "IMPLEMENTATION_TASK_NOT_A_TEST"
        and t["effect"] not in RESTRICTED
    ]
    restricted = [
        t["task_id"]
        for t in tickets
        if t.get("kind") == "IMPLEMENTATION_TASK_NOT_A_TEST"
        and t["effect"] in RESTRICTED
    ]
    tickets += [
        {
            "task_id": "ACCEPT-DAILY",
            "title": "组装扩充日常Test5基线",
            "state": "NOT_STARTED",
            "kind": "PROFILE_ACCEPTANCE",
            "depends_on": reads,
            "acceptance": [
                "所有纳入项有真实证据；球类、状态、站点和菜单缺口可见；人工批准后完成三轮及取消/恢复检查。"
            ],
        },
        {
            "task_id": "ACCEPT-RELEASE",
            "title": "组装提测基线",
            "state": "NOT_STARTED",
            "kind": "PROFILE_ACCEPTANCE",
            "depends_on": ["ACCEPT-DAILY", *restricted],
            "acceptance": [
                "状态修改、资金及恢复均具隔离证明；设备项独立验收，不混入浏览器通过数。"
            ],
        },
        {
            "task_id": "ACCEPT-PRODUCTION",
            "title": "生产只读小范围与定时验收",
            "state": "NOT_STARTED",
            "kind": "PROFILE_ACCEPTANCE",
            "depends_on": ["FOUNDATION-PRODUCTION"],
            "acceptance": [
                "人在页面核对目标、频率、预算并批准后小范围真实验证；未批准前不创建生产定时任务。"
            ],
        },
    ]
    tasks = {
        "schema_version": "1.0",
        "kind": "SPORTS_BASELINE_DEVELOPMENT_TASKS",
        "production_enabled": False,
        "auto_approve": False,
        "implementation_templates": len(reads) + len(restricted),
        "expanded_new_subchecks": sum(len(t.get("subchecks", [])) for t in tickets),
        "tasks": tickets,
        "new_implementation_slices": implementation,
        "existing_runnable_suites": [
            {
                "file": name,
                "case_ids": [c["case_id"] for c in suite["cases"]],
                "requires_fresh_human_approval": True,
            }
            for name, suite in suites.items()
        ],
    }
    validate_tasks(tasks)
    return tasks, suites


def validate_tasks(value):
    by_id = {t["task_id"]: t for t in value["tasks"]}
    if len(by_id) != len(value["tasks"]):
        raise ValueError("Duplicate task ID")
    done, visiting = set(), set()

    def visit(key):
        if key not in by_id:
            raise ValueError("Unknown dependency: " + key)
        if key in visiting:
            raise ValueError("Cyclic task dependencies")
        if key in done:
            return
        visiting.add(key)
        for dependency in by_id[key]["depends_on"]:
            visit(dependency)
        visiting.remove(key)
        done.add(key)

    for key in by_id:
        visit(key)


def task_markdown(tasks):
    lines = [
        "# 体育基线开发任务单",
        "",
        "这是可领取的开发任务及现有回归套件，不代表104项新模板已经自动化或真实通过。",
        "",
        "## 执行顺序",
        "",
        "1. 先完成FOUNDATION-CONTRACT和FOUNDATION-DATA；已有账号退出能力复用并针对新模块补验证。",
        "2. P0：赛事/联赛球队球员、资讯node站点球类、搜索及FAQ，随后补直播/运营配置和其他P1模块。",
        "3. 每模块完成执行器、断言、数据选择、受控测试和套件草稿；人批准后真实执行，保留失败。",
        "4. ACCEPT-DAILY统一验收后，推进隔离写入/提测以及独立生产通道；生产定时仍未启用。",
        "",
        f"新增{tasks['implementation_templates']}项模板展开为{tasks['expanded_new_subchecks']}个待完整验收检查点；同一模板的每个后台菜单单独验收。局部片段的真实验证状态及Session证据见下列任务；父任务的完整缺口不算通过。",
        "",
        "## 可直接导入的现有套件",
        "",
        "这些套件仅包含原15项执行逻辑。导入后是草稿，旧批准不继承；模块套件用于定位和独立开发，全部合计仍是15项独立检查。",
        "",
    ]
    for suite in tasks["existing_runnable_suites"]:
        lines.append(
            f"- [{suite['file']}]({suite['file']})：{', '.join(suite['case_ids'])}"
        )
    lines += [
        "",
        "新增套件：[4项公开只读检查](../suite.test5-public-reads.json)，已单独真实验证；不代表完整模块通过，重新导入仍不继承批准。",
        "本批：[5项上下文与FAQ](../suite.test5-context.json)及[合并24项](../suite.test5-expanded-24.json)，真实执行及失败说明见[本批说明](../赛季阵容统计与FAQ执行说明.md)。合并24项包含原15项和先前4项，不重复计覆盖；审批状态以本机对应冻结记录为准。",
        "本批：[首页导航3项](../suite.test5-navigation.json)及[整合27项](../suite.test5-expanded-27.json)，原24项逐条保留；批准与真实执行结果见[导航说明](../Trace采集与首页导航执行说明.md)。B11只验证用户端球类状态及链接，API对照与全部目标页面仍待补。",
        "用户确认后的[B11/B12两项](../suite.test5-navigation-fixes-v2.json)已批准并真实2/2通过；[导航3项v2](../suite.test5-navigation-v2.json)与[整合27项v2](../suite.test5-expanded-27-v2.json)是组合草稿，未继承批准或宣称整套已跑。旧失败记录保留，详情见[修订说明](../篮球与运营导航修订说明.md)。",
        "下一批[实体页面3项](../suite.test5-entity-pages.json)及[组合30项](../suite.test5-expanded-30.json)为候选草稿。每轮目录与可见入口取交集再固定实体；联赛只观察同名页面，不假称页面ID或完整赛季上下文。当前Test5目录404、首页无数据，未真实验收或继承批准。",
        "",
        "## 新基线开发任务",
        "",
    ]
    for task in tasks["tasks"]:
        lines += [
            f"### {task['task_id']} — {task['title']}",
            "",
            f"状态：{'进行中（局部片段状态见下；完整范围待补）' if task['state'] == 'IN_PROGRESS' else '未开始'}；优先级：{task.get('priority', '门槛任务')}；前置：{', '.join(task['depends_on']) or '无'}。",
            "",
        ]
        for partial in task.get("implementation_slices", []):
            lines += [
                f"片段 {partial['case_id']}（{partial['state']}）：{partial['scope']}。",
                "",
            ]
        if task.get("data_strategy"):
            lines += [
                "数据：" + task["data_strategy"],
                "",
                "范围：" + "、".join(c["scope"] for c in task["subchecks"]),
                "",
                "实施步骤：",
                "",
            ]
            lines += [f"{i}. {s}" for i, s in enumerate(task["steps"], 1)]
            lines += ["", "来源：" + task["source_ref"], ""]
        lines += ["验收：", "", *["- " + s for s in task["acceptance"]], ""]
    return "\n".join(lines)


def bundle_files():
    catalog = load_catalog()
    tasks, suites = build_bundle(catalog)
    files = {
        **{name: dump(suite) for name, suite in suites.items()},
        "development-tasks.json": dump(tasks),
        "开发任务单.md": task_markdown(tasks),
    }
    manifest = {
        "kind": "SPORTS_BASELINE_ASSET_MANIFEST",
        "schema_version": "1.0",
        "source_hash_normalization": "UTF8_TEXT_LF",
        "catalog_sha256": digest(CATALOG),
        "baseline_sha256": digest(BASELINE),
        "partial_implementation_sha256": digest(IMPLEMENTATION),
        "context_implementation_sha256": digest(CONTEXT_IMPLEMENTATION),
        "navigation_implementation_sha256": digest(NAVIGATION_IMPLEMENTATION),
        "navigation_suite_sha256": digest(ROOT / tasks["new_implementation_slices"]["navigation_suite_file"]),
        "navigation_combined_suite_sha256": digest(ROOT / tasks["new_implementation_slices"]["navigation_combined_suite_file"]),
        "navigation_fixes_v2_sha256": digest(ROOT / "docs/sports-qa/suite.test5-navigation-fixes-v2.json"),
        "navigation_combined_v2_sha256": digest(ROOT / "docs/sports-qa/suite.test5-expanded-27-v2.json"),
        "entity_pages_implementation_sha256": digest(ENTITY_PAGES_IMPLEMENTATION),
        "entity_pages_suite_sha256": digest(ROOT / "docs/sports-qa/suite.test5-entity-pages.json"),
        "entity_pages_combined_sha256": digest(ROOT / "docs/sports-qa/suite.test5-expanded-30.json"),
        "context_suite_sha256": digest(
            ROOT / "docs/sports-qa/suite.test5-context.json"
        ),
        "combined_suite_sha256": digest(
            ROOT / "docs/sports-qa/suite.test5-expanded-24.json"
        ),
        "partial_suite_sha256": digest(
            ROOT / tasks["new_implementation_slices"]["suite_file"]
        ),
        "generator_sha256": digest(__file__),
        "files": {
            name: hashlib.sha256(content.encode("utf8")).hexdigest()
            for name, content in files.items()
        },
        "runnable_unique_cases": len(suites["daily-test5.json"]["cases"]),
        "new_live_verified_slices": sum(
            s["state"] == "LIVE_VERIFIED_TEST5"
            for s in tasks["new_implementation_slices"]["slices"]
        ),
        "pending_live_verification_slices": sum(
            s["state"] != "LIVE_VERIFIED_TEST5"
            for s in tasks["new_implementation_slices"]["slices"]
        ),
        "new_implementation_templates": tasks["implementation_templates"],
        "expanded_new_subchecks": tasks["expanded_new_subchecks"],
        "production_suite_created": False,
        "schedule_created": False,
        "approval_created": False,
    }
    files["manifest.json"] = dump(manifest)
    return files, manifest


def output_path(output):
    output = Path(output).resolve()
    if output != DEFAULT_OUTPUT.resolve() and not output.is_relative_to(
        ROOT / "artifacts/sports-qa"
    ):
        raise ValueError(
            "Output must stay inside the sports bundle or sports artifacts"
        )
    return output


def write_bundle(output):
    output = output_path(output)
    files, manifest = bundle_files()
    if any(
        (output / name).is_symlink()
        or not (output / name).resolve().is_relative_to(output)
        for name in files
    ):
        raise ValueError("Bundle file must stay inside output directory")
    output.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (output / name).write_bytes(text.encode("utf8"))
    return manifest


def check_bundle(output):
    output = output_path(output)
    files, manifest = bundle_files()
    for name, expected in files.items():
        file = output / name
        if (
            file.is_symlink()
            or not file.resolve().is_relative_to(output)
            or not file.is_file()
            or file.read_bytes() != expected.encode("utf8")
        ):
            raise ValueError("Bundle missing or stale; regenerate: " + name)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify generated files against current sources without writing",
    )
    args = parser.parse_args()
    result = check_bundle(args.output) if args.check else write_bundle(args.output)
    print(
        dump(
            {
                key: result[key]
                for key in (
                    "runnable_unique_cases",
                    "new_live_verified_slices",
                    "new_implementation_templates",
                    "expanded_new_subchecks",
                    "production_suite_created",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
