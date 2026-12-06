"""User-triggered, bounded Test5 catalog diagnostics; never launches a workflow."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime

from app.aiqe.security import PolicyDecision, SafeRequest, TargetPolicyResolver
from app.services import sports_qa_service as service
from app.services.sports_qa_match_selection import API
from app.services.sports_qa_public import PREFIX, PUBLIC_SPECS, PublicCheckStop, _executor, _rows
from app.services.sports_qa_validation import origin, reject

CATALOGS = {
    "public_competition": "联赛目录", "public_team": "球队目录", "public_player": "球员目录",
}


def _body(result):
    if result.response.get("body_truncated"):
        return None
    try:
        return json.loads(result.response.get("body", ""))
    except (ValueError, TypeError):
        return None


def _catalog(mode, result):
    data = _body(result)
    code = data.get("status", data.get("code")) if isinstance(data, dict) else None
    code = code if type(code) is int else None
    count = None
    status, message = "BLOCKED", "目录尚不可用"
    if result.blocked or result.status_code is None:
        message = "未取得响应，请检查测试网络和目标授权"
    elif result.status_code in {401, 403}:
        message = "目录访问被拒绝，请核对测试网关授权"
    elif result.status_code != 200:
        message = "接口返回异常HTTP状态"
    elif code == 404:
        message = "HTTP正常返回，但业务报告未找到接口"
    elif isinstance(data, dict) and type(data.get("status")) is int and data["status"] == 200:
        try:
            count = len(_rows(data.get("data"), PUBLIC_SPECS[mode]))
            status = "READY" if count else "EMPTY"
            message = "目录可读" if count else "目录可读，但没有可选实体"
        except PublicCheckStop:
            message = "目录结构与当前基线契约不符"
    else:
        message = "响应格式与当前基线契约不符"
    return {
        "key": mode, "label": CATALOGS[mode], "url": PREFIX + PUBLIC_SPECS[mode]["list"],
        "status": status, "http_status": result.status_code, "business_status": code,
        "record_count": count, "message": message,
    }


def _path_matches(path, pattern):
    if not pattern.startswith("/") or any(c in pattern for c in "{}\\"):
        return None
    regex = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    return re.fullmatch(regex, path) is not None


def _gateway(result):
    routes = _body(result)
    paths = ["/camel-service" + PUBLIC_SPECS[mode]["list"] for mode in CATALOGS]
    unknown = result.status_code != 200 or not isinstance(routes, list) or len(routes) > 200
    covered = {path: False for path in paths}
    if not unknown:
        for route in routes:
            predicate = route.get("predicate") if isinstance(route, dict) else None
            match = re.search(r"Paths: \[([^\]]+)\]", predicate or "") if isinstance(predicate, str) else None
            if not match:
                unknown = True
                continue
            for pattern in match[1].split(","):
                for path in paths:
                    matches = _path_matches(path, pattern.strip())
                    if matches is None:
                        unknown = True
                    elif matches:
                        covered[path] = True
    return {
        "status": "UNKNOWN" if unknown else "OBSERVED",
        "route_count": len(routes) if isinstance(routes, list) else None,
        "catalog_routes_absent": not unknown and not any(covered.values()),
        "message": "网关信息未取得或包含无法解释的路由" if unknown else "已读取当前路由列表",
    }


def diagnose_environment(db, project_id, user_id, suite_id, *, executor=None):
    suite = service.get_suite(db, project_id, suite_id)
    env = service.environment(db, project_id, suite.environment_id)
    suite_origins = {origin(x) for x in suite.definition_json.get("origins", [])}
    if origin(env.base_url) != origin(API) or origin(API) not in suite_origins:
        reject("ENVIRONMENT_CHECK_TARGET", "当前诊断只支持已绑定的体育Test5接口环境", 422)
    policy = TargetPolicyResolver(db).resolve(project_id=project_id, environment_id=env.id)
    if policy.decision is not PolicyDecision.ALLOW:
        reject("ENVIRONMENT_CHECK_POLICY", "目标环境尚未获得读取授权", 403)
    policy = replace(policy, max_redirects=0)
    executor = executor or _executor()
    targets = [(mode, PREFIX + PUBLIC_SPECS[mode]["list"]) for mode in CATALOGS]
    targets.append(("gateway", API + "/actuator/gateway/routes"))

    def probe(target):
        key, url = target
        result = executor.request(
            SafeRequest(method="GET", url=url, timeout_ms=min(3000, policy.read_timeout_ms),
                        headers={"node": "camel", "AppVersion": "20.0.0.0", "Device": "WEB",
                                 "region": "XM", "Accept-Language": "en"}), policy,
        )
        return key, result

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(probe, targets))
    checks = [_catalog(mode, results[mode]) for mode in CATALOGS]
    gateway = _gateway(results["gateway"])
    ready = all(check["status"] == "READY" for check in checks)
    missing = all(check["http_status"] == 200 and check["business_status"] == 404 for check in checks)
    if missing and gateway["catalog_routes_absent"]:
        code, message = "GATEWAY_ROUTES_MISSING", "当前网关未见目录对应的业务路由，请先核对网关配置"
    elif missing:
        code, message = "CATALOG_NOT_FOUND", "三个目录均报告未找到接口，请核对当前接口契约和网关"
    else:
        code, message = "CATALOG_UNAVAILABLE", "部分目录暂不可用，详见下方检查结果"
    service._audit(db, project_id, user_id, "sports_qa.environment_check", suite.id)
    return {
        "schema_version": "1.0", "project_id": project_id, "suite_id": suite.id, "environment_id": env.id,
        "checked_at": datetime.now(UTC).isoformat(), "status": "READY" if ready else "BLOCKED",
        "headline": "三个目录可用" if ready else message,
        "issues": [] if ready else [{"code": code, "message": message}],
        "checks": checks, "gateway": gateway,
        "scope_note": "仅核对联赛、球队、球员目录及网关路由；不代表页面或套件通过，也不替代人工批准。",
        "redis_note": "此诊断不连接Redis，无法据此确认具体Redis key或自动修改缓存。",
    }
