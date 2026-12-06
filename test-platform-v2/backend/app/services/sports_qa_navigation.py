"""Fixed anonymous Test5 navigation checks; no external links or form submits."""
from __future__ import annotations

import json
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError, expect

from app.services.sports_qa_match_selection import WEB
from app.services.sports_qa_public import PublicCheckStop, _stop

NAVIGATION_SPECS = {
    "site_navigation": "B10",
    "sport_switch": "B11",
    "responsive_navigation": "B12",
    "sport_switch_modules_v2": "B11",
    "responsive_navigation_ops_v2": "B12",
}
MATCH_PREFIXES = {"football": "/football/match-", "basketball": "/basketball/game/match-"}
SHARED_MODULES = ("Live Matches", "Prediction", "Competitions", "All News")
NAVIGATION_CASES = {
    "B10": "site_navigation", "B11": "sport_switch", "B12": "responsive_navigation",
}
NAVIGATION_VARIANTS = {
    "B11": {"sport_switch_modules_v2"}, "B12": {"responsive_navigation_ops_v2"},
}
NAVIGATION_TARGETS = {
    "Home": "/", "Prediction": "/tips", "News": "/q/news", "My": "/my",
    "Terms and Policy": "/terms", "Feedback": "/my/feedback",
}


def validate_navigation_case(case, inputs, driver):
    from app.services.sports_qa_validation import reject

    if (
        NAVIGATION_SPECS[inputs["sports_business_check"]] != case.case_id
        or case.platform != "web" or driver != "playwright"
        or inputs.get("url") != WEB + "/"
        or set(inputs) != {"url", "sports_business_check"}
    ):
        reject("INVALID_NAVIGATION_CHECK", "导航检查只允许固定匿名入口和模式，禁止自定义目标/步骤/凭据", 422)


def _path(page, path):
    current = urlsplit(page.url)
    return f"{current.scheme}://{current.netloc}" == WEB and current.path == path


def _home(check, page):
    check.browser_step = "核对首页主体与站点身份"
    expect(page.locator("h1")).to_contain_text("Football", timeout=15000)
    expect(page.locator("body")).to_contain_text("Live Matches", timeout=15000)
    expect(page.locator("body")).to_contain_text("All News", timeout=15000)
    if not _path(page, "/"):
        _stop("NAVIGATION_HOME_ORIGIN", "首页实际地址不属于已批准的Test5入口")
    if urlsplit(WEB).scheme == "https" and not check.policy.verify_tls:
        _stop("NAVIGATION_TLS_REQUIRED", "首页检查必须保留证书验证", blocked=True)


def _links(page):
    return page.locator("a[href]").evaluate_all(
        "els => els.map(a => ({href:a.getAttribute('href'), title:a.getAttribute('title') || '', "
        "text:a.textContent.trim(), visible:a.getClientRects().length>0}))"
    )


def _target(href, path):
    url = urlsplit(urljoin(WEB + "/", href or ""))
    if f"{url.scheme}://{url.netloc}" != WEB or url.path != path:
        _stop("NAVIGATION_LINK_MISMATCH", "导航链接不属于已确认的站内目标：" + path)


def _click_path(page, path, *, scope=""):
    candidates = [
        link for link in _links(page) if link["visible"] and urlsplit(urljoin(WEB, link["href"])).path == path
    ]
    if not candidates:
        _stop("NAVIGATION_ENTRY_MISSING", "没有可操作的站内入口：" + path)
    href = candidates[0]["href"]
    _target(href, path)
    locator = page.locator(scope + "a[href=" + json.dumps(href) + "]:visible").first
    locator.click(timeout=10000)
    # The journey verifies the destination's business content separately. A
    # pending image must not turn a completed route change into a timeout.
    page.wait_for_url(lambda value: _path_value(value, path), wait_until="commit", timeout=30000)


def _path_value(value, path):
    parsed = urlsplit(value)
    return f"{parsed.scheme}://{parsed.netloc}" == WEB and parsed.path == path


def _proof(check, mode, observations, *, persist=True):
    check.execution.detail["public_selection"] = {
        "mode": mode, "status": "OBSERVED", "candidate_rows": len(observations), "entity": {"id": mode},
    }
    check.execution.detail["public_comparison"] = {
        "identity": {"expected": WEB, "actual": WEB},
        "fields": {"observations": {
            "expected": "fixed same-origin controls and business content", "actual": observations,
        }},
    }
    if persist:
        check.evidence(mode + "-observations.json", "response", observations)


def _site_navigation(check):
    observed = []

    def journey(page, _context):
        _home(check, page)
        check.browser_step = "核对首页标识资源及全局导航、页脚目标"
        page.wait_for_function(
            "() => {const i=document.querySelector('header img[alt=\"Camel Live\"]');"
            "return i && i.complete && i.naturalWidth>0}", timeout=15000,
        )
        logo = page.locator('header img[alt="Camel Live"]').first
        logo_url = urlsplit(urljoin(WEB, logo.get_attribute("src") or ""))
        if f"{logo_url.scheme}://{logo_url.netloc}" != WEB:
            _stop("NAVIGATION_LOGO_ORIGIN", "必要首页标识资源不属于本批站点")
        links = _links(page)
        if len(links) > 2500:
            _stop("NAVIGATION_LINK_BUDGET", "首页链接超过采样预算", blocked=True)
        for title, path in NAVIGATION_TARGETS.items():
            matched = [link for link in links if link["title"] == title]
            if not matched:
                _stop("NAVIGATION_ENTRY_MISSING", "导航或页脚缺少入口：" + title)
            for link in matched:
                _target(link["href"], path)
            observed.append({"title": title, "path": path, "count": len(matched)})
        check.browser_step = "从首页页脚进入反馈并只读返回"
        feedback = page.locator('a[title="Feedback"]').first
        feedback.scroll_into_view_if_needed(timeout=10000)
        _target(feedback.get_attribute("href"), "/my/feedback")
        feedback.click(timeout=10000)
        page.wait_for_url(lambda value: _path_value(value, "/my/feedback"), timeout=15000)
        expect(page.locator("textarea").first).to_be_visible(timeout=15000)
        page.go_back(wait_until="domcontentloaded", timeout=15000)
        _home(check, page)
        observed.append({"feedback_form_visible": True, "returned_home": True, "submitted": False})
        _proof(check, "site_navigation", observed)

    check.browser(WEB + "/", journey, prefix="site-navigation")


def _sport_switch(check, *, modules=False):
    observed = []

    def sample(page, sport, path):
        check.browser_step = "核对" + sport + "选中态、主体及同球类比赛入口"
        expect(page.locator("h1")).to_contain_text(sport.title(), timeout=15000)
        active = page.locator('nav[aria-label="Sports categories"] a[aria-current="page"]')
        expect(active).to_have_count(1, timeout=15000)
        _target(active.get_attribute("href"), path)
        if not _path(page, path):
            _stop("NAVIGATION_SPORT_ORIGIN", "球类页面实际地址不符")
        module_rows = []
        if modules:
            for title in SHARED_MODULES:
                role = "button" if title in {"Prediction", "Competitions"} else "heading"
                expect(page.get_by_role(role, name=title, exact=True).first).to_be_visible(timeout=15000)
                module_rows.append(title)
        prefix = MATCH_PREFIXES[sport]
        # Content can hydrate after the URL/title; sample only once the current
        # sport's real route is visible, with a bounded data-readiness window.
        try:
            page.locator('a[href^=' + json.dumps(prefix) + ']:visible').first.wait_for(
                state="visible", timeout=15000,
            )
        except PlaywrightTimeoutError:
            _stop("NAVIGATION_MATCH_FIXTURE_MISSING", "本轮页面没有可核对的" + sport + "比赛入口", blocked=True)
        matches = []
        for link in _links(page):
            target = urlsplit(urljoin(WEB, link["href"]))
            if modules and link["visible"] and any(
                target.path.startswith(other_prefix)
                for other_sport, other_prefix in MATCH_PREFIXES.items() if other_sport != sport
            ):
                _stop("NAVIGATION_STALE_SPORT_DATA", "球类切换后仍显示其他球类比赛入口")
            if link["visible"] and target.path.startswith(prefix):
                if f"{target.scheme}://{target.netloc}" != WEB:
                    _stop("NAVIGATION_MATCH_ORIGIN", "比赛入口跳出已批准站点")
                matches.append(target.path)
        if not matches:
            _stop("NAVIGATION_MATCH_FIXTURE_MISSING", "本轮页面没有可核对的" + sport + "比赛入口", blocked=True)
        observed.append({
            "sport": sport, "path": path, "selected": True,
            "match_paths": sorted(set(matches))[:3], "shared_modules": module_rows,
        })
        _proof(check, "sport_switch", observed, persist=False)

    def journey(page, _context):
        _home(check, page)
        sample(page, "football", "/")
        _click_path(page, "/basketball", scope='nav[aria-label="Sports categories"] ')
        sample(page, "basketball", "/basketball")
        _click_path(page, "/", scope='nav[aria-label="Sports categories"] ')
        sample(page, "football", "/")
        _proof(check, "sport_switch", observed)

    check.browser(WEB + "/", journey, prefix="sport-switch")


def _responsive(check, *, operations_hidden=False):
    observed = []
    for width, height, selector, expected in (
        (390, 844, ".indexTab a", {"/", "/q/news", "/my"} if operations_hidden
         else {"/", "/tips", "/q/news", "/my"}),
        (1440, 900, '.sportCategory a', {"/", "/basketball"}),
    ):
        def journey(page, _context, *, width=width, height=height, selector=selector, expected=expected):
            _home(check, page)
            check.browser_step = f"核对{width}像素下的导航触达和横向布局"
            page.locator(selector).first.wait_for(state="visible", timeout=15000)
            layout = page.evaluate(
                "selector => ({width:innerWidth, scroll:document.documentElement.scrollWidth, "
                "controls:Array.from(document.querySelectorAll(selector)).map(a=>{"
                "const r=a.getBoundingClientRect(); const x=r.left+r.width/2, y=r.top+r.height/2;"
                "const hit=document.elementFromPoint(x,y); return {href:a.getAttribute('href'),"
                "visible:r.width>0&&r.height>0, inside:x>=0&&x<innerWidth&&y>=0&&y<innerHeight,"
                "reachable:!!hit&&(a===hit||a.contains(hit))}})})", selector,
            )
            targets = set()
            failures = []
            def require(key, passed):
                if not check.require(key, passed):
                    failures.append(key)

            for control in layout["controls"]:
                url = urlsplit(urljoin(WEB, control["href"] or ""))
                if control["visible"]:
                    _target(control["href"], url.path)
                    targets.add(url.path)
                    require(f"control_reachable_{width}_{url.path}", control["inside"] and control["reachable"])
            require(f"navigation_targets_{width}", expected <= targets)
            if operations_hidden and width == 390:
                require("prediction_hidden_by_operations", "/tips" not in targets)
            require(f"no_horizontal_overflow_{width}", layout["scroll"] <= layout["width"] + 2)
            observed.append({
                "viewport": {"width": width, "height": height}, **layout,
                "missing_targets": sorted(expected - targets), "failed_checks": failures,
                "expected_targets": sorted(expected),
                "prediction_policy": "USER-20261206:hidden" if operations_hidden else "legacy-visible",
            })
            if failures:
                check.execution.detail["failure_stage"] = check.browser_step
            _proof(check, "responsive_navigation", observed, persist=False)

        check.browser(WEB + "/", journey, viewport={"width": width, "height": height}, prefix=f"navigation-{width}")
        # Preserve failures while collecting the other approved viewport too.
    _proof(check, "responsive_navigation", observed)


def execute_navigation_check(check, mode):
    check.checks["navigation_consistent"] = False
    try:
        handlers = {
            "site_navigation": _site_navigation, "sport_switch": _sport_switch, "responsive_navigation": _responsive,
            "sport_switch_modules_v2": lambda value: _sport_switch(value, modules=True),
            "responsive_navigation_ops_v2": lambda value: _responsive(value, operations_hidden=True),
        }
        handlers[mode](check)
        check.checks["navigation_consistent"] = check.execution.status == "PASSED"
    except PublicCheckStop as exc:
        check.execution.status, check.execution.error_class = exc.status, exc.code
        check.execution.detail.update(error_message=str(exc), failure_stage=check.browser_step)
        check.evidence(
            "navigation-stop.json", "log", {"code": exc.code, "message": str(exc), "stage": check.browser_step}
        )
