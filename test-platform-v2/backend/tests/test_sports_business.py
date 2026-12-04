"""Credentials stay local; fixture writes bounded; placement follows explicit site/sport config."""

import json
import threading
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.services import sports_qa_business as business
from app.schemas.sports_qa import SportsSuiteIn
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]


def test_business_template_keeps_fifteen_and_no_fake_account_prerequisite():
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-15.business.json").read_text(encoding="utf-8"))
    graph = validate_suite(SportsSuiteIn.model_validate(source))
    assert len(graph["nodes"]) == 15
    source["cases"][4]["node"]["input"]["sports_business_check"] = "news_mapping"
    with pytest.raises(Exception, match="INVALID_BUSINESS_CHECK"):
        validate_suite(SportsSuiteIn.model_validate(source))


@pytest.mark.parametrize("network_fails,business_fails", [(False,False),(True,False),(False,True)])
def test_user_auth_masks_issued_credentials_and_always_releases_own_session(monkeypatch, tmp_path, network_fails, business_fails):
    profile = tmp_path / "user.private.json"
    profile.write_text(
        json.dumps(
            {
                "project_id": 1,
                "origin": business.WEB,
                "api_origin": business.API,
                "phone": "18812345678",
                "password": "FixturePass123",
                "country_code": "86",
            }
        )
    )
    monkeypatch.setenv("SPORTS_QA_USER_PROFILE", str(profile))
    monkeypatch.setattr(
        business,
        "SafeTargetValidator",
        lambda: SimpleNamespace(validate=lambda *a, **kw: SimpleNamespace(hostname="test", resolved_ips=[])),
    )
    monkeypatch.setattr(business, "pinned_dns", lambda *a: nullcontext())
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/login"):
            return httpx.Response(
                200,
                json={
                    "status": 200,
                    "data": {
                        "userId": "fixture-identity",
                        "token": "issued-private-token",
                        "userSig": "issued-private-sig",
                    },
                },
            )
        if request.url.path.endswith("/logout"):
            return httpx.Response(200, json={"status": 200})
        if network_fails:
            raise httpx.ReadTimeout("timeout")
        if request.headers.get("accessToken") == "issued-private-token":
            if business_fails:
                return httpx.Response(503, json={"code":-1, "msg":"Backend unavailable"})
            return httpx.Response(200, json={"status": 200, "data": {"userId": "fixture-identity"}})
        return httpx.Response(200, json={"success": False, "code": 10000})

    original = httpx.Client
    monkeypatch.setattr(business.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    result = business.execute_business_check({"sports_business_check": "user_auth"}, SimpleNamespace(project_id=1))
    assert result.status == ("BLOCKED" if network_fails else "FAILED" if business_fails else "PASSED")
    if business_fails:
        assert result.detail["business_error"]["http_status"] == 503
        assert result.detail["business_error"]["code"] == -1
    assert requests[-1].endswith("/logout")
    assert result.detail["user_session_cleanup"]["verified"]
    evidence = b"".join(item.content for item in result.evidence)
    for value in (b"18812345678", b"FixturePass123", b"issued-private-token", b"issued-private-sig"):
        assert value not in evidence


@pytest.mark.parametrize("configured", [True, False])
def test_news_mapping_requires_same_id_node_sport_display_and_title(monkeypatch, configured):
    check = business.BusinessCheck(SimpleNamespace(project_id=1))
    record = {"id": "n1", "news_id": "news-slug", "sport_live_news_title": "Article"}
    admin = {
        **record,
        "nodes": ["camel"] if configured else ["different-site"],
        "sportType": "football",
        "language": "0",
        "sport_live_news_show": "1",
        "audit_status": 1,
    }

    def request(client, method, url, **kwargs):
        if url == business.WEB + "/":
            return httpx.Response(200, text="X_NODE: 'camel' <a href='/news/detail/news-slug'>Article</a>")
        if "/list_visible" in url:
            value = {"status": 200, "data": {"records": [record]}}
        elif "/get_visible" in url:
            value = {"status": 200, "data": record}
        else:
            assert url == business.ADMIN_ORIGIN + "/ee/sports_live/News/query"
            assert kwargs["data"]["nodes"] == "camel" and kwargs["data"]["sportType"] == "football"
            value = {"status": 200, "data": {"records": [admin]}}
        return httpx.Response(200, json=value)

    monkeypatch.setattr(check, "request", request)
    monkeypatch.setattr(check, "browser", lambda *a, **kw: None)
    business._news_check(check, "news_mapping", SimpleNamespace(), {"news_sports": ["football"]})
    assert check.checks["news_mapping"] is configured
    assert check.execution.status == ("PASSED" if configured else "FAILED")
    assert check.execution.detail["news_mapping"][0]["id"] == "n1"


def test_admin_account_cannot_stand_in_for_readonly_role():
    result = business.execute_business_check({"sports_business_check": "readonly_role"}, SimpleNamespace(project_id=1))
    assert result.status == "BLOCKED" and result.error_class == "READONLY_ROLE_MISSING"
    assert not result.evidence


def test_locale_cookie_does_not_become_a_secret_substring_in_binary_trace():
    values = business.credential_cookie_values(
        [
            {"name": "NEXT_LOCALE", "value": "en"},
            {"name": "NEXT_COUNTRY", "value": "IN"},
            {"name": "ELELIVE_JSESSIONID", "value": "actual-private-session"},
        ]
    )
    assert values == ["actual-private-session"]


def test_navigation_window_is_bounded_independently_of_assertions():
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-15.business.json").read_text(encoding="utf-8"))
    action = source["cases"][6]["node"]["input"]["actions"][1]
    action["timeout_ms"] = 30000
    validate_suite(SportsSuiteIn.model_validate(source))
    action["timeout_ms"] = 30001
    with pytest.raises(Exception, match="TIMEOUT_LIMIT"):
        validate_suite(SportsSuiteIn.model_validate(source))


def test_current_scope_excludes_only_user_named_cases_and_preserves_original_baseline():
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-current.json").read_text(encoding="utf-8"))
    suite = SportsSuiteIn.model_validate(source)
    assert len(validate_suite(suite)["nodes"]) == 13
    assert {item.case_id for item in suite.excluded_cases} == {"S09", "S13"}
    assert not {case.case_id for case in suite.cases} & {"S09", "S13"}
    original = json.loads((ROOT / "docs/sports-qa/suite.test5-15.business.json").read_text(encoding="utf-8"))
    assert len(original["cases"]) == 15 and not original.get("excluded_cases")
    source["excluded_cases"].append(source["excluded_cases"][0])
    with pytest.raises(Exception):
        validate_suite(SportsSuiteIn.model_validate(source))


def test_excluded_case_cannot_also_execute():
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-15.business.json").read_text(encoding="utf-8"))
    source["excluded_cases"] = [{"case_id": "S09", "reason": "known issue", "source_ref": "USER"}]
    with pytest.raises(Exception, match="INVALID_EXCLUSION"):
        validate_suite(SportsSuiteIn.model_validate(source))


def test_browser_http_503_keeps_status_evidence_and_does_not_run_business_journey(monkeypatch):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b"Service temporarily unavailable")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(business, "SafeTargetValidator", lambda: SimpleNamespace(validate=lambda *a, **kw: None))
    check = business.BusinessCheck(SimpleNamespace(project_id=1))
    try:
        check.browser(
            f"http://127.0.0.1:{server.server_port}/my",
            lambda *args: pytest.fail("503 must not be mistaken for a loaded application"),
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert check.execution.status == "FAILED"
    assert check.execution.error_class == "BROWSER_HTTP_ERROR"
    assert "HTTP 503" in check.execution.detail["error_message"]
    assert check.checks["browser_journey"] is False
    assert {item.artifact_type for item in check.execution.evidence} >= {"response", "screenshot", "trace"}
    evidence = next(item for item in check.execution.evidence if item.name == "browser-document.response.json")
    assert json.loads(evidence.content)["status_code"] == 503
