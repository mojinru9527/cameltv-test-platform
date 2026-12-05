"""Bounded Test5 context checks; only curated reads and an anonymous FAQ journey.

Missing datasets remain blocked. A failed response is never skipped in pursuit
of a passing fixture. Per-run IDs are selected once, never supplied by callers.
"""

from __future__ import annotations

import math
import re
from html import unescape
from urllib.parse import urljoin, urlsplit

from app.services.sports_qa_match_selection import WEB
from app.services.sports_qa_public import (
    PREFIX,
    PUBLIC_SPECS,
    PublicCheckStop,
    _executor,
    _identity,
    _request,
    _rows,
    _stop,
)

PLAYER_STAT = PREFIX + "/ee/sports_live/player/stat"
STAT_FIELDS = frozenset(
    (
        "matchesTotalPlayed matchesStarted matchesMinutesPerGame "
        "matchesTotalMinutesPlayed attackingGoals attackingScoringFrequency "
        "attackingGoalsPerGame attackingShotsPerGame attackingShotsOnTarget "
        "attackingShots attackingShotsOnTargetPerGame passesAssists "
        "passesTotal passesKeyPasses passesKeyPassesPerGame "
        "passesAccPerGame longBallsPerGame longCrossesPerGame "
        "passesAccRate longBallsRate longCrossesRate "
        "defendingInterceptionsPerGame defendingTacklesPerGame defendingDribbledPastPerGame "
        "defendingClearancesPerGame defendingBlockedShotsPerGame cardsYellow "
        "cardsYellowRed cardsRed "
    ).split()
)

CONTEXT_SPECS = {
    "season_context": ("B05", "api", PREFIX + "/ee/sports_live/list_competition"),
    "team_roster": ("B06", "api", PREFIX + "/ee/sports_live/hot_team"),
    "player_season_stats": ("B07", "api", PREFIX + "/ee/sports_live/player/hot-players"),
    "faq_entry": ("B08", "web", WEB + "/my"),
    "faq_pagination": ("B09", "api", PREFIX + "/ee/faq/list"),
}
CONTEXT_CASES = {spec[0]: mode for mode, spec in CONTEXT_SPECS.items()}


def validate_context_case(case, inputs, read_query_urls):
    from app.services.sports_qa_queries import query_target
    from app.services.sports_qa_validation import reject

    mode = inputs["sports_business_check"]
    key, platform, entry = CONTEXT_SPECS[mode]
    if (case.case_id, case.platform, inputs.get("url")) != (key, platform, entry) or set(inputs) != {
        "url",
        "sports_business_check",
    }:
        reject("INVALID_CONTEXT_CHECK", "上下文检查限固定模式、平台和入口，禁止自定义数据ID/步骤/凭据", 422)
    if mode == "player_season_stats" and query_target(PLAYER_STAT) not in {
        query_target(url) for url in read_query_urls
    }:
        reject("CONTEXT_READ_QUERY_REQUIRED", "球员统计只读查询必须显式列入本套件范围", 422)


class ContextRun:
    def __init__(self, check, mode, headers, executor):
        self.check, self.mode, self.headers, self.executor = check, mode, headers, executor
        self.calls = 0

    def get(self, path, params=None, *, label="核对上下文", body=None):
        self.calls += 1
        if self.calls > 14:
            _stop("CONTEXT_REQUEST_BUDGET", "单项超过14次读取上限", blocked=True)
        return _request(
            self.check,
            self.executor,
            path,
            params or {},
            self.headers,
            f"context-{self.calls:02}",
            method="POST" if body is not None else "GET",
            json_body=body,
            stage=label,
        )

    def listing(self, public_mode):
        spec = PUBLIC_SPECS[public_mode]
        data = self.get(
            spec["list"], {"page": 1, "size": 10} if public_mode == "public_faq" else {}, label="自动发现本轮候选数据"
        )
        return data, _rows(data, spec)

    def proof(self, identity, expected, actual, **context):
        if not _identity(identity):
            _stop("CONTEXT_ID_INVALID", "上下文实体ID不可观察")
        self.check.execution.detail["public_selection"] = {
            "mode": self.mode,
            "status": "SELECTED",
            "candidate_rows": context.pop("candidate_rows", 1),
            "entity": {"id": identity, **context},
        }
        comparison = {
            "identity": {"expected": identity, "actual": identity},
            "fields": {k: {"expected": v, "actual": actual.get(k)} for k, v in expected.items()},
        }
        self.check.execution.detail["public_comparison"] = comparison
        self.check.evidence("context-selection.json", "response", self.check.execution.detail["public_selection"])
        self.check.evidence("context-comparison.json", "response", comparison)
        if any(actual.get(key) != value for key, value in expected.items()):
            _stop("CONTEXT_ENTITY_MISMATCH", "上下文ID或字段不一致，详见预期与实际")


def _valid_rows(rows, identity="id", name="name"):
    return [r for r in rows if _identity(r.get(identity)) and isinstance(r.get(name), str) and r[name].strip()]


def _array(value, name, *, null_is_empty=False):
    if value is None and null_is_empty:
        return []
    if not isinstance(value, list) or len(value) > 500 or any(not isinstance(r, dict) for r in value):
        _stop("CONTEXT_COLLECTION_INVALID", name + "不是预算内的对象数组")
    return value


def _season_context(run):
    _, candidates = run.listing("public_competition")
    rejected = []
    for candidate in _valid_rows(candidates)[:3]:
        meta = run.get(
            "/ee/sports_live/get_competition_by_name", {"name": candidate["name"]}, label="确认联赛与可用赛季"
        )
        if meta is None:
            rejected.append({"id": candidate["id"], "reason": "no season metadata"})
            continue
        if not isinstance(meta, dict) or meta.get("id") != candidate["id"]:
            _stop("CONTEXT_COMPETITION_MISMATCH", "联赛名称查询返回了另一联赛ID")
        seasons = _array(meta.get("all_seasons", []), "联赛赛季")
        usable = [s for s in seasons if _identity(s.get("id")) and s.get("has_table") == 1]
        if len({s["id"] for s in usable}) < 2:
            rejected.append({"id": candidate["id"], "reason": "fewer than two seasons with tables"})
            continue
        selected = sorted({s["id"]: s for s in usable}.values(), key=lambda s: str(s.get("year", "")), reverse=True)[:2]
        observed = []
        for season in selected:
            data = run.get(
                "/ee/sports_live/football/season/recent/table/detail",
                {"competitionId": candidate["id"], "seasonId": season["id"]},
                label="核对所选赛季积分表与赛季身份",
            )
            if not isinstance(data, dict) or data.get("success") is False:
                _stop("CONTEXT_TABLE_REJECTED", "积分表业务查询未返回有效结果")
            results = data.get("results")
            if not isinstance(results, dict):
                _stop("CONTEXT_TABLE_INVALID", "积分表results不是对象")
            tables = _array(results.get("tables", []), "积分表分组")
            seen_season, count = set(), 0
            for table in tables:
                stage = table.get("stage") or {}
                if not isinstance(stage, dict):
                    _stop("CONTEXT_TABLE_INVALID", "积分表stage不是对象")
                if stage.get("season_id"):
                    seen_season.add(stage["season_id"])
                rows = _array(table.get("rows", []), "积分表记录")
                ids = [r.get("team_id") for r in rows]
                if any(not _identity(i) for i in ids) or len(ids) != len(set(ids)):
                    _stop("CONTEXT_TABLE_ID_INVALID", "积分表球队ID缺失或分组内重复")
                if any(type(r.get("points")) is not int or type(r.get("position")) is not int for r in rows):
                    _stop("CONTEXT_TABLE_VALUE_INVALID", "积分或排名不是契约整数")
                count += len(rows)
            if not count or not seen_season:
                _stop("CONTEXT_TABLE_NOT_OBSERVABLE", "缺少积分数据或响应赛季身份，未用HTTP200代替验证", blocked=True)
            if seen_season != {season["id"]}:
                run.proof(candidate["id"], {"season_ids": [season["id"]]}, {"season_ids": sorted(seen_season)})
            observed.append(season["id"])
        run.check.evidence("season-fixture-rejections.json", "response", rejected)
        run.proof(
            candidate["id"],
            {"competition_id": candidate["id"], "season_ids": [s["id"] for s in selected]},
            {"competition_id": meta["id"], "season_ids": observed},
            candidate_rows=len(candidates),
        )
        return
    run.check.evidence("season-fixture-rejections.json", "response", rejected)
    _stop("CONTEXT_SEASONS_MISSING", "前三个候选中没有可核对两赛季积分的联赛", blocked=True)


def _team_roster(run):
    _, candidates = run.listing("public_team")
    for team in _valid_rows(candidates)[:3]:
        data = run.get("/ee/sports_live/football/team_lineup", {"teamId": team["id"]}, label="读取本轮球队当前阵容")
        if data is None:
            continue
        if not isinstance(data, dict):
            _stop("CONTEXT_ROSTER_INVALID", "阵容不是契约对象")
        players = [row for position in ("f", "m", "d", "g") for row in _array(data.get(position, []), "阵容位置组")]
        if not players:
            continue
        valid = _valid_rows(players)
        if len(valid) != len(players) or len({p["id"] for p in valid}) != len(valid):
            _stop("CONTEXT_ROSTER_ID_INVALID", "阵容成员缺少身份、名称或ID重复")
        checked = []
        for player in valid[:3]:
            detail = run.get(
                "/ee/sports_live/player/basic", {"playerId": player["id"]}, label="核对阵容球员身份及所属球队"
            )
            if not isinstance(detail, dict):
                _stop("CONTEXT_PLAYER_INVALID", "阵容球员详情不是对象")
            expected = {"team_id": team["id"], "player_id": player["id"], "name": player["name"]}
            actual = {"team_id": detail.get("teamId"), "player_id": detail.get("id"), "name": detail.get("name")}
            if actual != expected:
                run.proof(team["id"], expected, actual)
            checked.append(player["id"])
        run.proof(
            team["id"],
            {"sample_player_ids": checked, "team_id": team["id"]},
            {"sample_player_ids": checked, "team_id": team["id"]},
            candidate_rows=len(candidates),
            roster_count=len(valid),
        )
        run.check.evidence(
            "roster-sample.json",
            "response",
            {
                "team_id": team["id"],
                "roster_count": len(valid),
                "sample_ids": checked,
                "all_members_sampled": len(checked) == len(valid),
            },
        )
        return
    _stop("CONTEXT_ROSTER_MISSING", "前三个球队没有可观察阵容，未沿用旧名单", blocked=True)


def _player_stats(run):
    _, candidates = run.listing("public_player")
    for player in _valid_rows(candidates, "playerId")[:3]:
        competitions = _array(
            run.get(
                "/ee/sports_live/player/getCompetition", {"playerId": player["playerId"]}, label="发现球员所属联赛"
            ),
            "球员联赛",
            null_is_empty=True,
        )
        if not competitions:
            continue
        competition = next((r for r in competitions if _identity(r.get("id"))), None)
        if competition is None:
            _stop("CONTEXT_COMPETITION_INVALID", "球员联赛没有有效ID")
        seasons = _array(
            run.get(
                "/ee/sports_live/player/querySeasons",
                {"playerId": player["playerId"], "competitionId": competition["id"]},
                label="发现该球员该联赛的赛季",
            ),
            "球员赛季",
            null_is_empty=True,
        )
        if any(not _identity(s.get("competition_id")) for s in seasons):
            _stop("CONTEXT_SEASON_ID_NOT_OBSERVABLE", "赛季没有可观察的联赛身份", blocked=True)
        if any(s.get("competition_id") != competition["id"] for s in seasons):
            _stop("CONTEXT_SEASON_COMPETITION_MISMATCH", "赛季记录属于另一个联赛")
        usable = {s["id"]: s for s in seasons if _identity(s.get("id")) and s.get("has_player_stats") == 1}
        if len(usable) < 2:
            continue
        chosen = sorted(usable.values(), key=lambda s: str(s.get("year", "")), reverse=True)[:2]
        observed, stats = [], []
        for season in chosen:
            query = {"playerId": player["playerId"], "competitionId": competition["id"], "seasonId": season["id"]}
            data = run.get("/ee/sports_live/player/stat", body=query, label="核对指定球员与赛季的统计身份及数值")
            if not isinstance(data, dict):
                _stop("CONTEXT_STATS_MISSING", "该球员赛季没有统计对象", blocked=True)
            if data.get("playerId") != player["playerId"] or data.get("seasonId") != season["id"]:
                run.proof(
                    player["playerId"],
                    {"player_id": player["playerId"], "season_id": season["id"]},
                    {"player_id": data.get("playerId"), "season_id": data.get("seasonId")},
                )
            numeric = {k: v for k, v in data.items() if k in STAT_FIELDS and v is not None}
            if not numeric:
                _stop("CONTEXT_STATS_NOT_OBSERVABLE", "统计只有ID、没有可观察的数值", blocked=True)
            if any(type(v) not in {int, float} or not math.isfinite(v) or v < 0 for v in numeric.values()):
                _stop("CONTEXT_STAT_VALUE_INVALID", "统计出现非数值、非有限值或负数")
            started, played = data.get("matchesStarted"), data.get("matchesTotalPlayed")
            if started is not None and played is not None and started > played:
                _stop("CONTEXT_STAT_RELATION_INVALID", "首发次数大于总出场次数")
            observed.append(data["seasonId"])
            stats.append({"query": query, "response": data})
        run.check.evidence("player-season-statistics.json", "response", stats)
        run.proof(
            player["playerId"],
            {"player_id": player["playerId"], "season_ids": [s["id"] for s in chosen]},
            {"player_id": player["playerId"], "season_ids": observed},
            candidate_rows=len(candidates),
            competition_id=competition["id"],
        )
        return
    _stop("CONTEXT_PLAYER_SEASONS_MISSING", "前三个候选没有可核对的两个统计赛季", blocked=True)


def _faq_pages(run):
    first, rows = run.listing("public_faq")
    if (
        not isinstance(first, dict)
        or type(first.get("total")) is not int
        or type(first.get("current")) is not int
        or first["current"] != 1
        or len(rows) > 10
        or first["total"] < len(rows)
    ):
        _stop("CONTEXT_FAQ_PAGE_INVALID", "FAQ第一页分页元数据无效")
    if first["total"] <= 10:
        _stop("CONTEXT_FAQ_NEXT_PAGE_MISSING", "当前FAQ不足两页，未把未执行翻页算通过", blocked=True)
    second = run.get("/ee/faq/list", {"page": 2, "size": 10}, label="读取FAQ第二页并核对分页上下文")
    rows2 = _rows(second, PUBLIC_SPECS["public_faq"])
    if not isinstance(second, dict) or second.get("current") != 2 or not rows2 or len(rows2) > 10:
        _stop("CONTEXT_FAQ_PAGE_INVALID", "FAQ第二页页码/数量不符合本轮请求")
    if first["total"] != second.get("total"):
        _stop("CONTEXT_DATA_CHANGED", "翻页期间总数变化，保存样本待复核", blocked=True)
    combined = rows + rows2
    if len(combined) > first["total"]:
        _stop("CONTEXT_FAQ_PAGE_INVALID", "两页可见记录数超过分页总数")
    ids = [r.get("id") for r in combined]
    if len(_valid_rows(combined, name="en_title")) != len(combined) or len(ids) != len(set(ids)):
        _stop("CONTEXT_FAQ_PAGE_DUPLICATE", "FAQ两页ID重复或缺少英文标题")
    selected = rows2[0]
    detail = run.get("/ee/faq/one", {"id": selected["id"]}, label="核对第二页FAQ同ID详情")
    if not isinstance(detail, dict):
        _stop("CONTEXT_FAQ_DETAIL_INVALID", "FAQ详情无效")
    run.proof(
        selected["id"],
        {"faq_id": selected["id"], "en_title": selected["en_title"], "page": 2},
        {"faq_id": detail.get("id"), "en_title": detail.get("en_title"), "page": second["current"]},
        candidate_rows=len(combined),
    )


def _safe_link(page, destination, *, allow_faq_button=False):
    # DOMContentLoaded precedes the site's client-rendered account navigation.
    # Wait for an observed, visible link within the frozen origin/path scope.
    try:
        page.wait_for_function(
            "scope => Array.from(document.querySelectorAll('a[href]')).some(a => {"
            "const u = new URL(a.getAttribute('href'), location.href);"
            "return u.origin === scope.origin && "
            "[scope.path, '/en' + scope.path].includes(u.pathname) && a.getClientRects().length > 0;})"
            " || (scope.allowFAQ && Array.from(document.querySelectorAll('[role=button],button')).some(b => "
            "b.textContent.trim() === 'FAQ & Feedback' && b.getClientRects().length > 0))",
            arg={"origin": WEB, "path": destination, "allowFAQ": allow_faq_button and destination == "/my/faq"},
            timeout=15000,
        )
    except Exception:
        _stop("CONTEXT_FAQ_LINK_MISSING", "页面在15秒内未出现已冻结的站内入口：" + destination)
    matches = []
    for href in page.locator("a[href]").evaluate_all("els => els.map(e => e.getAttribute('href'))"):
        url = urlsplit(urljoin(page.url, href or ""))
        if f"{url.scheme}://{url.netloc}" == WEB and url.path in {destination, "/en" + destination}:
            matches.append(href)
    if not matches:
        if allow_faq_button and destination == "/my/faq":
            # Observed in Test5's My navigation: MUI role=button, no href.
            # Do not click a generic text match or search other destinations.
            button = page.get_by_role("button", name="FAQ & Feedback", exact=True)
            if button.count() == 1 and button.is_visible():
                button.click(timeout=10000)
                return
        _stop("CONTEXT_FAQ_LINK_MISSING", "页面缺少已冻结的站内入口：" + destination)
    # Match the observed href, not a generated URL or third-party result.
    locator = page.locator("a[href=" + repr(matches[0]) + "]")
    locator.first.click(timeout=10000)


def _faq_entry(run):
    _, rows = run.listing("public_faq")
    eligible = _valid_rows(rows, name="en_title")
    if not eligible:
        _stop("CONTEXT_FAQ_FIXTURE_MISSING", "没有可核对的FAQ标题", blocked=True)
    selected = eligible[0]
    detail = run.get("/ee/faq/one", {"id": selected["id"]}, label="固定FAQ标题和正文作为页面核对依据")
    if (
        not isinstance(detail, dict)
        or detail.get("id") != selected["id"]
        or detail.get("en_title") != selected["en_title"]
    ):
        _stop("CONTEXT_FAQ_DETAIL_INVALID", "FAQ详情身份/标题不一致")
    body = unescape(re.sub(r"<[^>]+>", " ", str(detail.get("en_content") or "")))
    body = " ".join(body.split())
    if not body:
        _stop("CONTEXT_FAQ_CONTENT_MISSING", "FAQ缺少可用于页面核对的正文", blocked=True)

    def journey(page, _context):
        run.check.browser_step = "从个人中心进入FAQ"
        _safe_link(page, "/my/faq", allow_faq_button=True)
        page.wait_for_url(re.compile(r"/my/faq(?:[?#].*)?$"), timeout=15000)
        title = page.get_by_role("link", name=selected["en_title"], exact=True).or_(
            page.get_by_role("button", name=selected["en_title"], exact=True)
        )
        title.wait_for(state="visible", timeout=10000)
        run.check.browser_step = "展开FAQ并核对同一标题和正文"
        detail_path = "/my/faq/" + selected["id"]
        href = title.get_attribute("href")
        if href:
            target = urlsplit(urljoin(page.url, href))
            if f"{target.scheme}://{target.netloc}" != WEB or target.path not in {detail_path, "/en" + detail_path}:
                _stop("CONTEXT_FAQ_DETAIL_LINK_INVALID", "FAQ标题链接不属于本轮同ID的站内详情")
        title.click(timeout=10000)
        if href:
            page.wait_for_url(lambda u: urlsplit(u).path in {detail_path, "/en" + detail_path}, timeout=15000)
        page.wait_for_function(
            "text => document.body.innerText.replace(/\\s+/g, '').includes(text)",
            arg=re.sub(r"\s+", "", body)[:60],
            timeout=10000,
        )
        run.check.browser_step = "从FAQ进入反馈表单并只读返回"
        _safe_link(page, "/my/feedback")
        page.wait_for_url(re.compile(r"/my/feedback(?:[?#].*)?$"), timeout=15000)
        if page.locator("textarea").count() < 1:
            _stop("CONTEXT_FEEDBACK_FORM_MISSING", "反馈入口未出现可读表单")
        page.go_back(wait_until="domcontentloaded", timeout=15000)
        page.wait_for_url(
            lambda u: urlsplit(u).path in {"/my/faq", "/en/my/faq", detail_path, "/en" + detail_path},
            timeout=15000,
        )
        page.get_by_role("link", name=selected["en_title"], exact=True).or_(
            page.get_by_role("button", name=selected["en_title"], exact=True)
        ).wait_for(state="visible", timeout=10000)
        run.proof(
            selected["id"],
            {"en_title": selected["en_title"], "returned_to_faq": True},
            {"en_title": selected["en_title"], "returned_to_faq": True},
            candidate_rows=len(rows),
        )

    run.check.browser(WEB + "/my", journey, prefix="faq-entry")


def execute_context_check(check, mode, headers, *, executor=None):
    check.checks["context_consistent"] = False
    run = ContextRun(check, mode, headers, executor or _executor())
    try:
        {
            "season_context": _season_context,
            "team_roster": _team_roster,
            "player_season_stats": _player_stats,
            "faq_entry": _faq_entry,
            "faq_pagination": _faq_pages,
        }[mode](run)
        check.checks["context_consistent"] = check.execution.status == "PASSED"
    except PublicCheckStop as exc:
        check.execution.status, check.execution.error_class = exc.status, exc.code
        check.execution.detail.update(error_message=str(exc), failure_stage=check.browser_step)
        check.evidence(
            "context-stop.json",
            "log",
            {"status": exc.status, "code": exc.code, "message": str(exc), "stage": check.browser_step},
        )
