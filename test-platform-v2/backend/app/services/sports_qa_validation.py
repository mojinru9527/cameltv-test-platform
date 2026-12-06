"""Narrow read-only pilot policy on top of the existing AIQE target policy."""

from __future__ import annotations

from copy import deepcopy
from typing import NoReturn
from urllib.parse import parse_qs, urlsplit

from app.aiqe.schemas.contracts import AssertionSpec
from app.aiqe.services.workflow_validator import validate_workflow
from app.core.exceptions import APIException
from app.schemas.sports_qa import SportsSuiteIn
from app.services.sports_qa_queries import READ_POST_URLS, query_target

READ_ACTIONS = frozenset(
    {
        "goto",
        "navigate",
        "wait_visible",
        "wait_url",
        "assert_visible",
        "assert_text",
        "assert_url",
        "assert_count",
        "assert_link_origin",
    }
)


def reject(code: str, message: str, status: int = 409) -> NoReturn:
    raise APIException(code=status, msg=f"{code}: {message}", http_status=status)


def origin(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        reject("INVALID_TARGET", "目标必须为不含凭据的 HTTP(S) 地址", 422)
    if {key.lower() for key in parse_qs(parsed.query)} & {"token", "access_token", "password", "api_key"}:
        reject("SECRET_LITERAL", "URL 中不得保存凭据", 422)
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        reject("INVALID_TARGET", "目标端口无效", 422)
    host = parsed.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    return f"{parsed.scheme}://{host}:{port}"


def validate_suite(data: SportsSuiteIn) -> dict:
    try:
        return _validate_suite(data)
    except (ValueError, TypeError, KeyError, AttributeError):
        reject("INVALID_SUITE", "套件步骤、断言或依赖结构无效，请核对套件文件", 422)


def _validate_suite(data: SportsSuiteIn) -> dict:
    from app.services.sports_qa_match_selection import validate_selection_template

    validate_selection_template(data)
    allowed = {origin(value) for value in data.origins}
    if any(origin(value) not in allowed or query_target(value) not in READ_POST_URLS for value in data.read_query_urls):
        reject("READ_QUERY_NOT_REGISTERED", "只读POST查询必须在固定登记表及本套件目标范围内", 422)
    keys = {case.case_id for case in data.cases}
    if len(keys) != len(data.cases):
        reject("DUPLICATE_CASE", "用例 ID 不得重复", 422)
    excluded = [item.case_id for item in data.excluded_cases]
    if len(set(excluded)) != len(excluded) or keys & set(excluded):
        reject("INVALID_EXCLUSION", "排除项不得重复，也不能同时出现在执行范围", 422)
    nodes = []
    for case in data.cases:
        node = deepcopy(case.node)
        if node.get("key", case.case_id) != case.case_id:
            reject("CASE_KEY_MISMATCH", case.case_id, 422)
        node["key"] = case.case_id
        if set(node) - {"key", "driver", "depends_on", "input", "outputs", "assertions", "retry_policy"}:
            reject("UNSUPPORTED_NODE_FIELD", case.case_id, 422)
        driver = "http" if case.platform == "api" else "playwright"
        if node.get("driver") != driver:
            reject("DRIVER_MISMATCH", case.case_id, 422)
        inputs = node.get("input") or {}
        # Bound all URL-bearing fields and disallow caller-side policy overrides.
        permitted = (
            {
                "url",
                "method",
                "expected_status",
                "headers",
                "timeout_seconds",
                "json",
                "read_followup",
                "select_entity",
                "live_guard",
                "sports_business_check",
                "news_sports",
                "sync_observation",
            }
            if driver == "http"
            else {
                "url",
                "actions",
                "timeout_ms",
                "headless",
                "sports_storage_state",
                "sports_comparison",
                "viewport",
                "live_guard",
                "sports_business_check",
                "news_sports",
                "sync_observation",
            }
        )
        business = inputs.get("sports_business_check")
        if "sync_observation" in inputs:
            config = inputs["sync_observation"]
            if (
                case.case_id not in {"S14", "S15"}
                or not isinstance(config, dict)
                or set(config) != {"sla_seconds", "poll_seconds", "stable_samples"}
                or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in config.values())
                or not 0 < config["sla_seconds"] <= 30
                or not 0.1 <= config["poll_seconds"] <= 3
                or config["stable_samples"] not in {2, 3}
                or config["poll_seconds"] * (config["stable_samples"] - 1) > config["sla_seconds"]
            ):
                reject("INVALID_SYNC_OBSERVATION", "同步观察限固定用例、30秒内、最多3次连续一致样本", 422)
        if business:
            from app.services.sports_qa_business import BUSINESS_CASES, BUSINESS_VARIANTS

            if BUSINESS_CASES.get(case.case_id) != business and business not in BUSINESS_VARIANTS.get(
                case.case_id, set()
            ):
                reject("INVALID_BUSINESS_CHECK", "业务检查类型与固定用例不匹配", 422)
            from app.services.sports_qa_public import PREFIX, PUBLIC_SPECS
            from app.services.sports_qa_context import CONTEXT_SPECS, validate_context_case
            from app.services.sports_qa_navigation import NAVIGATION_SPECS, validate_navigation_case
            from app.services.sports_qa_entity_pages import ENTITY_PAGE_SPECS, validate_entity_page_case

            if business in CONTEXT_SPECS:
                validate_context_case(case, inputs, data.read_query_urls)
            if business in NAVIGATION_SPECS:
                validate_navigation_case(case, inputs, driver)
            if business in ENTITY_PAGE_SPECS:
                validate_entity_page_case(case, inputs, driver)

            if business in PUBLIC_SPECS:
                public_spec = PUBLIC_SPECS[business]
                if (
                    driver != "http"
                    or inputs.get("url") != PREFIX + public_spec["list"]
                    or inputs.get("method", "GET") != "GET"
                    or set(inputs) - {"url", "method", "sports_business_check"}
                ):
                    reject("INVALID_PUBLIC_READ", "公开只读检查限固定Test5接口和GET，禁止附加目标、凭据或选择规则", 422)
        if "news_sports" in inputs:
            if (
                business not in {"news_api", "news_web", "admin_news", "news_mapping"}
                or not isinstance(inputs["news_sports"], list)
                or not 1 <= len(inputs["news_sports"]) <= 2
                or not set(inputs["news_sports"]) <= {"football", "basketball"}
            ):
                reject("INVALID_NEWS_SPORT", "资讯球类必须使用已确认的足球/篮球映射", 422)
        if set(inputs) - permitted:
            reject("UNSUPPORTED_INPUT", case.case_id, 422)
        if "sports_storage_state" in inputs and not (
            isinstance(inputs["sports_storage_state"], str)
            and inputs["sports_storage_state"].startswith("${SECRET:")
            and inputs["sports_storage_state"].endswith("}")
        ):
            reject("SECRET_LITERAL", "浏览器会话只能引用 Runner Secret，不能上传明文或文件路径", 422)
        if origin(str(inputs.get("url") or "")) not in allowed:
            reject("TARGET_NOT_APPROVED", case.case_id, 422)
        comparison = inputs.get("sports_comparison")
        if comparison:
            if not isinstance(comparison, dict) or set(comparison) - {"entity_collection"} != {
                "api_url",
                "identity_path",
                "entity_id",
                "value_paths",
            }:
                reject("INVALID_COMPARISON", case.case_id, 422)
            if origin(comparison["api_url"]) not in allowed:
                reject("TARGET_NOT_APPROVED", case.case_id, 422)
            if not comparison["entity_id"] or not 1 <= len(comparison["value_paths"]) <= 3:
                reject("INVALID_COMPARISON", case.case_id, 422)
            from app.aiqe.assertions.observation import parse_json_path

            for path in [comparison["identity_path"], *comparison["value_paths"]]:
                parse_json_path(path)
            if comparison.get("entity_collection"):
                from app.aiqe.services.jsonpath_subset import validate_path

                validate_path(comparison["entity_collection"])
        selection = inputs.get("select_entity")
        if selection:
            from app.aiqe.services.jsonpath_subset import validate_path

            if not isinstance(selection, dict) or set(selection) != {"collection_path", "entity_id"}:
                reject("INVALID_ENTITY_SELECTOR", case.case_id, 422)
            validate_path(selection["collection_path"])
            if not isinstance(selection["entity_id"], str) or not 1 <= len(selection["entity_id"]) <= 80:
                reject("INVALID_ENTITY_SELECTOR", case.case_id, 422)
        viewport = inputs.get("viewport")
        if viewport is not None:
            if (
                not isinstance(viewport, dict)
                or set(viewport) != {"width", "height"}
                or any(type(v) is not int for v in viewport.values())
                or not 320 <= viewport["width"] <= 1920
                or not 480 <= viewport["height"] <= 2160
            ):
                reject("INVALID_VIEWPORT", case.case_id, 422)
        followup = inputs.get("read_followup")
        guard = inputs.get("live_guard")
        if guard:
            if not isinstance(guard, dict) or set(guard) != {"api_url", "entity_id", "allowed_status_ids"}:
                reject("INVALID_LIVE_GUARD", case.case_id, 422)
            if (
                origin(guard["api_url"]) not in allowed
                or urlsplit(guard["api_url"]).path != "/camel-service/ee/sports_live/home_match"
                or not guard["entity_id"]
                or not guard["allowed_status_ids"]
                or not set(guard["allowed_status_ids"]) <= {2, 3, 4, 5, 6, 7}
            ):
                reject("INVALID_LIVE_GUARD", case.case_id, 422)
        if followup:
            if not isinstance(followup, dict) or set(followup) != {"url", "expected_id", "expected_title"}:
                reject("INVALID_FOLLOWUP", case.case_id, 422)
            if (
                origin(followup["url"]) not in allowed
                or urlsplit(followup["url"]).path != "/camel-service/ee/news/get_visible"
            ):
                reject("TARGET_NOT_APPROVED", case.case_id, 422)
        if driver == "http" and str(inputs.get("method", "GET")).upper() not in {"GET", "HEAD"}:
            if inputs.get("method", "").upper() != "POST" or query_target(inputs["url"]) not in READ_POST_URLS:
                reject("WRITE_NOT_SUPPORTED", "仅支持GET/HEAD和登记的POST只读查询", 422)
        if not 0 < float(inputs.get("timeout_seconds", 30)) <= 60:
            reject("TIMEOUT_LIMIT", "单个接口超时不得超过 60 秒", 422)
        if not 0 < float(inputs.get("timeout_ms", 30000)) <= 60000:
            reject("TIMEOUT_LIMIT", "页面超时不得超过 60 秒", 422)
        if driver == "http":
            for key, value in (inputs.get("headers") or {}).items():
                if key.lower() in {"authorization", "cookie", "x-api-key"} and not str(value).startswith("${SECRET:"):
                    reject("SECRET_LITERAL", "凭据必须使用 Runner Secret 引用", 422)
        actions = inputs.get("actions") or []
        if len(actions) > 10:
            reject("ACTION_LIMIT", "单个页面节点最多 10 个只读步骤", 422)
        for action in actions:
            action_type = action.get("type") or action.get("action")
            action_limit = 30000 if action_type in {"navigate", "goto"} else 10000
            if not 0 < float(action.get("timeout_ms", 10000)) <= action_limit:
                reject("TIMEOUT_LIMIT", "导航最多30秒，其他步骤最多10秒", 422)
            action.setdefault("timeout_ms", 10000)
            if action_type not in READ_ACTIONS or action.get("probe"):
                reject("WRITE_NOT_SUPPORTED", "首用版仅执行页面导航与断言", 422)
            if action.get("url") and origin(action["url"]) not in allowed:
                reject("TARGET_NOT_APPROVED", case.case_id, 422)
            if action_type == "assert_link_origin" and origin(str(action.get("expected") or "")) not in allowed:
                reject("TARGET_NOT_APPROVED", case.case_id, 422)
        assertions = node.get("assertions") or []
        if not assertions:
            reject("ASSERTIONS_REQUIRED", case.case_id, 422)
        for raw in assertions:
            spec = AssertionSpec.model_validate(raw)
            if not spec.oracle_ref or raw.get("required") is False:
                reject("ORACLE_REQUIRED", "每条断言必须有预期来源且为必需断言", 422)
        # A retry is a separate session; preserve first failures and keep pilot bounded.
        if int((node.get("retry_policy") or {}).get("max_attempts", 1)) != 1:
            reject("RETRY_NOT_SUPPORTED", "首用版禁止自动重跑业务步骤", 422)
        if case.blocked_reason:
            node["input"] = {**inputs, "_sports_blocked_reason": case.blocked_reason}
        nodes.append(node)
    graph = {
        "schema_version": "1.0",
        "nodes": nodes,
        "edges": [{"from": dep, "to": node["key"]} for node in nodes for dep in node.get("depends_on", [])],
        "run_policy": {"max_parallel_nodes": 1, "fail_fast": False},
    }
    validate_workflow(graph, registered_drivers={"http", "playwright"})
    rules = data.consistency_rules
    if len({rule.rule_id for rule in rules}) != len(rules):
        reject("DUPLICATE_RULE", "一致性规则 ID 不得重复", 422)
    by_key = {node["key"]: node for node in nodes}
    for rule in rules:
        if rule.left_case == rule.right_case:
            reject("INVALID_CONSISTENCY_RULE", "一致性规则必须比较两个独立观察端", 422)
        for key in (rule.left_case, rule.right_case):
            outputs = (by_key.get(key) or {}).get("outputs") or {}
            if not {rule.identity_output, rule.value_output} <= set(outputs):
                reject("CONSISTENCY_OUTPUT_REQUIRED", key, 422)
    return graph
