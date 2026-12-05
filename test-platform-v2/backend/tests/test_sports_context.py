"""Context identity, dataset prerequisites and fixed read-only operation limits."""

from __future__ import annotations

import ipaddress
import json
import threading
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from app.aiqe.security import PolicyDecision, SafeHttpExecutor, SafeTargetValidator, TargetPolicy
from app.schemas.sports_qa import SportsSuiteIn
from app.services import sports_qa_business as business
from app.services import sports_qa_context as context
from app.services.sports_qa_queries import query_target
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]
POLICY = TargetPolicy(
    decision=PolicyDecision.ALLOW,
    project_id=1,
    allowed_hosts=("camel-test5.elelive.cn",),
    allowed_methods=("GET", "POST"),
    read_post_urls=(query_target(context.PLAYER_STAT),),
)


def source_data(request):
    path = request.url.path
    if path.endswith("/list_competition"):
        return {"records": [{"id": "c1", "name": "League"}], "hotRecords": []}
    if path.endswith("/get_competition_by_name"):
        return {
            "id": "c1",
            "name": "League",
            "all_seasons": [{"id": s, "year": y, "has_table": 1} for s, y in [("s2", "2026"), ("s1", "2025")]],
        }
    if path.endswith("/table/detail"):
        return {
            "success": True,
            "results": {
                "tables": [
                    {
                        "stage": {"season_id": request.url.params["seasonId"]},
                        "rows": [{"team_id": "t1", "points": 4, "position": 1}],
                    }
                ]
            },
        }
    if path.endswith("/hot_team"):
        return [{"id": "t1", "name": "Team"}]
    if path.endswith("/team_lineup"):
        return {"f": [{"id": "p1", "name": "Player"}], "m": [], "d": [], "g": []}
    if path.endswith("/player/basic"):
        return {"id": "p1", "name": "Player", "teamId": "t1"}
    if path.endswith("/hot-players"):
        return [{"playerId": "p1", "name": "Player"}]
    if path.endswith("/getCompetition"):
        return [{"id": "c1", "name": "League"}]
    if path.endswith("/querySeasons"):
        return [
            {"id": s, "year": y, "competition_id": "c1", "has_player_stats": 1}
            for s, y in [("s2", "2026"), ("s1", "2025")]
        ]
    if path.endswith("/player/stat"):
        body = json.loads(request.content)
        return {
            "playerId": body["playerId"],
            "seasonId": body["seasonId"],
            "matchesTotalPlayed": 6,
            "matchesStarted": 3,
            "attackingGoals": 2,
        }
    if path.endswith("/faq/list"):
        page = int(request.url.params.get("page", 1))
        numbers = range(1, 11) if page == 1 else range(11, 13)
        return {
            "records": [{"id": f"f{i:02}", "en_title": f"Question {i}"} for i in numbers],
            "current": page,
            "total": 12,
        }
    if path.endswith("/faq/one"):
        identity = request.url.params["id"]
        return {
            "id": identity,
            "en_title": f"Question {int(identity[1:])}",
            "en_content": "A sufficiently long answer for the observed FAQ question.",
        }
    raise AssertionError("Unexpected endpoint: " + path)


def execute(monkeypatch, mode, mutate=None, policy=POLICY):
    calls = []

    def handler(request):
        calls.append(request)
        data = source_data(request)
        data = mutate(request, data) if mutate else data
        return httpx.Response(200, json={"status": 200, "data": data})

    executor = SafeHttpExecutor(
        validator=SafeTargetValidator(resolver=lambda *_: [ipaddress.ip_address("8.8.8.8")]),
        client_factory=lambda _: httpx.Client(transport=httpx.MockTransport(handler), trust_env=False),
    )
    monkeypatch.setattr(context, "_executor", lambda: executor)
    result = business.execute_business_check({"sports_business_check": mode}, policy)
    return result, calls


@pytest.mark.parametrize("mode", ["season_context", "team_roster", "player_season_stats", "faq_pagination"])
def test_context_happy_paths_use_run_discovered_ids_and_keep_evidence(monkeypatch, mode):
    result, calls = execute(monkeypatch, mode)
    assert result.status == "PASSED" and result.data["json"]["checks"]["context_consistent"]
    assert len(calls) <= 14 and result.detail["public_selection"] and result.detail["public_comparison"]
    assert len({e.name for e in result.evidence}) == len(result.evidence)
    if mode == "player_season_stats":
        posts = [c for c in calls if c.method == "POST"]
        assert len(posts) == 2
        assert {json.loads(r.content)["seasonId"] for r in posts} == {"s1", "s2"}
        assert all(json.loads(r.content)["playerId"] == "p1" for r in posts)
    else:
        assert all(c.method == "GET" for c in calls)


@pytest.mark.parametrize(
    "mode,suffix,change,code",
    [
        (
            "season_context",
            "/table/detail",
            lambda d: {
                "success": True,
                "results": {
                    "tables": [
                        {
                            "stage": {"season_id": "another-season"},
                            "rows": [{"team_id": "t1", "position": 1, "points": 1}],
                        }
                    ]
                },
            },
            "CONTEXT_ENTITY_MISMATCH",
        ),
        ("team_roster", "/player/basic", lambda d: {**d, "teamId": "another-team"}, "CONTEXT_ENTITY_MISMATCH"),
        (
            "player_season_stats",
            "/player/stat",
            lambda d: {**d, "seasonId": "another-season"},
            "CONTEXT_ENTITY_MISMATCH",
        ),
        ("player_season_stats", "/player/stat", lambda d: {**d, "attackingGoals": -1}, "CONTEXT_STAT_VALUE_INVALID"),
        ("player_season_stats", "/player/stat", lambda d: {**d, "matchesStarted": 8}, "CONTEXT_STAT_RELATION_INVALID"),
        (
            "player_season_stats",
            "/querySeasons",
            lambda d: [{**s, "competition_id": "another-league"} for s in d],
            "CONTEXT_SEASON_COMPETITION_MISMATCH",
        ),
        (
            "faq_pagination",
            "/faq/list",
            lambda d: {**d, "current": 1} if d["current"] == 2 else d,
            "CONTEXT_FAQ_PAGE_INVALID",
        ),
        (
            "faq_pagination",
            "/faq/list",
            lambda d: {**d, "records": [{"id": "f01", "en_title": "Question 1"}]} if d["current"] == 2 else d,
            "CONTEXT_FAQ_PAGE_DUPLICATE",
        ),
    ],
)
def test_wrong_context_and_bad_statistics_are_failures_not_skipped_fixtures(monkeypatch, mode, suffix, change, code):
    result, _ = execute(
        monkeypatch, mode, lambda request, data: change(data) if request.url.path.endswith(suffix) else data
    )
    assert result.status == "FAILED" and result.error_class == code
    assert not result.data["json"]["checks"]["context_consistent"]
    assert any(e.name == "context-stop.json" for e in result.evidence)


@pytest.mark.parametrize(
    "mode,suffix,empty,code",
    [
        ("season_context", "/get_competition_by_name", {"id": "c1", "all_seasons": []}, "CONTEXT_SEASONS_MISSING"),
        ("team_roster", "/team_lineup", {"f": [], "m": [], "d": [], "g": []}, "CONTEXT_ROSTER_MISSING"),
        ("player_season_stats", "/querySeasons", [], "CONTEXT_PLAYER_SEASONS_MISSING"),
        ("player_season_stats", "/querySeasons", None, "CONTEXT_PLAYER_SEASONS_MISSING"),
        ("player_season_stats", "/getCompetition", None, "CONTEXT_PLAYER_SEASONS_MISSING"),
        ("faq_pagination", "/faq/list", {"records": [], "total": 0, "current": 1}, "CONTEXT_FAQ_NEXT_PAGE_MISSING"),
    ],
)
def test_missing_datasets_are_blocked_with_explicit_reason(monkeypatch, mode, suffix, empty, code):
    result, calls = execute(
        monkeypatch, mode, lambda request, data: empty if request.url.path.endswith(suffix) else data
    )
    assert result.status == "BLOCKED" and result.error_class == code and len(calls) <= 14


def test_player_post_requires_server_endpoint_authority_even_when_post_method_allowed(monkeypatch):
    result, calls = execute(monkeypatch, "player_season_stats", policy=replace(POLICY, read_post_urls=()))
    assert result.status == "BLOCKED" and result.error_class == "PUBLIC_QUERY_NOT_AUTHORIZED"
    assert all(c.method == "GET" for c in calls)


def test_new_and_combined_assets_validate_without_mutating_original_fifteen():
    for filename, count in [("suite.test5-context.json", 5), ("suite.test5-expanded-24.json", 24)]:
        data = json.loads((ROOT / "docs/sports-qa" / filename).read_text(encoding="utf8"))
        assert len(validate_suite(SportsSuiteIn.model_validate(data))["nodes"]) == count
    old = json.loads((ROOT / "docs/sports-qa/suite.test5-completion.json").read_text(encoding="utf8"))
    combined = json.loads((ROOT / "docs/sports-qa/suite.test5-expanded-24.json").read_text(encoding="utf8"))
    assert combined["cases"][:15] == old["cases"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("url", context.PREFIX + "/ee/sports_live/init_season_stats"),
        ("json", {"playerId": "fixed"}),
        ("headers", {"uid": "private"}),
    ],
)
def test_context_cannot_accept_custom_routes_ids_or_secrets(field, value):
    raw = json.loads((ROOT / "docs/sports-qa/suite.test5-context.json").read_text(encoding="utf8"))
    raw["cases"][0]["node"]["input"][field] = value
    with pytest.raises(Exception, match="INVALID_CONTEXT_CHECK"):
        validate_suite(SportsSuiteIn.model_validate(raw))


def test_context_post_is_rejected_without_frozen_suite_read_url():
    raw = json.loads((ROOT / "docs/sports-qa/suite.test5-context.json").read_text(encoding="utf8"))
    raw["read_query_urls"] = []
    with pytest.raises(Exception, match="CONTEXT_READ_QUERY_REQUIRED"):
        validate_suite(SportsSuiteIn.model_validate(raw))


@pytest.mark.parametrize("answer", ["A sufficiently long answer for the observed FAQ question.", "12c"])
@pytest.mark.parametrize("navigation_delay", [0, 150])
@pytest.mark.parametrize("button_entry", [False, True])
@pytest.mark.parametrize("detail_link", [False, True])
def test_faq_entry_real_browser_journey_is_anonymous_and_never_submits(
    monkeypatch, answer, navigation_delay, button_entry, detail_link
):
    paths = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            paths.append(self.path)
            if self.path == "/my":
                text = "<a href='/my/faq'>FAQ &amp; Feedback</a>"
                if button_entry:
                    text = "<div role='button' onclick=\"location.href='/my/faq'\">FAQ &amp; Feedback</div>"
                if navigation_delay:
                    text = (
                        "<div id='navigation'></div><script>setTimeout(() => {"
                        "document.querySelector('#navigation').innerHTML=" + json.dumps(text)
                        + f";}}, {navigation_delay});</script>"
                    )
            elif self.path in {"/my/faq", "/my/faq/f01"}:
                text = (
                    "<button onclick=\"document.querySelector('p').hidden=false\">Question 1</button>"
                    f"<p hidden>{answer}</p>"
                    "<a href='/my/feedback'>Feedback</a>"
                )
                if detail_link:
                    text = (
                        "<a href='/my/faq/f01'>Question 1</a><h2>Question 1</h2>"
                        f"<p>{answer}</p><a href='/my/feedback'>Feedback</a>"
                    )
            elif self.path == "/my/feedback":
                text = "<textarea aria-label='Feedback'></textarea>"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(context, "WEB", f"http://127.0.0.1:{server.server_port}")
    policy = replace(
        POLICY,
        allowed_hosts=("127.0.0.1", "camel-test5.elelive.cn"),
        allowed_ports=(443, server.server_port),
        allow_private_cidrs=("127.0.0.0/8",),
    )
    try:
        def short_answer(request, data):
            if request.url.path.endswith("/faq/one"):
                return {**data, "en_content": f"<p>{answer}</p>"}
            return data

        result, _ = execute(monkeypatch, "faq_entry", mutate=short_answer, policy=policy)
        assert result.status == "PASSED", result.detail
        assert result.data["json"]["checks"]["context_consistent"]
        assert {"/my", "/my/faq", "/my/feedback"} <= set(paths)
        assert any(e.artifact_type == "screenshot" for e in result.evidence)
        assert any(e.artifact_type == "trace" for e in result.evidence)
    finally:
        server.shutdown()
        server.server_close()


def test_faq_entry_empty_body_remains_blocked_before_browser(monkeypatch):
    def empty_body(request, data):
        return {**data, "en_content": "<p> &nbsp; </p>"} if request.url.path.endswith("/faq/one") else data

    result, calls = execute(monkeypatch, "faq_entry", mutate=empty_body)
    assert result.status == "BLOCKED"
    assert result.error_class == "CONTEXT_FAQ_CONTENT_MISSING"
    assert len(calls) == 2
    assert not any(e.artifact_type == "trace" for e in result.evidence)
