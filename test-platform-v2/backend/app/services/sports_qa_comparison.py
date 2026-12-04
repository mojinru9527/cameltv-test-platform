"""Same-entity read sampling; fixed JSON paths, no generated executable code."""

import json

from app.aiqe.assertions.observation import resolve_json_path
from app.aiqe.schemas.contracts import EvidenceFile
from app.aiqe.security.safe_http import SafeHttpExecutor, SafeRequest
from app.aiqe.services.jsonpath_subset import select


def select_entity(body, selection):
    candidates = select(body, selection["collection_path"])
    matches = [
        item for item in candidates[:5000] if isinstance(item, dict) and item.get("id") == selection["entity_id"]
    ]
    if not matches:
        return None
    # The same match can appear in multiple groups; conflicting team fields are
    # not silently resolved by choosing whichever group happens to come first.
    identities = {
        tuple((item.get(team) or {}).get(field) for team in ("home_team", "away_team") for field in ("id", "name"))
        for item in matches
    }
    return matches[0] if len(identities) == 1 else None


def select_api_entity(execution, selection):
    if execution.status != "PASSED":
        return execution
    body = execution.data.get("json")
    item = select_entity(body, selection)
    if item is None:
        execution.status, execution.error_class = "BLOCKED", "FIXTURE_ENTITY_NOT_OBSERVABLE"
        execution.detail["error_message"] = "冻结赛事ID未在指定日期查询结果中唯一可比地出现；未将其他场次当作该赛事。"
    elif isinstance(body, dict):
        body["_sports_selected_match"] = item
    return execution


def execute_live_page(execute, guard, policy):
    from app.aiqe.services.node_executor import NodeExecution

    def observe():
        result = SafeHttpExecutor().request(SafeRequest(method="GET", url=guard["api_url"]), policy)
        if (result.response or {}).get("body_truncated"):
            return result, None
        try:
            body = json.loads((result.response or {}).get("body") or "null")
        except ValueError:
            body = None
        item = select_entity(body, {"collection_path": "$..match[*]", "entity_id": guard["entity_id"]})
        status = item.get("status_id") if item else None
        return result, status

    result, status = observe()
    if status not in guard["allowed_status_ids"]:
        code = (
            "LIVE_OBSERVATION_UNAVAILABLE"
            if result.error or result.status_code != 200
            else "LIVE_OBSERVATION_TRUNCATED"
            if (result.response or {}).get("body_truncated")
            else "FIXTURE_ENTITY_NOT_OBSERVABLE"
            if status is None
            else "MATCH_STATE_CHANGED"
        )
        execution = NodeExecution(
            status="BLOCKED",
            error_class=code,
            detail={
                "error_message": (
                    "进行中状态复核响应被策略预算截断，无法观察赛事状态；不是赛事已结束。"
                    if code == "LIVE_OBSERVATION_TRUNCATED"
                    else f"冻结赛事当前状态为{status}，已不满足进行中前置条件；未把状态变化判为产品故障。"
                )
            },
            data={"blocked": True},
        )
    else:
        execution = execute()
        if execution.status not in {"PASSED", "BLOCKED"}:
            check, current = observe()
            for kind, value in (("request", check.request), ("response", check.response)):
                execution.evidence.append(
                    EvidenceFile(
                        name=f"live-recheck.{kind}.json",
                        artifact_type=kind,
                        mime_type="application/json",
                        content=json.dumps(value, ensure_ascii=False, default=str).encode(),
                    )
                )
            if current is not None and current not in guard["allowed_status_ids"]:
                execution.detail["initial_error"] = execution.detail.get("error_message", execution.error_class)
                execution.status, execution.error_class = "BLOCKED", "MATCH_STATE_CHANGED"
                execution.detail["error_message"] = (
                    f"检查期间赛事状态从{status}变为{current}；原始浏览器错误与截图已保留。"
                )
    for kind, value in (("request", result.request), ("response", result.response)):
        execution.evidence.append(
            EvidenceFile(
                name=f"live-guard.{kind}.json",
                artifact_type=kind,
                mime_type="application/json",
                content=json.dumps(value, ensure_ascii=False, default=str).encode(),
            )
        )
    return execution


def followup_news(execution, followup, policy):
    if execution.status != "PASSED":
        return execution
    result = SafeHttpExecutor().request(SafeRequest(method="GET", url=followup["url"]), policy)
    for kind, value in (("request", result.request), ("response", result.response)):
        execution.evidence.append(
            EvidenceFile(
                name=f"followup.{kind}.json",
                artifact_type=kind,
                mime_type="application/json",
                content=json.dumps(value, ensure_ascii=False, default=str).encode(),
            )
        )
    body = json.loads((result.response or {}).get("body") or "null")
    item = (body or {}).get("data") or {}
    matched = (
        result.status_code == 200
        and body.get("status") == 200
        and item.get("id") == followup["expected_id"]
        and item.get("sport_live_news_title") == followup["expected_title"]
    )
    execution.data["json"]["_sports_followup"] = {"matches": matched, "id": item.get("id")}
    if not matched:
        execution.status, execution.error_class = "FAILED", "NEWS_DETAIL_MISMATCH"
        execution.detail["error_message"] = "资讯列表与指定ID详情不一致，详情HTTP响应已保存。"
    return execution


def compare_page_with_api(execution, comparison: dict, policy, sync_config=None):
    if execution.status != "PASSED":
        return execution
    result = SafeHttpExecutor().request(SafeRequest(method="GET", url=comparison["api_url"]), policy)
    for kind, value in (("request", result.request), ("response", result.response)):
        execution.evidence.append(
            EvidenceFile(
                name=f"comparison.{kind}.json",
                artifact_type=kind,
                mime_type="application/json",
                content=json.dumps(value, ensure_ascii=False, default=str).encode(),
            )
        )
    if result.error or result.status_code != 200:
        execution.status, execution.error_class = "BLOCKED", "COMPARISON_API_UNAVAILABLE"
        execution.detail["error_message"] = "同实体对比的API观察不可用，不能判为一致。"
        return execution
    if (result.response or {}).get("body_truncated"):
        execution.status, execution.error_class = "BLOCKED", "COMPARISON_RESPONSE_TRUNCATED"
        execution.detail["error_message"] = "同实体API观察被策略预算截断，未使用不完整响应判定一致性。"
        return execution
    body = json.loads((result.response or {}).get("body") or "null")
    if comparison.get("entity_collection"):
        body = select_entity(
            body, {"collection_path": comparison["entity_collection"], "entity_id": comparison["entity_id"]}
        )
        if body is None:
            execution.status, execution.error_class = "BLOCKED", "FIXTURE_ENTITY_NOT_OBSERVABLE"
            execution.detail["error_message"] = (
                "冻结赛事已移出当前查询结果或同ID观察冲突；无法证明一致，不判作产品字段不一致。"
            )
            return execution
    found, identity = resolve_json_path(body, comparison["identity_path"])
    page_url = str(execution.data.get("url") or "")
    entity = comparison["entity_id"]
    values = [resolve_json_path(body, path) for path in comparison["value_paths"]]
    text = execution.data.get("body_text") or ""
    identity_matches = found and identity == entity and entity in page_url.split("?")[0].split("/")
    fields_match = all(ok and isinstance(value, str) and value.strip() and value in text for ok, value in values)
    matched = bool(identity_matches and fields_match)
    if sync_config:
        from html.parser import HTMLParser
        from app.services.sports_qa_completion import observe_sync

        class Text(HTMLParser):
            def __init__(self):
                super().__init__()
                self.parts, self.hidden = [], 0

            def handle_starttag(self, tag, attrs):
                if tag in {"script", "style"}:
                    self.hidden += 1

            def handle_endtag(self, tag):
                if tag in {"script", "style"}:
                    self.hidden = max(0, self.hidden - 1)

            def handle_data(self, data):
                if not self.hidden:
                    self.parts.append(data)

        def observe(remaining):
            api = SafeHttpExecutor().request(
                SafeRequest(
                    method="GET", url=comparison["api_url"], timeout_ms=max(1, min(5000, int(remaining * 500)))
                ),
                policy,
            )
            web = SafeHttpExecutor().request(
                SafeRequest(method="GET", url=page_url, timeout_ms=max(1, min(5000, int(remaining * 500)))), policy
            )
            for label, response in (("api", api), ("web", web)):
                execution.evidence.append(
                    EvidenceFile(
                        name=f"sync-{label}.response.json",
                        artifact_type="response",
                        mime_type="application/json",
                        content=json.dumps(response.response, ensure_ascii=False).encode(),
                    )
                )
            if any(r.error or r.status_code != 200 or (r.response or {}).get("body_truncated") for r in (api, web)):
                return {"available": False, "identity": None, "values": {}}
            try:
                current = json.loads(api.response["body"])
                if comparison.get("entity_collection"):
                    current = select_entity(
                        current, {"collection_path": comparison["entity_collection"], "entity_id": entity}
                    )
                parser = Text()
                parser.feed(web.response["body"])
                rendered = " ".join(parser.parts)
                found_now, id_now = resolve_json_path(current, comparison["identity_path"])
                values_now = [resolve_json_path(current, path) for path in comparison["value_paths"]]
                return {
                    "available": found_now,
                    "identity": id_now,
                    "values": {
                        "fields": [v for _, v in values_now],
                        "web_matches": all(ok and isinstance(v, str) and v in rendered for ok, v in values_now),
                    },
                }
            except (ValueError, TypeError):
                return {"available": False, "identity": None, "values": {}}

        sync = observe_sync(
            observe, entity, {"fields": [value for _, value in values], "web_matches": True}, sync_config
        )
        execution.detail["sync_observations"] = [sync]
        execution.evidence.append(
            EvidenceFile(
                name="match-sync-observation.json",
                artifact_type="response",
                mime_type="application/json",
                content=json.dumps(sync, ensure_ascii=False).encode(),
            )
        )
        matched = matched and sync["status"] == "CONSISTENT"
    observation = {
        "entity_id": identity,
        "page_url": page_url,
        "values": [value for _, value in values],
        "identity_matches": bool(identity_matches),
        "fields_match": bool(fields_match),
        "matches": matched,
    }
    execution.data["json"] = {"comparison": observation}
    execution.detail["comparison"] = observation
    if not matched:
        execution.status, execution.error_class = "FAILED", "CONSISTENCY_MISMATCH"
        execution.detail["error_message"] = "API与页面实体ID或冻结字段不一致；动态比分未纳入比较。"
    return execution
