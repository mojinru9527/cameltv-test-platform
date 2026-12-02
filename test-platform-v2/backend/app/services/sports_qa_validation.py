"""Narrow read-only pilot policy on top of the existing AIQE target policy."""

from __future__ import annotations

from copy import deepcopy
from typing import NoReturn
from urllib.parse import parse_qs, urlsplit

from app.aiqe.schemas.contracts import AssertionSpec
from app.aiqe.services.workflow_validator import validate_workflow
from app.core.exceptions import APIException
from app.schemas.sports_qa import SportsSuiteIn

READ_ACTIONS = frozenset(
    {"goto", "navigate", "wait_visible", "wait_url", "assert_visible", "assert_text", "assert_url", "assert_count"}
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
    allowed = {origin(value) for value in data.origins}
    keys = {case.case_id for case in data.cases}
    if len(keys) != len(data.cases):
        reject("DUPLICATE_CASE", "用例 ID 不得重复", 422)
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
            {"url", "method", "expected_status", "headers", "timeout_seconds"}
            if driver == "http"
            else {"url", "actions", "timeout_ms", "headless", "sports_storage_state"}
        )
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
        if driver == "http" and str(inputs.get("method", "GET")).upper() not in {"GET", "HEAD"}:
            reject("WRITE_NOT_SUPPORTED", "首用版仅支持只读接口", 422)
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
            if not 0 < float(action.get("timeout_ms", 10000)) <= 10000:
                reject("TIMEOUT_LIMIT", "单步骤超时不得超过 10 秒", 422)
            action.setdefault("timeout_ms", 10000)
            action_type = action.get("type") or action.get("action")
            if action_type not in READ_ACTIONS or action.get("probe"):
                reject("WRITE_NOT_SUPPORTED", "首用版仅执行页面导航与断言", 422)
            if action.get("url") and origin(action["url"]) not in allowed:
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
