"""Bounded sports business checks: account lifecycle and configured news placement."""

from __future__ import annotations

import json
import os
import re
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit

import httpx
from playwright.sync_api import sync_playwright

from app.aiqe.schemas.contracts import EvidenceFile
from app.aiqe.security import SafeTargetValidator, pinned_dns
from app.aiqe.services.evidence_redactor import redact
from app.aiqe.services.node_executor import NodeExecution
from app.services.sports_qa_auth import ADMIN_HEADERS, ADMIN_ORIGIN, SportsAuthError
from app.services.sports_qa_evidence import sanitize_trace
from app.services.sports_qa_match_selection import API, WEB, Links
from app.services.sports_qa_public import PUBLIC_CASES, PUBLIC_MODES, PublicCheckStop
from app.services.sports_qa_context import CONTEXT_CASES, CONTEXT_SPECS
from app.services.sports_qa_navigation import NAVIGATION_CASES, NAVIGATION_SPECS, NAVIGATION_VARIANTS
from app.services.sports_qa_entity_pages import ENTITY_PAGE_CASES, ENTITY_PAGE_SPECS

API_HEADERS = {"node": "camel", "AppVersion": "20.0.0.0", "Device": "WEB", "region": "XM", "Accept-Language": "en"}
FIXTURE_POSTS = {
    API + "/account-service/ee/client/demo/login",
    API + "/account-service/ee/client/logout",
    ADMIN_ORIGIN + "/ee/sports_live/News/query",
}
BUSINESS_CASES = {
    **PUBLIC_CASES,
    **CONTEXT_CASES,
    **NAVIGATION_CASES,
    **ENTITY_PAGE_CASES,
    "S04": "news_api",
    "S05": "user_auth",
    "S08": "news_web",
    "S10": "user_login_logout",
    "S12": "admin_news",
    "S13": "readonly_role",
    "S14": "news_mapping",
}
BUSINESS_VARIANTS = {
    "S09": {"search_results"}, "S10": {"user_login_modal"}, "S13": {"admin_session_access"},
    **NAVIGATION_VARIANTS,
}


class BrowserDocumentError(RuntimeError):
    """The target served an HTTP error page instead of the expected application."""


def credential_cookie_values(cookies):
    """Locale/country flags are public data, not short secret substrings in images."""
    return [
        cookie["value"]
        for cookie in cookies
        if re.search(r"auth|session|token", cookie["name"], re.I) and len(cookie["value"]) >= 8
    ]


class BusinessCheck:
    def __init__(self, policy):
        self.policy = policy
        self.secrets = []
        self.execution = NodeExecution(status="PASSED", detail={}, data={"json": {"checks": {}}})
        self.checks = self.execution.data["json"]["checks"]
        self.browser_step = "打开业务页面"

    def request_policy(self, url, method, headers):
        # Expiry stops new work, but an already-owned session still needs a bounded exit.
        from dataclasses import replace
        from datetime import UTC, datetime, timedelta

        expiry = getattr(self.policy, "expires_at", None)
        token = next((value for key, value in headers.items() if key.lower() == "accesstoken"), None)
        if (
            expiry is not None
            and expiry <= datetime.now(UTC)
            and method == "POST"
            and url == API + "/account-service/ee/client/logout"
            and token
            and token in self.secrets
        ):
            return replace(self.policy, expires_at=datetime.now(UTC) + timedelta(seconds=30))
        return self.policy

    def request(self, client, method, url, *, name, **kwargs):
        # Login/logout are fixed fixture operations, never a general POST policy grant.
        target = SafeTargetValidator().validate(
            url,
            self.request_policy(url, method, kwargs.get("headers") or client.headers),
            method="GET" if method == "POST" and url in FIXTURE_POSTS else method,
        )
        with pinned_dns({target.hostname: target.resolved_ips}):
            response = client.request(method, url, **kwargs)
        request = {
            "method": method,
            "url": url,
            "params": kwargs.get("params"),
            "data": kwargs.get("data"),
            "json": kwargs.get("json"),
            "headers": dict(kwargs.get("headers") or client.headers),
        }
        self.evidence(name + ".request.json", "request", request)
        self.evidence(name + ".response.json", "response", {"status_code": response.status_code, "body": response.text})
        return response

    def evidence(self, name, kind, value):
        cleaned = redact(
            value, known_secrets=self.secrets, extra_sensitive_fields=("accessToken", "userSig", "uid", "userId")
        )
        self.execution.evidence.append(
            EvidenceFile(
                name=name,
                artifact_type=kind,
                mime_type="application/json",
                content=json.dumps(cleaned, ensure_ascii=False).encode(),
            )
        )

    def require(self, key, passed):
        self.checks[key] = bool(passed)
        if not passed:
            self.execution.status, self.execution.error_class = "FAILED", "BUSINESS_CHECK_MISMATCH"
            self.execution.detail["error_message"] = "业务核对未满足预期：" + key
        return bool(passed)

    def navigate(self, page, url):
        self.browser_step = "打开页面 " + url
        response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if response is not None and response.status >= 400:
            self.evidence(
                "browser-document.response.json", "response", {"url": response.url, "status_code": response.status}
            )
            raise BrowserDocumentError(f"页面返回 HTTP {response.status}，未进入业务页面")
        self.browser_step = "核对页面业务内容"

    def browser(
        self, url, callback, *, state=None, auth=None, admin=False, auth_ui=False, viewport=None, prefix="business"
    ):
        with tempfile.TemporaryDirectory(prefix="sports-business-") as folder, sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport=viewport or {"width": 1440, "height": 900},
                service_workers="block",
                storage_state=state,
                extra_http_headers=ADMIN_HEADERS if admin else {},
            )
            if auth:
                context.add_cookies([{"name": "auth", "value": quote(json.dumps(auth), safe=""), "url": WEB + "/"}])
            context.tracing.start(screenshots=False, snapshots=True, sources=False)
            validator = SafeTargetValidator()

            def route(request_route):
                try:
                    validator.validate(
                        request_route.request.url,
                        self.request_policy(
                            request_route.request.url, request_route.request.method, request_route.request.headers
                        ),
                        method=(
                            "GET"
                            if (auth or auth_ui)
                            and request_route.request.method == "POST"
                            and request_route.request.url
                            in {
                                API + "/account-service/ee/client/logout",
                                *({API + "/account-service/ee/client/demo/login"} if auth_ui else set()),
                            }
                            else request_route.request.method
                        ),
                    )
                except Exception:
                    request_route.abort()
                    return
                request_route.continue_()

            context.route("**/*", route)
            page = context.new_page()
            try:
                self.navigate(page, url)
                callback(page, context)
            except Exception as exc:
                import traceback

                self.execution.detail["failure_stage"] = self.browser_step
                self.evidence(
                    prefix + "-exception.json",
                    "log",
                    {
                        "stage": self.browser_step,
                        "exception": type(exc).__name__,
                        "stack": traceback.format_exc(limit=12),
                    },
                )
                if isinstance(exc, PublicCheckStop):
                    self.checks["browser_journey"] = False
                    self.execution.status, self.execution.error_class = exc.status, exc.code
                else:
                    self.require("browser_journey", False)
                    self.execution.error_class = (
                        "BROWSER_HTTP_ERROR" if isinstance(exc, BrowserDocumentError)
                        else "BROWSER_BUSINESS_CHECK_FAILED"
                    )
                message = str(redact(str(exc), known_secrets=self.secrets))[:300]
                self.execution.detail["error_message"] = f"{self.browser_step}：{type(exc).__name__}: {message}"
            finally:
                self.execution.data["url"] = page.url
                self.execution.detail["url"] = page.url
                try:
                    text = page.locator("body").inner_text(timeout=3000)
                    self.execution.data["body_text"] = redact(text, known_secrets=self.secrets)
                    masks = [page.locator("input"), page.locator("cite.adminName")]
                    if auth or auth_ui:
                        masks.append(
                            page.locator("header, .header, .homeHeader, .sidebar-user-id, .sidebar-user-nickname")
                        )
                    self.execution.evidence.append(
                        EvidenceFile(
                            name=prefix + ".png",
                            artifact_type="screenshot",
                            mime_type="image/png",
                            content=page.screenshot(mask=masks, timeout=10000),
                        )
                    )
                finally:
                    try:
                        self.browser_step = "归档浏览器Trace"
                        trace = Path(folder) / "trace.zip"
                        context.tracing.stop(path=str(trace))
                        size = trace.stat().st_size
                        self.execution.detail.setdefault("resource_observations", []).append(
                            {"stage": self.browser_step, "trace_bytes": size}
                        )
                        if size > 20 * 1024 * 1024:
                            raise MemoryError("Trace exceeds the 20 MiB input budget")
                        values = credential_cookie_values(context.cookies())
                        self.execution.evidence.append(
                            EvidenceFile(
                                name=prefix + ".trace.zip",
                                artifact_type="trace",
                                mime_type="application/zip",
                                content=sanitize_trace(trace.read_bytes(), [*self.secrets, *values]),
                            )
                        )
                    finally:
                        browser.close()


def _payload(response):
    try:
        value = response.json()
        return value if isinstance(value, dict) else {}
    except ValueError:
        return {}


def _user_check(check, mode):
    path = os.environ.get("SPORTS_QA_USER_PROFILE", "")
    if not path:
        raise SportsAuthError("USER_AUTH_FIXTURE_MISSING: 缺少体育用户端本机凭据文件")
    profile = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if (
        profile.get("project_id") != check.policy.project_id
        or profile.get("origin") != WEB
        or profile.get("api_origin") != API
    ):
        raise SportsAuthError("AUTH_PROFILE_SCOPE_MISMATCH: 用户资料不属于体育Test5项目")
    check.secrets.extend([profile["phone"], profile["password"]])
    auth = None
    released = False
    headers = {**API_HEADERS, "deviceId": str(uuid.uuid4())}
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False, headers=headers) as client:
        try:
            result = _payload(
                check.request(
                    client,
                    "POST",
                    API + "/account-service/ee/client/demo/login",
                    name="user-login",
                    data={
                        "countryCode": profile["country_code"],
                        "mobile": profile["phone"],
                        "password": profile["password"],
                    },
                )
            )
            auth = result.get("data") if result.get("status") == 200 else None
            if not auth or not auth.get("token") or not auth.get("userId"):
                raise SportsAuthError("USER_LOGIN_REJECTED: 测试用户登录未获得有效身份")
            check.secrets.extend([auth["token"], str(auth["userId"]), str(auth.get("userSig", ""))])
            # Re-sanitize the login response now that response-issued secrets are known.
            check.execution.evidence = [
                item.model_copy(
                    update={"content": str(redact(item.content.decode(), known_secrets=check.secrets)).encode()}
                )
                for item in check.execution.evidence
            ]
            identity = {"uid": str(auth["userId"]), "accessToken": auth["token"]}
            url = API + "/account-service/ee/client/userInfo"
            valid_response = check.request(
                client, "GET", url, name="user-info-valid", headers=identity, params={"userId": auth["userId"]}
            )
            valid = _payload(valid_response)
            if valid.get("status") != 200:
                check.execution.detail["business_error"] = {
                    "url": url,
                    "http_status": valid_response.status_code,
                    "code": valid.get("code"),
                    "message": valid.get("msg"),
                    "stage": "登录后查询用户身份",
                }
            check.require(
                "authenticated_identity",
                valid.get("status") == 200 and (valid.get("data") or {}).get("userId") == auth["userId"],
            )
            invalid = _payload(
                check.request(
                    client,
                    "GET",
                    url,
                    name="user-info-invalid",
                    headers={**identity, "accessToken": "sports-intentionally-invalid-token"},
                    params={"userId": auth["userId"]},
                )
            )
            check.require("invalid_token_rejected", invalid.get("success") is False and invalid.get("code") == 10000)
            if mode == "user_login_logout":

                def journey(page, context):
                    nonlocal released
                    check.browser_step = "等待My页显示登录用户身份"
                    identity_text = page.locator(".sidebar-user-id").first
                    identity_text.wait_for(state="visible", timeout=10000)
                    check.require(
                        "authenticated_page_identity", identity_text.inner_text().strip() == str(auth["userId"])
                    )
                    check.navigate(page, WEB + "/my/setting")
                    check.browser_step = "等待设置页退出按钮"
                    logout_button = page.locator(".setting-logout")
                    logout_button.wait_for(state="visible", timeout=10000)
                    check.browser_step = "点击退出并等待退出接口响应"
                    with page.expect_response(
                        lambda response: (
                            response.url == API + "/account-service/ee/client/logout"
                            and response.request.method == "POST"
                        ),
                        timeout=15000,
                    ) as pending:
                        logout_button.click()
                    logout_response = pending.value
                    logout = logout_response.json()
                    check.evidence(
                        "user-ui-logout.request.json",
                        "request",
                        {"method": "POST", "url": logout_response.url, "headers": logout_response.request.headers},
                    )
                    check.evidence(
                        "user-ui-logout.response.json",
                        "response",
                        {"status_code": logout_response.status, "body": logout},
                    )
                    released = logout.get("status") == 200 or logout.get("success") is True
                    check.require("logout_accepted", released)
                    revoked = _payload(
                        check.request(
                            client,
                            "GET",
                            url,
                            name="user-info-after-logout",
                            headers=identity,
                            params={"userId": auth["userId"]},
                        )
                    )
                    check.require(
                        "logged_out_token_rejected", revoked.get("success") is False and revoked.get("code") == 10000
                    )
                    try:
                        page.wait_for_url(lambda u: urlsplit(u).path in {"", "/", "/en", "/en/"}, timeout=10000)
                    except Exception:
                        pass
                    check.require("logout_returns_home", urlsplit(page.url).path in {"", "/", "/en", "/en/"})
                    check.execution.detail["user_session_cleanup"] = {
                        "attempted": True,
                        "verified": released,
                        "method": "settings-ui-logout",
                    }

                check.browser(WEB + "/my", journey, auth=auth)
                check.execution.detail["login_method"] = (
                    "真实登录接口创建新会话→My页核对身份→设置页点击退出→验证首页和Token失效；未覆盖登录弹窗提交"
                )
        finally:
            if auth and auth.get("token") and not released:
                response = _payload(
                    check.request(
                        client,
                        "POST",
                        API + "/account-service/ee/client/logout",
                        name="user-session-cleanup",
                        headers={"uid": str(auth["userId"]), "accessToken": auth["token"]},
                        data={},
                    )
                )
                verified = response.get("status") == 200 or response.get("success") is True
                check.execution.detail["user_session_cleanup"] = {"attempted": True, "verified": verified}
                if not verified:
                    raise SportsAuthError("USER_LOGOUT_UNVERIFIED: 用户端会话退出未确认，不能将本次标为通过")


def _news_check(check, mode, admin_client, inputs):
    sports = inputs.get("news_sports", ["football"])
    mappings = []
    with httpx.Client(timeout=20, trust_env=False, follow_redirects=False, headers=API_HEADERS) as client:
        for sport in sports:
            home = WEB + ("/basketball" if sport == "basketball" else "/")
            html = check.request(client, "GET", home, name=sport + "-site-runtime").text
            node = re.search(r"X_NODE\s*:\s*['\"]([^'\"]+)['\"]", html)
            if not node or node[1] != "camel":
                raise SportsAuthError("NEWS_NODE_UNCONFIRMED: 当前站点node无法与已确认配置对应")
            query = {
                "page": 1,
                "size": 30,
                "sorts": [{"key": "top", "sort": "desc"}, {"key": "updateTime", "sort": "desc"}],
                "queryList": [
                    {"isOrNotRange": 0, "key": key, "type": "String", "value1": value, "value2": ""}
                    for key, value in (("language", "0"), ("sportType", sport))
                ],
            }
            listing = _payload(
                check.request(
                    client,
                    "POST",
                    API + "/camel-service/ee/news/list_visible",
                    name=sport + "-visible-list",
                    json=query,
                )
            )
            records = (listing.get("data") or {}).get("records") or []
            links = Links()
            links.feed(html)
            selected = None
            for record in records[:30]:
                slug = str(record.get("news_id") or "")
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", slug):
                    continue
                for href in links.hrefs:
                    parsed = urlsplit(urljoin(home, href))
                    if (
                        parsed.scheme == "https"
                        and parsed.netloc == urlsplit(WEB).netloc
                        and "/news/detail/" in parsed.path
                        and unquote(parsed.path).rstrip("/").endswith("/" + slug)
                    ):
                        selected = record, parsed._replace(query="", fragment="").geturl()
                        break
                if selected:
                    break
            if not selected:
                raise SportsAuthError(
                    "NEWS_FIXTURE_NOT_OBSERVABLE: 当前站点/球类的可见资讯未与首页同一条记录对应，未改取其他站点"
                )
            record, page_url = selected
            detail = _payload(
                check.request(
                    client,
                    "GET",
                    API + "/camel-service/ee/news/get_visible",
                    name=sport + "-detail",
                    params={"id": record["id"]},
                )
            )
            article = detail.get("data") or {}
            check.require(sport + "_api_identity", detail.get("status") == 200 and article.get("id") == record["id"])
            title = record["sport_live_news_title"]
            check.require(sport + "_api_title", article.get("sport_live_news_title") == title)
            mapping = {
                "node": "camel",
                "site": WEB,
                "sport_type": sport,
                "language": "0",
                "id": record["id"],
                "news_id": record["news_id"],
                "title": title,
                "page_url": page_url,
            }
            if mode in {"admin_news", "news_mapping"}:
                if admin_client is None:
                    raise SportsAuthError("ADMIN_SESSION_REQUIRED: 资讯配置需要本轮独占后台登录")
                raw = _payload(
                    check.request(
                        admin_client,
                        "POST",
                        ADMIN_ORIGIN + "/ee/sports_live/News/query",
                        name=sport + "-admin-record",
                        data={
                            "page": 1,
                            "limit": 30,
                            "nodes": "camel",
                            "sportType": sport,
                            "language": "0",
                            "news_id": record["news_id"],
                        },
                    )
                )
                page_data = raw.get("data") or {}
                rows = page_data.get("records", []) if isinstance(page_data, dict) else page_data
                matches = [row for row in rows if row.get("id") == record["id"]]
                if not matches:
                    raise SportsAuthError("ADMIN_RECORD_NOT_OBSERVABLE: 后台查询未返回同一资讯ID，不能把不同记录对应")
                admin_record = matches[0]
                mapping["admin_configuration"] = {
                    key: admin_record.get(key)
                    for key in (
                        "id",
                        "nodes",
                        "sportType",
                        "language",
                        "sport_live_news_show",
                        "audit_status",
                        "kindId",
                    )
                }
                check.require(
                    sport + "_admin_placement",
                    "camel" in (admin_record.get("nodes") or [])
                    and admin_record.get("sportType") == sport
                    and str(admin_record.get("language")) == "0"
                    and str(admin_record.get("sport_live_news_show")) == "1"
                    and str(admin_record.get("audit_status")) == "1",
                )
                check.require(sport + "_admin_title", admin_record.get("sport_live_news_title") == title)
            if mode in {"news_web", "news_mapping"}:

                def observe(page, context, sport=sport, title=title):
                    actual = page.locator("h1").first.inner_text(timeout=10000)
                    check.require(sport + "_web_title", actual.strip() == title.strip())

                check.browser(page_url, observe, prefix=sport + "-web")
            elif mode == "admin_news":
                state = {
                    "cookies": [
                        {
                            "name": c.name,
                            "value": c.value,
                            "domain": c.domain,
                            "path": c.path,
                            "expires": -1,
                            "secure": c.secure,
                            "httpOnly": True,
                            "sameSite": "Lax",
                        }
                        for c in admin_client.cookies.jar
                    ],
                    "origins": [],
                }
                check.browser(
                    ADMIN_ORIGIN + "/ee/sports_live/News/index",
                    lambda page, context: check.require("admin_news_page", page.locator('[name="nodes"]').count() == 1),
                    state=state,
                    admin=True,
                    prefix=sport + "-admin",
                )
            if inputs.get("sync_observation"):
                from app.services.sports_qa_completion import observe_sync

                reference_title = admin_record.get("sport_live_news_title")

                def observe_current(remaining, *, record=record, page_url=page_url, sport=sport):
                    try:
                        current = check.request(
                            client,
                            "GET",
                            API + "/camel-service/ee/news/get_visible",
                            name=sport + "-sync-api",
                            params={"id": record["id"]},
                            timeout=min(5, remaining / 2),
                        ).json()
                        page_response = check.request(
                            client, "GET", page_url, name=sport + "-sync-web", timeout=min(5, remaining / 2)
                        )
                        title_match = re.search(r"<h1\b[^>]*>(.*?)</h1>", page_response.text, re.S | re.I)
                        from html import unescape

                        page_title = unescape(re.sub(r"<[^>]+>", "", title_match[1])).strip() if title_match else None
                        article_now = current.get("data") or {}
                        return {
                            "available": current.get("status") == 200 and page_response.status_code == 200,
                            "identity": article_now.get("id"),
                            "values": {"api_title": article_now.get("sport_live_news_title"), "web_title": page_title},
                        }
                    except (httpx.HTTPError, ValueError):
                        return {"available": False, "identity": None, "values": {}}

                observation = observe_sync(
                    observe_current,
                    record["id"],
                    {"api_title": reference_title, "web_title": reference_title},
                    inputs["sync_observation"],
                )
                check.execution.detail.setdefault("sync_observations", []).append({"sport_type": sport, **observation})
                check.evidence(sport + "-sync-observation.json", "response", observation)
                check.require(sport + "_synchronized_observation", observation["status"] == "CONSISTENT")
            mappings.append(mapping)
    check.execution.detail["news_mapping"] = mappings
    check.checks["news_mapping"] = bool(mappings) and check.execution.status == "PASSED"


def execute_business_check(inputs, policy, admin_client=None):
    mode = inputs["sports_business_check"]
    if mode == "readonly_role":
        return NodeExecution(
            status="BLOCKED",
            error_class="READONLY_ROLE_MISSING",
            detail={
                "error_message": (
                    "只提供了运营管理员账号，尚无独立只读角色；未使用管理员冒充只读用户，也未执行真实修改。"
                )
            },
            data={"blocked": True},
        )
    check = BusinessCheck(policy)
    try:
        if mode in {"user_login_modal", "search_results", "admin_session_access"}:
            from app.services.sports_qa_completion import admin_session_access, search_results, user_login_modal

            if mode == "user_login_modal":
                user_login_modal(check, API_HEADERS)
            elif mode == "search_results":
                search_results(check, API_HEADERS)
            else:
                admin_session_access(check, admin_client)
        elif mode in {"user_auth", "user_login_logout"}:
            _user_check(check, mode)
            check.checks["user_flow"] = all(check.checks.values())
        elif mode in PUBLIC_MODES:
            from app.services.sports_qa_public import execute_public_check

            execute_public_check(check, mode, API_HEADERS)
        elif mode in CONTEXT_SPECS:
            from app.services.sports_qa_context import execute_context_check

            execute_context_check(check, mode, API_HEADERS)
        elif mode in NAVIGATION_SPECS:
            from app.services.sports_qa_navigation import execute_navigation_check

            execute_navigation_check(check, mode)
        elif mode in ENTITY_PAGE_SPECS:
            from app.services.sports_qa_entity_pages import execute_entity_page_check

            execute_entity_page_check(check, mode, API_HEADERS)
        else:
            _news_check(check, mode, admin_client, inputs)
    except SportsAuthError as exc:
        check.execution.status, check.execution.error_class = "BLOCKED", str(exc).split(":", 1)[0]
        check.execution.detail["error_message"] = str(exc)
    except httpx.HTTPError:
        check.execution.status, check.execution.error_class = "BLOCKED", "BUSINESS_NETWORK_UNAVAILABLE"
        check.execution.detail["error_message"] = "业务检查网络不可用，已保留此前证据；账号退出结果另见清理记录"
    except Exception as exc:
        import traceback

        check.execution.detail["failure_stage"] = check.browser_step
        check.evidence(
            "business-exception.json",
            "log",
            {"stage": check.browser_step, "exception": type(exc).__name__, "stack": traceback.format_exc(limit=12)},
        )
        check.execution.status, check.execution.error_class = "ERROR", "BUSINESS_CHECK_ERROR"
        check.execution.detail["error_message"] = (
            type(exc).__name__ + ": " + str(redact(str(exc), known_secrets=check.secrets))[:300]
        )
    check.execution.data = redact(check.execution.data, known_secrets=check.secrets)
    check.execution.detail = redact(check.execution.detail, known_secrets=check.secrets)
    return check.execution
