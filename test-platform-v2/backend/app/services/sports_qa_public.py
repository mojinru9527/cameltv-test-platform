"""Fixed Test5 public reads: discover an entity once, then verify that exact ID.

No caller-supplied endpoints, account sessions, redirects or fallback fixtures.
These checks cover basic API identity/content only, not entire product modules.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from html import unescape
from typing import NotRequired, TypedDict

import httpx

from app.aiqe.security import SafeHttpExecutor, SafeRequest
from app.services.sports_qa_match_selection import API

PREFIX = API + "/camel-service"


class PublicReadSpec(TypedDict):
    case_id: str
    list: str
    collection: str | None
    alternate_collection: NotRequired[str]
    detail: str
    query: str
    identity: str
    fields: tuple[str, ...]
    optional_list_fields: NotRequired[tuple[str, ...]]
    required_detail_fields: NotRequired[tuple[str, ...]]
    detail_list: bool


PUBLIC_SPECS: dict[str, PublicReadSpec] = {
    "public_competition": {
        "case_id": "B01",
        "list": "/ee/sports_live/list_competition",
        "collection": "records",
        "alternate_collection": "hotRecords",
        "detail": "/ee/sports_live/get_competition",
        "query": "ids",
        "identity": "id",
        "fields": ("name",),
        "detail_list": True,
    },
    "public_team": {
        "case_id": "B02",
        "list": "/ee/sports_live/hot_team",
        "collection": None,
        "detail": "/ee/sports_live/get_team",
        "query": "ids",
        "identity": "id",
        "fields": ("name",),
        "detail_list": True,
    },
    "public_player": {
        "case_id": "B03",
        "list": "/ee/sports_live/player/hot-players",
        "collection": None,
        "detail": "/ee/sports_live/player/basic",
        "query": "playerId",
        "identity": "playerId",
        "fields": ("name",),
        "detail_list": False,
    },
    "public_faq": {
        "case_id": "B04",
        "list": "/ee/faq/list",
        "collection": "records",
        "detail": "/ee/faq/one",
        "query": "id",
        "identity": "id",
        "fields": ("en_title",),
        "optional_list_fields": ("en_content",),
        "required_detail_fields": ("en_content",),
        "detail_list": False,
    },
}
PUBLIC_CASES = {spec["case_id"]: mode for mode, spec in PUBLIC_SPECS.items()}
PUBLIC_MODES = frozenset(PUBLIC_SPECS)
MAX_SELECTION_ROWS = 500


class PublicCheckStop(Exception):
    def __init__(self, status, code, message):
        self.status, self.code = status, code
        super().__init__(message)


def _stop(code, message, *, blocked=False):
    raise PublicCheckStop("BLOCKED" if blocked else "FAILED", code, message)


def _executor():
    # Keep environment proxies out of this isolated Test5 path; policy remains server-owned.
    return SafeHttpExecutor(
        client_factory=lambda policy: httpx.Client(
            trust_env=False,
            verify=policy.verify_tls,
            follow_redirects=False,
        )
    )


def _request(check, executor, path, params, headers, name, *, method="GET", json_body=None, stage=None):
    check.browser_step = stage or ("读取列表并选择本轮数据" if name == "public-list" else "核对本轮同ID详情")
    if method not in {"GET", "POST"} or (method == "POST" and path != "/ee/sports_live/player/stat"):
        _stop("PUBLIC_OPERATION_NOT_REVIEWED", "未登记的公开读取操作", blocked=True)
    if method == "POST":
        from app.services.sports_qa_queries import query_target

        if query_target(PREFIX + path) not in check.policy.read_post_urls:
            _stop("PUBLIC_QUERY_NOT_AUTHORIZED", "球员统计查询未获得服务端逐地址授权", blocked=True)
    expiry = check.policy.expires_at
    if expiry is not None and expiry.replace(tzinfo=expiry.tzinfo or UTC) <= datetime.now(UTC):
        check.execution.detail["transport_error"] = "TARGET_POLICY_EXPIRED"
        _stop("PUBLIC_TARGET_OR_NETWORK_BLOCKED", "目标授权已到期，未发起新的业务请求", blocked=True)
    # A redirect can change endpoint semantics even on the same allowed host.
    policy = replace(check.policy, max_redirects=0)
    result = executor.request(
        SafeRequest(
            method=method,
            url=PREFIX + path,
            params=params,
            headers=headers,
            json_body=json_body,
            timeout_ms=min(policy.read_timeout_ms, 15000),
        ),
        policy,
    )
    check.evidence(name + ".request.json", "request", result.request)
    check.evidence(
        name + ".response.json",
        "response",
        {
            **result.response,
            "error": result.error,
            "error_code": result.error_code,
            "resolution": result.resolution,
            "redirect_chain": result.redirect_chain,
        },
    )
    if result.blocked or result.status_code is None:
        check.execution.detail["transport_error"] = result.error_code
        _stop("PUBLIC_TARGET_OR_NETWORK_BLOCKED", "接口未获得可用响应：" + result.error_code, blocked=True)
    if result.response.get("body_truncated"):
        _stop("PUBLIC_RESPONSE_BUDGET", "响应超过证据预算，未使用截断数据判通过", blocked=True)
    body = result.response.get("body", "")
    try:
        value = json.loads(body)
    except (ValueError, TypeError):
        value = None
    if (
        result.status_code != 200
        or not isinstance(value, dict)
        or type(value.get("status")) is not int
        or value["status"] != 200
    ):
        raw_code = value.get("status", value.get("code")) if isinstance(value, dict) else None
        check.execution.detail["business_error"] = {
            "url": PREFIX + path,
            "stage": name,
            "http_status": result.status_code,
            "code": raw_code if raw_code is None or type(raw_code) in {int, str} else str(raw_code)[:100],
            "message": str(value.get("msg", ""))[:300] if isinstance(value, dict) else "响应不是JSON对象",
        }
        code = (
            "PUBLIC_HTTP_ERROR"
            if result.status_code != 200
            else "PUBLIC_BUSINESS_REJECTED"
            if isinstance(value, dict) and type(value.get("status")) is int
            else "PUBLIC_RESPONSE_INVALID"
        )
        _stop(code, "接口HTTP状态、业务状态或JSON格式不符合冻结预期，详见请求响应证据")
    return value.get("data")


def _rows(data, spec):
    if spec["collection"] is not None:
        if not isinstance(data, dict):
            _stop("PUBLIC_COLLECTION_INVALID", "列表data不是契约对象")
        collections = [spec["collection"]]
        if spec.get("alternate_collection"):
            collections.append(spec["alternate_collection"])
        present = [data[key] for key in collections if key in data]
        if not present or any(not isinstance(rows, list) for rows in present):
            _stop("PUBLIC_COLLECTION_INVALID", "列表集合不符合契约数组")
        data = [row for rows in present for row in rows]
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        _stop("PUBLIC_COLLECTION_INVALID", "列表集合或集合成员不符合契约")
    if len(data) > MAX_SELECTION_ROWS:
        _stop("PUBLIC_SELECTION_BUDGET", "候选实体数量超过单轮选择上限", blocked=True)
    return data


def _identity(value):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and value.strip() == value
        and all(ord(c) >= 32 for c in value)
    )


def _select(check, rows, spec, mode):
    candidates = {}
    for row in rows:
        identity = row.get(spec["identity"])
        if any(
            row.get(key) is not None and not isinstance(row[key], str)
            for key in (spec["identity"], *spec["fields"], *spec.get("optional_list_fields", ()))
        ):
            _stop("PUBLIC_RECORD_INVALID", "候选实体身份或观察字段类型不符合契约")
        # Optional properties may be absent; only fully observable entities are eligible.
        if not _identity(identity) or not all(isinstance(row.get(k), str) and row[k].strip() for k in spec["fields"]):
            continue
        selected = {"id": identity, **{key: row[key] for key in spec["fields"]}}
        selected.update({key: row[key] for key in spec.get("optional_list_fields", ()) if row.get(key) is not None})
        if identity in candidates and candidates[identity] != selected:
            _stop("PUBLIC_AMBIGUOUS_ENTITY", "同一候选ID存在不同字段值，不能任意挑选一条")
        candidates[identity] = selected
    if not candidates:
        check.execution.detail["public_selection"] = {
            "mode": mode,
            "candidate_rows": len(rows),
            "status": "NO_ELIGIBLE_ENTITY",
        }
        _stop("PUBLIC_FIXTURE_EMPTY", "本轮没有满足身份及字段核对条件的实体，未回退到固定ID", blocked=True)
    selected = candidates[sorted(candidates)[0]]
    snapshot = {
        "mode": mode,
        "selected_at": datetime.now(UTC).isoformat(),
        "candidate_rows": len(rows),
        "selection_rule": "first_lexical_id_with_required_observable_fields",
        "source": PREFIX + spec["list"],
        "status": "SELECTED",
        "entity": selected,
    }
    snapshot["sha256"] = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    check.execution.detail["public_selection"] = snapshot
    check.evidence("public-selection.json", "response", snapshot)
    return selected


def execute_public_check(check, mode, headers, *, executor=None):
    check.checks["public_read_consistent"] = False
    spec = PUBLIC_SPECS[mode]
    try:
        executor = executor or _executor()
        listing = _request(
            check,
            executor,
            spec["list"],
            {"page": 1, "size": 10} if mode == "public_faq" else {},
            headers,
            "public-list",
        )
        rows = _rows(listing, spec)
        if mode == "public_faq":
            total = listing.get("total")
            if (
                type(total) is not int
                or total < len(rows)
                or type(listing.get("current")) is not int
                or listing["current"] != 1
                or len(rows) > 10
            ):
                _stop("PUBLIC_PAGE_INVALID", "FAQ分页总数或当前页不符合本轮请求")
        selected = _select(check, rows, spec, mode)
        detail = _request(check, executor, spec["detail"], {spec["query"]: selected["id"]}, headers, "public-detail")
        if spec["detail_list"]:
            if not isinstance(detail, list) or len(detail) != 1:
                _stop("PUBLIC_DETAIL_AMBIGUOUS", "单ID查询未返回唯一详情记录")
            detail = detail[0]
        if not isinstance(detail, dict):
            _stop("PUBLIC_DETAIL_INVALID", "详情不是契约对象")
        compared_fields = (*spec["fields"], *(key for key in spec.get("optional_list_fields", ()) if key in selected))
        observations = {
            "identity": {"expected": selected["id"], "actual": detail.get("id")},
            "fields": {key: {"expected": selected[key], "actual": detail.get(key)} for key in compared_fields},
        }
        for key in spec.get("required_detail_fields", ()):
            observations["fields"].setdefault(
                key, {"expected": "非空英文正文（列表未提供正文）", "actual": detail.get(key)}
            )
        check.execution.detail["public_comparison"] = observations
        check.evidence("public-comparison.json", "response", observations)
        if detail.get("id") != selected["id"] or any(detail.get(key) != selected[key] for key in compared_fields):
            _stop("PUBLIC_ENTITY_MISMATCH", "详情ID或字段与本轮选定列表记录不一致，详见对比证据")
        if any(
            not isinstance(detail.get(key), str) or not unescape(re.sub(r"<[^>]+>", "", detail[key])).strip()
            for key in spec.get("required_detail_fields", ())
        ):
            _stop("PUBLIC_DETAIL_CONTENT_MISSING", "详情没有可核对的英文正文，未把只有标题或空HTML当完整FAQ通过")
        check.checks["public_read_consistent"] = True
    except PublicCheckStop as exc:
        check.execution.status, check.execution.error_class = exc.status, exc.code
        check.execution.detail.update(error_message=str(exc), failure_stage=check.browser_step)
        check.evidence(
            "public-stop.json",
            "log",
            {"status": exc.status, "code": exc.code, "message": str(exc), "stage": check.browser_step},
        )
