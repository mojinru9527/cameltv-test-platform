"""Build the original S01-S15 plan from an explicitly frozen public fixture.

Creates a reviewable suite, never approves or launches it. Unavailable business
prerequisites remain explicit BLOCKED cases in the denominator of fifteen.
"""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path

API = "https://camel-test5.elelive.cn"
WEB = "https://camelive-g3-test5.elelive.cn"
ADMIN = "https://camel-admintest5.elelive.cn"
QUERY_URLS = [
    API + "/camel-service/ee/" + path
    for path in (
        "news/list_visible",
        "search/query",
        "search/hot",
        "search/recommend",
    )
]


def build(fixture: dict, environment_id=1) -> dict:
    cases = []
    match, article, feed = fixture["match"], fixture["article"], fixture["feed_record"]
    home_api = API + "/camel-service/ee/sports_live/home_match?day=" + fixture["day"]

    def assertion(key, kind, expected, **extra):
        return {
            "assertion_key": key,
            "type": kind,
            "expected": expected,
            "oracle_layer": "REQ",
            "oracle_ref": f"SPORTS-S01-S15:{fixture['version']}:{key}",
            "severity": "P0",
            **extra,
        }

    def api(key, title, path, assertions, **inputs):
        cases.append(
            {
                "case_id": key,
                "title": title,
                "platform": "api",
                "source_ref": f"体育原方案§4/{key}；Test5 OpenAPI与冻结数据{fixture['version']}",
                "node": {
                    "driver": "http",
                    "input": {"url": API + path, **inputs},
                    "assertions": [assertion("http", "http_status", 200), *assertions],
                },
            }
        )

    def page(
        key,
        title,
        platform,
        path,
        expected,
        *,
        actions=None,
        authenticated=False,
        blocked=None,
        **inputs,
    ):
        url = (ADMIN if platform == "admin" else WEB) + path
        data = {
            "url": url,
            "actions": actions
            or [{"type": "assert_text", "selector": "body", "expected": expected}],
            **inputs,
        }
        if authenticated:
            data["sports_storage_state"] = "${SECRET:SPORTS_ADMIN_STATE}"
        case = {
            "case_id": key,
            "title": title,
            "platform": platform,
            "source_ref": f"体育原方案§4/{key}；冻结数据{fixture['version']}",
            "node": {
                "driver": "playwright",
                "input": data,
                "assertions": [assertion("content", "text_contains", expected)],
            },
        }
        if blocked:
            case["blocked_reason"] = blocked
        cases.append(case)

    api(
        "S01",
        "赛事列表：日期、业务码及指定场次",
        home_api[len(API) :],
        [
            assertion("status", "jsonpath", 200, path="$.status"),
            assertion("day", "jsonpath", fixture["day"], path="$.data.today"),
            assertion(
                "identity", "jsonpath", match["id"], path=match["api_index"] + ".id"
            ),
        ],
    )
    api(
        "S02",
        "指定赛事详情：固定ID对应的赛况",
        "/camel-service/ee/sports_live/football/match/detail_live?matchId="
        + fixture.get("detail_match_id", match["id"]),
        [
            assertion("status", "jsonpath", 200, path="$.status"),
            assertion(
                "identity",
                "jsonpath",
                fixture.get("detail_match_id", match["id"]),
                path="$.data.id",
            ),
        ],
    )
    api(
        "S03",
        "非法赛事日期按业务契约拒绝",
        "/camel-service/ee/sports_live/home_match?day=2026-12-03",
        [
            assertion("business_rejection", "jsonpath", 400, path="$.status"),
        ],
    )
    api(
        "S04",
        "资讯列表及同ID详情",
        "/camel-service/ee/news/list_visible",
        [
            assertion("list_id", "jsonpath", feed["id"], path="$.data.records[0].id"),
            assertion(
                "detail_same_entity",
                "jsonpath",
                True,
                path="$._sports_followup.matches",
            ),
        ],
        method="POST",
        json={"page": 1, "size": 10},
        read_followup={
            "url": API + "/camel-service/ee/news/get_visible?id=" + feed["id"],
            "expected_id": feed["id"],
            "expected_title": feed["title"],
        },
    )
    api(
        "S05",
        "测试账号有效与无效鉴权对照",
        "/account-service/ee/client/general",
        [
            assertion(
                "authenticated_identity",
                "jsonpath",
                "UNCONFIGURED",
                path="$.data.user_id",
            ),
        ],
    )
    cases[-1]["blocked_reason"] = (
        "AUTH_FIXTURE_MISSING: 未提供用户端专用账号、有效Token及鉴权端点预期；通用配置接口不能替代鉴权验收。"
    )
    page(
        "S06",
        "首页体育模块与指定赛事完成加载",
        "web",
        "/",
        match["home"],
        actions=[
            {"type": "assert_text", "selector": "body", "expected": "Football Today"},
            {"type": "assert_visible", "selector": f'a[href*="{match["id"]}"]'},
            {"type": "assert_text", "selector": "body", "expected": match["home"]},
        ],
    )
    page(
        "S07",
        "从赛事列表进入指定场次详情",
        "web",
        "/",
        match["home"],
        actions=[
            {"type": "assert_visible", "selector": f'a[href*="{match["id"]}"]'},
            {"type": "navigate", "url": WEB + match["path"]},
            {"type": "assert_url", "url": WEB + match["path"]},
            {"type": "assert_text", "selector": "body", "expected": match["home"]},
            {"type": "assert_text", "selector": "body", "expected": match["away"]},
        ],
    )
    page(
        "S08",
        "资讯列表到同一文章详情",
        "web",
        "/",
        article["title"],
        actions=[
            {
                "type": "assert_visible",
                "selector": 'a[href*="champions-league-matchday-preview-shakhtar-galatasaray-lask"]',
            },
            {"type": "navigate", "url": WEB + article["path"]},
            {"type": "assert_text", "selector": "h1", "expected": article["title"]},
        ],
    )
    page(
        "S09",
        "搜索固定球队并核对指定赛事结果",
        "web",
        "/search#q=" + fixture["search"]["keyword"] + "&f=home",
        fixture["search"]["keyword"],
        actions=[
            {
                "type": "wait_visible",
                "selector": f'a[href*="{fixture["search"]["match_id"]}"]',
            },
            {
                "type": "assert_text",
                "selector": "body",
                "expected": fixture["search"]["keyword"],
            },
        ],
    )
    page(
        "S10",
        "用户登录后入口与退出后的受保护页",
        "web",
        "/my",
        "UNCONFIGURED",
        blocked="USER_AUTH_FIXTURE_MISSING: 缺少用户端专用登录账号和退出后页面规则；不使用匿名会话冒充登录用户。",
    )
    page(
        "S11",
        "管理员独立登录态与体育模块",
        "admin",
        "/main",
        "体育直播",
        authenticated=True,
    )
    page(
        "S12",
        "后台按已知资讯ID查询记录",
        "admin",
        "/ee/sports_live/News/index",
        article["title"],
        authenticated=True,
        blocked=(
            "ADMIN_RECORD_QUERY_UNCONFIRMED: 已确认资讯ID，但后台记录查询的只读路径/过滤参数尚未验证；"
            "不把菜单出现视为记录查询通过。"
        ),
    )
    page(
        "S13",
        "只读角色的修改权限边界",
        "admin",
        "/main",
        "UNCONFIGURED",
        blocked="READONLY_ROLE_MISSING: 文档只有通用管理员账号，缺独立只读角色和拒绝响应契约；不触发真实修改验证权限。",
    )
    page(
        "S14",
        "同资讯实体Admin/API/Web三端一致",
        "web",
        article["path"],
        article["title"],
        blocked=(
            "ADMIN_OBSERVATION_MISSING: API和Web资讯已确认，但缺后台同ID记录的可验证观察；两端一致不能冒充三端一致。"
        ),
    )
    page(
        "S15",
        "同场次API/Web队伍信息采样一致",
        "web",
        match["path"],
        match["home"],
        sports_comparison={
            "api_url": home_api,
            "identity_path": match["api_index"] + ".id",
            "entity_id": match["id"],
            "value_paths": [
                match["api_index"] + ".home_team.name",
                match["api_index"] + ".away_team.name",
            ],
        },
    )
    cases[-1]["node"]["assertions"].append(
        assertion("same_entity_fields", "jsonpath", True, path="$.comparison.matches")
    )
    if fixture.get("robust_entity_selection"):
        by_id = {case["case_id"]: case for case in cases}
        listing = by_id["S01"]["node"]
        listing["input"]["select_entity"] = {
            "collection_path": match["collection_path"],
            "entity_id": match["id"],
        }
        listing["assertions"][-1]["path"] = "$._sports_selected_match.id"
        search = by_id["S09"]["node"]["input"]
        search["viewport"] = fixture["search"]["viewport"]
        search["actions"].insert(
            1,
            {
                "type": "assert_link_origin",
                "selector": f'a[href*="{fixture["search"]["match_id"]}"]',
                "expected": WEB,
            },
        )
        comparison = by_id["S15"]["node"]["input"]["sports_comparison"]
        comparison.update(
            {
                "entity_collection": match["collection_path"],
                "identity_path": "$.id",
                "value_paths": ["$.home_team.name", "$.away_team.name"],
            }
        )
    result = {
        "name": "体育Test5完整15条业务基线 " + fixture["version"],
        "environment_id": environment_id,
        "runner_node_id": "sports-local",
        "origins": [API, WEB, ADMIN],
        "cases": cases,
        "read_query_urls": QUERY_URLS,
    }
    if fixture.get("valid_until"):
        result["fixture_expires_at"] = fixture["valid_until"]
        for case in cases:
            for action in case["node"]["input"].get("actions", []):
                if str(action.get("selector", "")).startswith("a[href"):
                    action["selector"] += ":visible"
    if fixture.get("live_guard"):
        for case in cases:
            if case["case_id"] in {"S06", "S07"}:
                case["node"]["input"]["live_guard"] = {
                    "api_url": home_api,
                    "entity_id": match["id"],
                    "allowed_status_ids": [2, 3, 4, 5, 6, 7],
                }
    return result


def build_auto_live(fixture: dict, environment_id=1) -> dict:
    fixture = deepcopy(fixture)
    fixture.update(
        version="auto-live-v1",
        day="${SPORTS_MATCH:day}",
        robust_entity_selection=True,
        live_guard=True,
    )
    fixture.pop("valid_until", None)
    fixture.pop("detail_match_id", None)
    fixture["match"].update(
        id="${SPORTS_MATCH:id}",
        home="${SPORTS_MATCH:home}",
        away="${SPORTS_MATCH:away}",
        path="/${SPORTS_MATCH:path}",
        collection_path="$..match[*]",
    )
    fixture["search"].update(
        keyword="${SPORTS_MATCH:home}", match_id="${SPORTS_MATCH:id}"
    )
    suite = build(fixture, environment_id)
    suite["name"] = "体育Test5 15条业务基线（每轮自动选进行中足球）"
    suite["match_selection"] = {"mode": "live_football", "max_age_seconds": 1800}
    for case in suite["cases"]:
        if case["case_id"] in {"S01", "S02", "S06", "S07", "S09", "S15"}:
            case["node"]["input"]["live_guard"] = {
                "api_url": API
                + "/camel-service/ee/sports_live/home_match?day=${SPORTS_MATCH:day}",
                "entity_id": "${SPORTS_MATCH:id}",
                "allowed_status_ids": [2, 3, 4, 5, 6, 7],
            }
            for action in case["node"]["input"].get("actions", []):
                if str(action.get("selector", "")).startswith("a[href"):
                    action["selector"] += ":visible"
        if case["case_id"] == "S02":
            case["title"] = "本轮所选赛事详情：同一ID对应的赛况"
        if case["case_id"] == "S09":
            case["title"] = "搜索本轮所选主队并核对同一赛事结果"
            case["node"]["input"]["url"] = (
                WEB + "/search#q=${SPORTS_MATCH:query}&f=home"
            )
    return suite


def build_business(fixture: dict, environment_id=1) -> dict:
    suite = build_auto_live(fixture, environment_id)
    suite["name"] = "体育Test5 15条业务基线（自动选赛、账号生命周期、站点球类资讯映射）"
    modes = {
        "S04": "news_api",
        "S05": "user_auth",
        "S08": "news_web",
        "S10": "user_login_logout",
        "S12": "admin_news",
        "S13": "readonly_role",
        "S14": "news_mapping",
    }
    for case in suite["cases"]:
        key = case["case_id"]
        if key == "S07":
            for action in case["node"]["input"].get("actions", []):
                if action.get("type") == "navigate":
                    action["timeout_ms"] = 30000
        if key not in modes:
            continue
        mode = modes[key]
        case.pop("blocked_reason", None)
        data = {
            "url": ADMIN + "/ee/sports_live/News/index"
            if key == "S12"
            else ADMIN + "/main"
            if key == "S13"
            else WEB + "/my"
            if key == "S10"
            else API + "/account-service/ee/client/userInfo"
            if key == "S05"
            else API + "/camel-service/ee/news/list_visible"
            if key == "S04"
            else WEB + "/",
            "sports_business_check": mode,
        }
        if "news" in mode or mode == "news_mapping":
            data["news_sports"] = (
                ["football", "basketball"] if key == "S14" else ["football"]
            )
        if key == "S12":
            data["sports_storage_state"] = "${SECRET:SPORTS_ADMIN_STATE}"
        case["node"]["input"] = data
        case["source_ref"] = (
            "用户授权15条；Test5前端X_NODE/球类查询、后台News配置与正常登录退出契约"
        )
        check = "user_flow" if key in {"S05", "S10"} else "news_mapping"
        case["node"]["assertions"] = [
            {
                "assertion_key": "business",
                "type": "jsonpath",
                "path": "$.checks." + check,
                "expected": True,
                "oracle_layer": "REQ",
                "oracle_ref": "SPORTS-TEST5-BUSINESS-MAPPING-20261203:" + key,
                "severity": "P0",
            }
        ]
        if key == "S13":
            case["title"] = "独立只读角色权限验证（缺角色时明确阻塞）"
    return suite


def build_test5_scope(fixture: dict, environment_id=1) -> dict:
    suite = build_business(fixture, environment_id)
    suite["name"] = "体育Test5自动测试（13项执行、2项按用户决定排除）"
    suite["excluded_cases"] = [
        {
            "case_id": "S09",
            "reason": "测试环境搜索链接指向生产是用户确认的已知问题，本轮忽略；不访问生产目标。",
            "source_ref": "USER-20261204:确认搜索跨环境为已知问题并忽略",
        },
        {
            "case_id": "S13",
            "reason": "用户确认测试环境本轮不验证只读角色隔离；其余后台检查直接使用现有专用账号。",
            "source_ref": "USER-20261204:不考虑测试环境只读角色限制",
        },
    ]
    suite["cases"] = [
        case for case in suite["cases"] if case["case_id"] not in {"S09", "S13"}
    ]
    return suite


def build_completion(fixture: dict, environment_id=1) -> dict:
    suite = build_business(fixture, environment_id)
    suite["name"] = "体育Test5 15项首用补齐（登录弹窗、搜索结果、运营账号、同步观察）"
    by_id = {case["case_id"]: case for case in suite["cases"]}
    for key, mode, path, check in (
        ("S09", "search_results", WEB + "/search", "search_results"),
        ("S10", "user_login_modal", WEB + "/my", "user_flow"),
        ("S13", "admin_session_access", ADMIN + "/main", "admin_session_access"),
    ):
        case = by_id[key]
        case.pop("blocked_reason", None)
        case["node"]["input"] = {"url": path, "sports_business_check": mode}
        case["node"]["assertions"] = [{"assertion_key": "business", "type": "jsonpath", "path": "$.checks." + check,
            "expected": True, "oracle_layer": "REQ", "oracle_ref": "USER-20261204-COMPLETION:" + key, "severity": "P0"}]
        case["source_ref"] = "USER-20261204:补齐登录弹窗；搜索核对联赛球队资讯不验比赛跳转；运营账号访问非只读角色"
    by_id["S09"]["title"] = "测试环境联赛/球队/资讯搜索结果（不点击结果、不验比赛跳转）"
    by_id["S10"]["title"] = "真实登录弹窗填写提交与页面退出"
    by_id["S13"]["title"] = "运营账号受保护访问、匿名隔离与退出验证（非只读角色）"
    for key in ("S14", "S15"):
        by_id[key]["node"]["input"]["sync_observation"] = {"sla_seconds": 15, "poll_seconds": 2, "stable_samples": 2}
        by_id[key]["source_ref"] = "USER-20261204:同步延迟检查；15秒只读观察窗、连续2样本；无写入则不宣称真实传播延迟"
    return suite


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--auto-live",
        action="store_true",
        help="freeze live-selection rules instead of a match ID",
    )
    parser.add_argument(
        "--business-checks",
        action="store_true",
        help="include account lifecycle and node/sport news checks",
    )
    parser.add_argument(
        "--completion-checks", action="store_true", help="restore 15 cases with UI login, result-only search and operator access",
    )
    parser.add_argument(
        "--test5-accepted-scope",
        action="store_true",
        help="apply explicit user exclusions for known search issue and readonly-role check",
    )
    args = parser.parse_args()
    builder = (
        build_completion
        if args.completion_checks
        else build_test5_scope
        if args.test5_accepted_scope
        else build_business
        if args.business_checks
        else build_auto_live
        if args.auto_live
        else build
    )
    suite = builder(json.loads(args.fixture.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(suite, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "cases": len(suite["cases"]),
                "blocked_preconditions": sum(
                    bool(c.get("blocked_reason")) for c in suite["cases"]
                ),
                "output": str(args.output),
            }
        )
    )


if __name__ == "__main__":
    main()
