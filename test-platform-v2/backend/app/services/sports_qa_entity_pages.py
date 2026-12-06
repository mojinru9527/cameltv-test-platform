"""Anonymous API-to-page identity checks, using only this round's observed links.

League URLs expose a name, not an ID: this checks API identity and page name,
not an unobservable page ID or a complete season/statistics module.
"""
from __future__ import annotations

import json
from urllib.parse import unquote, urljoin, urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect

from app.services.sports_qa_match_selection import WEB
from app.services.sports_qa_public import (
    PUBLIC_SPECS, PublicCheckStop, _executor, _identity, _request, _rows, _select, _stop,
)

ENTITY_PAGE_SPECS = {
    "competition_page_identity": ("B13", "public_competition", "league"),
    "team_page_identity": ("B14", "public_team", "team"),
    "player_page_identity": ("B15", "public_player", "player"),
}
ENTITY_PAGE_CASES = {spec[0]: mode for mode, spec in ENTITY_PAGE_SPECS.items()}


def validate_entity_page_case(case, inputs, driver):
    from app.services.sports_qa_validation import reject

    if (
        case.case_id != ENTITY_PAGE_SPECS[inputs["sports_business_check"]][0]
        or case.platform != "web" or driver != "playwright" or inputs.get("url") != WEB + "/"
        or set(inputs) != {"url", "sports_business_check"}
    ):
        reject("INVALID_ENTITY_PAGE_CHECK", "实体页面检查限固定匿名入口与模式，禁止指定ID/地址/步骤/凭据", 422)


def _name(value):
    return " ".join(value.split()).casefold()


def _choose(check, rows, spec, kind, links, mode):
    if len(links) > 2500:
        _stop("ENTITY_PAGE_LINK_BUDGET", "页面入口超过2500条预算", blocked=True)
    candidates = {}
    for row in rows:
        identity, name = row.get(spec["identity"]), row.get("name")
        if (identity is not None and not isinstance(identity, str)) or (name is not None and not isinstance(name, str)):
            _stop("ENTITY_PAGE_RECORD_INVALID", "候选身份或名称类型错误")
        if not _identity(identity) or not name or not name.strip():
            continue
        if identity in candidates and candidates[identity]["name"] != name:
            _stop("ENTITY_PAGE_AMBIGUOUS_ID", "同一ID存在不同名称，不能选择")
        candidates[identity] = row
    routes = {}
    for link in links:
        url = urlsplit(urljoin(WEB + "/", link["href"] or ""))
        parts = url.path.split("/")
        if not link["visible"] or len(parts) != (3 if kind == "league" else 4) or parts[1] != kind:
            continue
        slug = unquote(parts[2])
        if not slug or "/" in slug or any(ord(c) < 32 for c in slug):
            continue
        matches = [
            identity for identity, row in candidates.items()
            if _name(row["name"]) == _name(slug) and (kind == "league" or parts[3] == identity)
        ]
        if not matches:
            continue
        if f"{url.scheme}://{url.netloc}" != WEB or url.query or url.fragment:
            _stop("ENTITY_PAGE_UNREVIEWED_LINK", "候选实体入口跳出当前冻结站点或带未登记上下文")
        if len(matches) != 1:
            _stop("ENTITY_PAGE_AMBIGUOUS_NAME", "同名联赛对应多个ID，页面URL无法消除歧义", blocked=True)
        identity = matches[0]
        if identity in routes and routes[identity]["path"] != url.path:
            _stop("ENTITY_PAGE_AMBIGUOUS_ROUTE", "同一实体对应不同页面入口")
        routes[identity] = {"href": link["href"], "path": url.path, "slug": slug}
    if not routes:
        _stop(
            "ENTITY_PAGE_ENTRY_UNAVAILABLE", "本轮列表与当前可见页面没有同一实体入口，未猜测路由或使用旧ID",
            blocked=True,
        )
    eligible = [row for identity, row in candidates.items() if identity in routes]
    selected = _select(check, eligible, spec, mode)
    route = routes[selected["id"]]
    check.execution.detail["public_selection"].update(web_source=WEB + "/", page_route=route["path"])
    check.evidence("entity-page-selection.json", "response", check.execution.detail["public_selection"])
    return selected, route


def _catalog(check, executor, spec, headers):
    try:
        return _request(
            check, executor, spec["list"], {}, headers, "entity-catalog-list", stage="发现本轮实体接口目录",
        )
    except PublicCheckStop:
        error = check.execution.detail.get("business_error") or {}
        if error.get("code") == 404 and error.get("http_status") == 200:
            check.execution.detail["transport_error"] = "CATALOG_HTTP200_CODE404"
            _stop(
                "ENTITY_PAGE_CATALOG_UNAVAILABLE", "实体目录网关返回code404，当前契约不可用，未当作无数据通过",
                blocked=True,
            )
        raise


def execute_entity_page_check(check, mode, headers, *, executor=None):
    check.checks["entity_page_consistent"] = False
    _, public_mode, kind = ENTITY_PAGE_SPECS[mode]
    spec = PUBLIC_SPECS[public_mode]
    executor = executor or _executor()

    def journey(page, _context):
        check.browser_step = "发现本轮接口目录及当前页面可见入口"
        listing = _catalog(check, executor, spec, headers)
        rows = _rows(listing, spec)
        if not rows:
            _stop("ENTITY_PAGE_CATALOG_EMPTY", "本轮目录无实体，未选择固定历史ID", blocked=True)
        try:
            page.locator('a[href*="/' + kind + '/"]:visible').first.wait_for(state="visible", timeout=15000)
        except PlaywrightTimeoutError:
            _stop("ENTITY_PAGE_ENTRY_UNAVAILABLE", "当前页面没有可见的实体入口", blocked=True)
        links = page.locator("a[href]").evaluate_all(
            "els=>els.map(a=>({href:a.getAttribute('href'),visible:a.getClientRects().length>0}))"
        )
        selected, route = _choose(check, rows, spec, kind, links, mode)
        detail = _request(check, executor, spec["detail"], {spec["query"]: selected["id"]}, headers, "entity-detail")
        if spec["detail_list"]:
            if not isinstance(detail, list) or len(detail) != 1:
                _stop("ENTITY_PAGE_DETAIL_INVALID", "同ID接口详情不是唯一对象")
            detail = detail[0]
        if not isinstance(detail, dict):
            _stop("ENTITY_PAGE_DETAIL_INVALID", "实体详情不是契约对象")
        comparison = {
            "identity": {"expected": selected["id"], "actual": detail.get("id")},
            "fields": {"api_name": {"expected": selected["name"], "actual": detail.get("name")}},
        }
        check.execution.detail["public_comparison"] = comparison
        if detail.get("id") != selected["id"] or detail.get("name") != selected["name"]:
            check.evidence("entity-page-comparison.json", "response", comparison)
            _stop("ENTITY_PAGE_DETAIL_MISMATCH", "本轮同ID接口详情身份或名称不一致")
        check.browser_step = "点击本轮观察到的入口并核对页面身份"
        page.locator("a[href=" + json.dumps(route["href"]) + "]:visible").first.click(timeout=10000)
        try:
            page.wait_for_url(
                lambda url: urlsplit(url).netloc == urlsplit(WEB).netloc and urlsplit(url).path == route["path"],
                wait_until="commit", timeout=30000,
            )
            expect(page.locator("h1").first).to_contain_text(selected["name"], timeout=15000)
            actual = urlsplit(page.url)
            check.require("entity_page_same_origin", f"{actual.scheme}://{actual.netloc}" == WEB)
            check.require(
                "entity_page_same_route", actual.path == route["path"] and not actual.query and not actual.fragment,
            )
        finally:
            current = urlsplit(page.url)
            comparison["fields"].update(
                page_heading={"expected": selected["name"], "actual": page.locator("h1").all_text_contents()},
                page_route={"expected": route["path"], "actual": current.path},
                page_identity={
                    "expected": selected["name"] if kind == "league" else selected["id"],
                    "actual": unquote(current.path.split("/")[-1]),
                    "basis": "name-only route; page ID not observable" if kind == "league" else "route ID",
                },
            )
            check.evidence("entity-page-comparison.json", "response", comparison)

    check.browser(WEB + "/", journey, prefix="entity-page-" + kind)
    check.checks["entity_page_consistent"] = check.execution.status == "PASSED"
