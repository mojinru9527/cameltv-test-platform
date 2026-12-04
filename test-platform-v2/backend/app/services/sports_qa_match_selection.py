"""Sports Test5 per-session live selection; data binding never changes approved steps."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

from app.aiqe.security import PolicyDecision, SafeHttpExecutor, SafeRequest
from app.aiqe.services.jsonpath_subset import select

API = "https://camel-test5.elelive.cn"
WEB = "https://camelive-g3-test5.elelive.cn"
MATCH_CASES = frozenset({"S01", "S02", "S06", "S07", "S09", "S15"})
FIELDS = frozenset({"id", "home", "away", "path", "day", "query"})
TOKEN = re.compile(r"\$\{SPORTS_MATCH:([^{}]+)\}")
LIVE_STATUSES = frozenset({2, 3, 4, 5, 6, 7})
SHANGHAI = timezone(timedelta(hours=8))


def checksum(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def validate_selection_template(data):
    from app.services.sports_qa_validation import origin, reject

    tokens = [field for text in strings(data.model_dump()) for field in TOKEN.findall(text)]
    if not data.match_selection:
        if tokens:
            reject("MATCH_SELECTION_REQUIRED", "动态赛事引用需要自动选赛规则", 422)
        return
    if data.fixture_expires_at:
        reject("DYNAMIC_FIXTURE_EXPIRY", "自动选赛套件不能携带固定场次有效期", 422)
    if not {origin(API), origin(WEB)} <= {origin(url) for url in data.origins}:
        reject("MATCH_SELECTION_TARGET", "自动选赛目前仅支持已批准的体育Test5 API和Web", 422)
    if not tokens or not set(tokens) <= FIELDS:
        reject("MATCH_BINDING_INVALID", "动态赛事字段仅允许id/home/away/path/day/query", 422)
    for case in data.cases:
        fields = [field for text in strings(case.node) for field in TOKEN.findall(text)]
        if fields and case.case_id not in MATCH_CASES:
            reject("MATCH_BINDING_INVALID", "动态赛事只能用于S01/S02/S06/S07/S09/S15", 422)
        # Never bind targets' scheme/origin, HTTP methods, or assertion types.
        node = case.node
        for text in [node.get("driver", ""), node.get("input", {}).get("method", "GET")]:
            if TOKEN.search(text):
                reject("MATCH_BINDING_INVALID", "动态数据不能改变执行方式", 422)
        for assertion in node.get("assertions", []):
            if any(
                TOKEN.search(str(assertion.get(key, ""))) for key in ("type", "path", "assertion_key", "oracle_ref")
            ):
                reject("MATCH_BINDING_INVALID", "动态数据只能改变断言预期，不能改变断言类型或来源", 422)
        for text in strings(node.get("input", {})):
            if text.startswith(("http://", "https://")):
                parsed = urlsplit(text)
                if TOKEN.search(parsed.netloc):
                    reject("MATCH_BINDING_INVALID", "动态数据不能改变目标主机", 422)


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.hrefs.extend(v for k, v in attrs if k == "href" and v)


def choose_match(body, html, now):
    """Deduplicate nested groups, exclude ended/conflicting records and external hrefs."""
    if not isinstance(body, dict) or body.get("status") != 200:
        return None
    grouped = {}
    for item in select(body, "$..match[*]")[:5000]:
        if not isinstance(item, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", str(item.get("id", ""))):
            continue
        grouped.setdefault(item["id"], []).append(item)
    parser = Links()
    parser.feed(html)
    paths = {}
    for href in parser.hrefs[:10000]:
        url = urlsplit(urljoin(WEB + "/", href))
        if url.scheme != "https" or url.netloc != urlsplit(WEB).netloc or url.query or url.fragment:
            continue
        match = re.fullmatch(r"/football/match-[a-zA-Z0-9._~-]+/live/([A-Za-z0-9_-]{1,80})", url.path)
        if match:
            paths.setdefault(match[1], url.path)
    candidates = []
    for identity, records in grouped.items():
        signatures = set()
        for row in records:
            signatures.add(
                tuple(
                    str(value)
                    for value in (
                        row.get("status_id"),
                        row.get("match_time"),
                        (row.get("home_team") or {}).get("id"),
                        (row.get("home_team") or {}).get("name"),
                        (row.get("away_team") or {}).get("id"),
                        (row.get("away_team") or {}).get("name"),
                        (row.get("real_time_data") or {}).get("status_id", row.get("status_id")),
                    )
                )
            )
        row = records[0]
        status = row.get("status_id")
        start = row.get("match_time")
        home, away = (row.get("home_team") or {}).get("name"), (row.get("away_team") or {}).get("name")
        if (
            len(signatures) != 1
            or type(status) is not int
            or status not in LIVE_STATUSES
            or type(start) is not int
            or not 0 <= now.timestamp() - start <= 4 * 3600
            or (row.get("real_time_data") or {}).get("status_id", status) != status
            or identity not in paths
            or row.get("is_blocked")
            or row.get("seo_blocked")
        ):
            continue
        if not all(
            isinstance(name, str) and 1 <= len(name.strip()) <= 200 and "${" not in name for name in (home, away)
        ):
            continue
        candidates.append(
            {
                "id": identity,
                "home": home,
                "away": away,
                "path": paths[identity],
                "status_id": status,
                "match_time": start,
            }
        )
    # Prefer the earlier half, then the most recent kickoff; deterministic within one snapshot.
    candidates.sort(key=lambda row: (row["status_id"] != 2, -row["match_time"], row["id"]))
    return candidates[0] if candidates else None


def discover_match(selection, policy, *, now=None, executor=None):
    now = now or datetime.now(UTC)
    day = now.astimezone(SHANGHAI).strftime("%Y%m%d")
    snapshot = {
        "mode": "live_football",
        "selected_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=selection["max_age_seconds"])).isoformat(),
        "day": day,
        "status": "LIVE_SOURCE_UNAVAILABLE",
        "match": None,
        "observations": [],
    }
    if policy.decision is not PolicyDecision.ALLOW:
        snapshot["message"] = "选赛目标未获得测试环境策略授权。"
        return snapshot
    executor = executor or SafeHttpExecutor()
    responses = []
    for url in (API + "/camel-service/ee/sports_live/home_match?day=" + day, WEB + "/"):
        result = executor.request(SafeRequest(method="GET", url=url, timeout_ms=15000), policy)
        observation = {
            "request": result.request,
            "response": result.response,
            "error": result.error,
            "status_code": result.status_code,
        }
        observation["sha256"] = checksum(observation)
        snapshot["observations"].append(observation)
        if result.error or result.status_code != 200:
            snapshot["message"] = "赛事API或测试首页不可用；未使用旧场次。"
            return snapshot
        if (result.response or {}).get("body_truncated"):
            snapshot.update(
                status="LIVE_SOURCE_TRUNCATED",
                message=f"选赛来源响应被当前{policy.max_response_bytes}字节策略预算截断，未使用不完整正文；需调整该体育环境响应预算后复核。",
            )
            return snapshot
        responses.append((result.response or {}).get("body") or "")
    try:
        body = json.loads(responses[0])
    except (ValueError, TypeError):
        snapshot["message"] = "赛事API未返回完整JSON；未使用旧场次。"
        return snapshot
    reported = (
        (body.get("data") or {}).get("today") if isinstance(body, dict) and isinstance(body.get("data"), dict) else None
    )
    if not isinstance(body, dict) or body.get("status") != 200 or not isinstance(reported, str):
        snapshot["message"] = "赛事业务响应或查询日期未通过校验。"
        return snapshot
    if reported != day:
        try:
            business_date = datetime.strptime(reported, "%Y%m%d").date()
            calendar_date = datetime.strptime(day, "%Y%m%d").date()
            valid = bool(re.fullmatch(r"\d{8}", reported)) and abs((business_date - calendar_date).days) <= 1
        except ValueError:
            valid = False
        if not valid:
            snapshot["message"] = "接口业务日历超出上海日期相邻一天的允许范围，未使用历史场次。"
            return snapshot
        result = executor.request(
            SafeRequest(
                method="GET", url=API + "/camel-service/ee/sports_live/home_match?day=" + reported, timeout_ms=15000
            ),
            policy,
        )
        observation = {
            "request": result.request,
            "response": result.response,
            "error": result.error,
            "status_code": result.status_code,
        }
        observation["sha256"] = checksum(observation)
        snapshot["observations"].append(observation)
        if (result.response or {}).get("body_truncated"):
            snapshot.update(
                status="LIVE_SOURCE_TRUNCATED",
                message=f"业务日期复核响应被当前{policy.max_response_bytes}字节策略预算截断，未使用不完整正文。",
            )
            return snapshot
        try:
            fallback = json.loads((result.response or {}).get("body") or "null")
        except (ValueError, TypeError):
            fallback = None
        if (
            result.error
            or result.status_code != 200
            or not isinstance(fallback, dict)
            or fallback.get("status") != 200
            or not isinstance(fallback.get("data"), dict)
            or fallback["data"].get("today") != reported
        ):
            snapshot["message"] = "业务日期复核未通过，未沿用之前的选赛结果。"
            return snapshot
        snapshot.update(
            calendar_day=day,
            day=reported,
            calendar_note=f"上海日期{day}与接口业务日期{reported}存在跨天差异，已重新查询业务日历；仍只选择近4小时内的进行中赛事。",
        )
        body = fallback
    match = choose_match(body, responses[1], now)
    snapshot.update(
        status="SELECTED" if match else "NO_LIVE_MATCH",
        match=match,
        message="本轮已选择进行中赛事。"
        if match
        else "当前没有满足进行中状态、近期开赛及Test5首页可见条件的足球赛事；其他检查继续。",
    )
    return snapshot


def bind_definition(template, selection):
    """Only replace approved data tokens; never modify suite/workflow approval rows."""
    bound = deepcopy(template)
    match = selection.get("match") or {
        "id": "unavailable",
        "home": "UNAVAILABLE",
        "away": "UNAVAILABLE",
        "path": "/football/match-unavailable/live/unavailable",
    }
    values = {
        **match,
        "path": match["path"].lstrip("/"),
        "day": selection["day"],
        "query": quote(match["home"], safe=""),
    }

    def bind(value):
        if isinstance(value, str):
            return TOKEN.sub(lambda m: str(values[m[1]]), value)
        if isinstance(value, dict):
            return {key: bind(item) for key, item in value.items()}
        if isinstance(value, list):
            return [bind(item) for item in value]
        return value

    bound["cases"] = bind(bound["cases"])
    bound["match_selection"] = None
    bound["fixture_expires_at"] = selection["expires_at"]
    if selection["status"] != "SELECTED":
        for case in bound["cases"]:
            if case["case_id"] in MATCH_CASES:
                if case["node"]["input"].get("sports_business_check") == "search_results":
                    continue
                case["blocked_reason"] = selection["status"] + ": " + selection["message"]
    return bound
