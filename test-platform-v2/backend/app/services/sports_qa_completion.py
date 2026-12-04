"""Fixed Test5 UI journeys and bounded, read-only synchronization observations."""

from __future__ import annotations

import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import httpx

from app.services.sports_qa_auth import ADMIN_HEADERS, ADMIN_ORIGIN, SportsAuthError
from app.services.sports_qa_match_selection import API, WEB


def observe_sync(observe, identity, expected, config, *, clock=time.monotonic, sleep=time.sleep):
    start = clock()
    samples, streak, first_match = [], 0, None
    while True:
        value = observe(max(0.01, config["sla_seconds"] - (clock() - start)))
        elapsed = max(0, clock() - start)
        available = value.get("available", True)
        same = value.get("identity") == identity
        matched = available and same and value.get("values") == expected
        samples.append(
            {
                "observed_at": datetime.now(UTC).isoformat(),
                "elapsed_seconds": round(elapsed, 3),
                "available": available,
                "same_identity": same,
                "matches": matched,
                "actual": value,
            }
        )
        streak = streak + 1 if matched else 0
        if matched and first_match is None:
            first_match = elapsed
        if streak >= config["stable_samples"] and elapsed <= config["sla_seconds"]:
            status = "CONSISTENT"
            break
        if elapsed >= config["sla_seconds"]:
            status = "INCONSISTENT" if available and same else "UNVERIFIABLE"
            break
        sleep(min(config["poll_seconds"], config["sla_seconds"] - elapsed))
    return {
        "status": status,
        "identity": identity,
        "expected": expected,
        "samples": samples,
        "sla_seconds": config["sla_seconds"],
        "first_match_seconds": first_match,
        "observation_kind": "READ_ONLY_STABILITY",
        "propagation_delay_seconds": None,
        "propagation_note": "未执行配置写入或观察到已确认的源变更时刻；采样收敛耗时不等于真实传播延迟。",
    }


def user_login_modal(check, api_headers):
    profile = json.loads(Path(os.environ["SPORTS_QA_USER_PROFILE"]).read_text(encoding="utf-8-sig"))
    if (
        profile.get("project_id") != check.policy.project_id
        or profile.get("origin") != WEB
        or profile.get("api_origin") != API
    ):
        raise SportsAuthError("AUTH_PROFILE_SCOPE_MISMATCH: 用户资料不属于体育Test5")
    check.secrets.extend([profile["phone"], profile["password"]])
    auth = {}
    released = False

    def capture(response):
        if response.url == API + "/account-service/ee/client/demo/login" and response.request.method == "POST":
            payload = response.json()
            value = payload.get("data") if payload.get("status") == 200 else None
            if isinstance(value, dict) and value.get("token") and value.get("userId"):
                auth.update(value)
                check.secrets.extend([auth["token"], str(auth["userId"]), str(auth.get("userSig", ""))])
            check.evidence("user-ui-login.response.json", "response", {"status_code": response.status, "body": payload})
            check.evidence(
                "user-ui-login.request.json",
                "request",
                {"url": response.url, "method": "POST", "body": response.request.post_data},
            )

    def journey(page, context):
        nonlocal released
        page.on("response", capture)
        check.browser_step = "打开登录弹窗并选择手机号"
        page.locator(".sidebar-user-nickname").wait_for(state="visible", timeout=15000)
        page.wait_for_function(
            "()=>{let e=document.querySelector('.sidebar-user-nickname');"
            "return e&&Object.keys(e).some(k=>k.startsWith('__reactProps$'))}",
            timeout=15000,
        )
        page.locator(".sidebar-user-nickname").click()
        page.get_by_role("tab", name=re.compile("phone number", re.I)).click(timeout=15000)
        code = str(profile["country_code"]).lstrip("+")
        if not page.locator(".register-mobile .select-label").inner_text().startswith("+" + code + " "):
            page.locator(".register-mobile .select-selected").click()
            page.locator(".select-item").filter(has_text=re.compile(r"^\+" + re.escape(code) + r"\s")).first.click()
        page.locator('input[name="mobile"]').fill(profile["phone"])
        page.locator('input[name="password"]').fill(profile["password"])
        check.browser_step = "提交登录弹窗并核对页面身份"
        with page.expect_response(
            lambda r: r.url == API + "/account-service/ee/client/demo/login" and r.request.method == "POST",
            timeout=20000,
        ):
            page.locator(".register-content .register-button").click()
        if not auth:
            check.require("login_modal_accepted", False)
            return
        check.require("login_modal_accepted", True)
        page.wait_for_function(
            "expected=>document.querySelector('.sidebar-user-id')?.textContent.trim()===expected",
            arg=str(auth["userId"]),
            timeout=15000,
        )
        check.require(
            "authenticated_page_identity", page.locator(".sidebar-user-id").inner_text().strip() == str(auth["userId"])
        )
        check.navigate(page, WEB + "/my/setting")
        check.browser_step = "点击设置页退出并核对返回首页"
        with page.expect_response(
            lambda r: r.url == API + "/account-service/ee/client/logout" and r.request.method == "POST", timeout=15000
        ) as pending:
            page.locator(".setting-logout").click(timeout=10000)
        payload = pending.value.json()
        released = payload.get("status") == 200 or payload.get("success") is True
        check.evidence(
            "user-ui-logout.response.json", "response", {"status_code": pending.value.status, "body": payload}
        )
        check.require("logout_accepted", released)
        page.wait_for_url(lambda u: urlsplit(u).path in {"", "/", "/en", "/en/"}, timeout=10000)
        check.require("logout_returns_home", urlsplit(page.url).path in {"", "/", "/en", "/en/"})

    try:
        check.browser(WEB + "/my", journey, auth_ui=True, prefix="login-modal")
    finally:
        if auth:
            with httpx.Client(timeout=15, trust_env=False, follow_redirects=False, headers=api_headers) as client:
                headers = {"uid": str(auth["userId"]), "accessToken": auth["token"]}
                if not released:
                    result = check.request(
                        client,
                        "POST",
                        API + "/account-service/ee/client/logout",
                        name="user-modal-cleanup",
                        headers=headers,
                        data={},
                    ).json()
                    released = result.get("status") == 200 or result.get("success") is True
                revoked = check.request(
                    client,
                    "GET",
                    API + "/account-service/ee/client/userInfo",
                    name="user-modal-revoked",
                    headers=headers,
                    params={"userId": auth["userId"]},
                ).json()
                invalid = revoked.get("success") is False and revoked.get("code") == 10000
                check.require("logged_out_token_rejected", invalid)
                check.execution.detail["user_session_cleanup"] = {
                    "attempted": True,
                    "verified": released and invalid,
                    "method": "ui-login-settings-logout",
                }
                if not released or not invalid:
                    raise SportsAuthError("USER_LOGOUT_UNVERIFIED: 登录弹窗创建的会话退出未确认")
    check.checks["user_flow"] = bool(auth) and all(check.checks.values())
    check.execution.detail["login_method"] = (
        "My页打开登录弹窗→手机号/区号/密码填写→点击登录→身份核对→设置页点击退出→旧Token失效"
    )


def admin_session_access(check, admin_client):
    if admin_client is None:
        raise SportsAuthError("ADMIN_SESSION_REQUIRED: 使用本轮运营账号正常登录")
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False, headers=ADMIN_HEADERS) as anonymous:
        denied = check.request(anonymous, "GET", ADMIN_ORIGIN + "/main", name="admin-anonymous-access")
        check.require(
            "anonymous_protected_access_denied",
            denied.status_code in {301, 302, 303, 307, 308} and "/login" in denied.headers.get("location", ""),
        )
    response = check.request(admin_client, "GET", ADMIN_ORIGIN + "/nav", name="admin-authorized-navigation")
    check.require(
        "operator_navigation_access", response.status_code == 200 and isinstance(response.json(), (dict, list))
    )
    check.checks["admin_session_access"] = all(check.checks.values())
    from app.services.sports_qa_auth import _state

    check.browser(
        ADMIN_ORIGIN + "/main",
        lambda page, context: check.require(
            "operator_main_page",
            "/login" not in urlsplit(page.url).path and page.locator("cite.adminName").count() == 1,
        ),
        state=_state(admin_client),
        admin=True,
        prefix="operator-access",
    )
    check.checks["admin_session_access"] = all(check.checks.values())
    check.execution.detail["account_scope"] = (
        "现有运营账号访问与匿名隔离；不验证只读角色，不修改角色或业务数据；退出由finally验证"
    )


def search_results(check, headers):
    observations = []
    with httpx.Client(timeout=20, trust_env=False, follow_redirects=False, headers=headers) as client:
        for kind, keyword in (("team", "Liverpool"), ("competition", "English Premier League"), ("news", "Liverpool")):
            response = check.request(
                client,
                "POST",
                API + "/camel-service/ee/search/query",
                name="search-" + kind,
                params={"page": 1, "size": 10, "content": keyword, "type": kind},
            )
            payload = response.json()
            group = (payload.get("data") or {}).get(kind) or {}
            records = group.get("records", [])
            title_key = "sport_live_news_title" if kind == "news" else "name"
            chosen = next(
                (
                    record
                    for record in records
                    if isinstance(record.get(title_key), str) and keyword.casefold() in record[title_key].casefold()
                ),
                None,
            )
            check.require(kind + "_search_result", payload.get("status") == 200 and chosen is not None)
            if chosen is None:
                continue
            title = chosen[title_key]

            def journey(page, context, *, kind=kind, title=title):
                tab = page.locator(".searchCategory-items").filter(has_text=re.compile("^" + kind + "$", re.I))
                tab.click(timeout=15000)
                visible = page.get_by_text(title, exact=True).and_(page.locator(":visible")).first
                visible.wait_for(state="visible", timeout=15000)
                check.require(kind + "_rendered_result", visible.is_visible())

            check.browser(
                WEB + "/search#" + urlencode({"q": keyword, "sport": "football"}),
                journey,
                viewport={"width": 390, "height": 844},
                prefix="search-" + kind,
            )
            observations.append(
                {
                    "category": kind,
                    "keyword": keyword,
                    "entity_id": chosen.get("id"),
                    "title": title,
                    "scope": "仅核对搜索结果，不点击任何结果或校验比赛跳转",
                }
            )
    check.execution.detail["search_results"] = observations
    check.checks["search_results"] = len(observations) == 3 and all(check.checks.values())
