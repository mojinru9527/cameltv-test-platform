"""Real controlled navigation journeys and frozen-scope rejection checks."""
import threading
import json
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.aiqe.security import PolicyDecision, TargetPolicy
from app.services import sports_qa_business as business
from app.services import sports_qa_navigation as navigation
from app.services.sports_qa_evidence import sanitize_trace
from app.schemas.sports_qa import SportsSuiteIn
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def site(monkeypatch):
    options = {"foreign_footer": False, "no_matches": False, "wrong_active": False, "overlay": False,
               "slow_image": False, "wrong_heading": False, "hidden_prediction": False,
               "missing_news": False, "mixed_sport": False, "missing_my": False,
               "missing_prediction_button": False}
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path == "/slow.svg":
                time.sleep(2)
                self.path = "/logo.svg"
            if self.path == "/logo.svg":
                content = (
                    b'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12">'
                    b'<rect width="12" height="12"/></svg>'
                )
                kind = "image/svg+xml"
            elif self.path == "/my/feedback":
                content = b"<h1>Feedback</h1><textarea></textarea>"
                kind = "text/html"
            else:
                basketball = self.path == "/basketball"
                ball = "basketball" if basketball else "football"
                active = "/basketball" if basketball and not options["wrong_active"] else "/"
                footer = "https://production.invalid/my/feedback" if options["foreign_footer"] else "/my/feedback"
                category = "".join(
                    f'<a href="{path}" aria-current="{"page" if path == active else "false"}">{label}</a>'
                    for path, label in [("/", "Football"), ("/basketball", "Basketball")]
                )
                tabs = "".join(
                    f'<a title="{title}" href="{path}">{title}</a>'
                    for title, path in [("Home", "/"), ("Prediction", "/tips"), ("News", "/q/news"), ("My", "/my")]
                )
                prefix = "/basketball/game/match-" if basketball else "/football/match-"
                matches = "" if options["no_matches"] else (
                    f'<a href="{prefix}home-vs-away/live/id-{ball}">Home vs Away</a>'
                )
                if basketball and options["mixed_sport"]:
                    matches += '<a href="/football/match-stale/id-stale">Wrong sport</a>'
                overlay = '<div style="position:fixed;inset:0;z-index:9999"></div>' if options["overlay"] else ""
                slow = '<img src="/slow.svg">' if options["slow_image"] else ""
                hidden = (
                    '@media(max-width:600px){.indexTab a[href="/tips"]{display:none}}'
                    if options["hidden_prediction"] else ""
                )
                if options["missing_my"]:
                    hidden += '.indexTab a[href="/my"]{display:none}'
                news = "" if basketball and options["missing_news"] else "<h2>All News</h2>"
                prediction = (
                    '<article>Prediction</article>' if basketball and options["missing_prediction_button"]
                    else '<button>Prediction</button>'
                )
                heading = "Wrong destination" if basketball and options["wrong_heading"] else ball.title() + " Today"
                html = (
                    "<style>body{margin:0}.sportCategory a{display:inline-block;padding:8px}"
                    ".indexTab{display:flex;position:fixed;bottom:0;background:white;z-index:2}"
                    f".indexTab a{{display:inline-block;width:80px;height:40px}}{hidden}</style>"
                    '<header><a title="Home" href="/"><img alt="Camel Live" src="/logo.svg"></a></header>'
                    f'<nav class="sportCategory" aria-label="Sports categories">{category}</nav>'
                    f'<nav class="indexTab">{tabs}</nav><main><h1>{heading}</h1>'
                    f"<h2>Live Matches</h2>{prediction}<button>Competitions</button>{matches}{news}</main>"
                    f'<footer><a title="Terms and Policy" href="/terms">Terms</a>'
                    f'<a title="Feedback" href="{footer}">Feedback</a></footer>{overlay}{slow}'
                )
                content, kind = html.encode(), "text/html"
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self):
            requests.append("POST " + self.path)
            self.send_error(405)

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(navigation, "WEB", f"http://127.0.0.1:{server.server_port}")
    policy = TargetPolicy(
        decision=PolicyDecision.ALLOW, project_id=1, allowed_hosts=("127.0.0.1",),
        allowed_ports=(server.server_port,), allowed_methods=("GET",), allow_private_cidrs=("127.0.0.1/32",),
    )
    try:
        yield policy, options, requests
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("mode", ["site_navigation", "sport_switch", "responsive_navigation"])
def test_real_anonymous_navigation_journeys_keep_proof_and_never_submit(site, mode):
    policy, _, requests = site
    result = business.execute_business_check({"sports_business_check": mode}, policy)
    assert result.status == "PASSED", result.detail
    assert result.data["json"]["checks"]["navigation_consistent"]
    assert result.detail["public_comparison"]["fields"]["observations"]["actual"]
    assert not any(path.startswith("POST") for path in requests)
    expected = 2 if mode == "responsive_navigation" else 1
    assert sum(e.artifact_type == "screenshot" for e in result.evidence) == expected
    traces = [e for e in result.evidence if e.artifact_type == "trace"]
    assert len(traces) == expected
    assert all(sanitize_trace(e.content) for e in traces)
    if mode == "site_navigation":
        assert "/my/feedback" in requests
    if mode == "sport_switch":
        assert "/basketball" in requests


@pytest.mark.parametrize("option,mode,status,code", [
    ("foreign_footer", "site_navigation", "FAILED", "NAVIGATION_LINK_MISMATCH"),
    ("no_matches", "sport_switch", "BLOCKED", "NAVIGATION_MATCH_FIXTURE_MISSING"),
    ("wrong_active", "sport_switch", "FAILED", "NAVIGATION_LINK_MISMATCH"),
    ("overlay", "responsive_navigation", "FAILED", "BUSINESS_CHECK_MISMATCH"),
])
def test_missing_data_bad_navigation_and_unreachable_controls_remain_nonpassing(site, option, mode, status, code):
    policy, options, requests = site
    options[option] = True
    result = business.execute_business_check({"sports_business_check": mode}, policy)
    assert result.status == status, result.detail
    assert result.error_class == code
    assert not result.data["json"]["checks"]["navigation_consistent"]
    assert result.detail.get("failure_stage") or result.detail.get("error_message")
    assert not any(path.startswith("POST") for path in requests)


@pytest.mark.parametrize("change", [
    {"case_id": "B99"}, {"platform": "api"}, {"url": "https://production.invalid/"},
    {"headers": {"Authorization": "secret"}}, {"actions": [{"type": "click"}]},
])
def test_navigation_scope_rejects_caller_changes(change):
    raw = json.loads((ROOT / "docs/sports-qa/suite.test5-navigation.json").read_text(encoding="utf8"))
    case = raw["cases"][0]
    for key, value in change.items():
        if key in {"case_id", "platform"}:
            case[key] = value
        else:
            case["node"]["input"][key] = value
    with pytest.raises(Exception):
        validate_suite(SportsSuiteIn.model_validate(raw))


def test_combined_scope_validates_and_preserves_original_24_cases():
    old = json.loads((ROOT / "docs/sports-qa/suite.test5-expanded-24.json").read_text(encoding="utf8"))
    new = json.loads((ROOT / "docs/sports-qa/suite.test5-expanded-27.json").read_text(encoding="utf8"))
    assert new["cases"][:24] == old["cases"]
    assert len(validate_suite(SportsSuiteIn.model_validate(new))["nodes"]) == 27


def test_v2_scope_preserves_old_25_cases_and_freezes_confirmed_operations_rule():
    docs = ROOT / "docs/sports-qa"
    old = json.loads((docs / "suite.test5-expanded-27.json").read_text(encoding="utf8"))
    revised = json.loads((docs / "suite.test5-expanded-27-v2.json").read_text(encoding="utf8"))
    fixes = json.loads((docs / "suite.test5-navigation-fixes-v2.json").read_text(encoding="utf8"))
    assert revised["cases"][:25] == old["cases"][:25]
    assert revised["cases"][-2:] == fixes["cases"]
    navigation_v2 = json.loads((docs / "suite.test5-navigation-v2.json").read_text(encoding="utf8"))
    assert navigation_v2["cases"] == old["cases"][24:25] + fixes["cases"]
    assert len(validate_suite(SportsSuiteIn.model_validate(navigation_v2))["nodes"]) == 3
    assert len(validate_suite(SportsSuiteIn.model_validate(revised))["nodes"]) == 27
    assert len(validate_suite(SportsSuiteIn.model_validate(fixes))["nodes"]) == 2
    assert fixes["cases"][1]["node"]["input"]["sports_business_check"] == "responsive_navigation_ops_v2"
    for case in fixes["cases"]:
        assert case["node"]["assertions"][0]["oracle_layer"] == "REQ"
    fixes["cases"][1]["node"]["input"]["expected_targets"] = ["/"]
    with pytest.raises(Exception):
        validate_suite(SportsSuiteIn.model_validate(fixes))


@pytest.mark.parametrize("wrong_heading", [False, True])
def test_route_commit_ignores_pending_image_but_still_requires_business_content(site, wrong_heading):
    from playwright.sync_api import sync_playwright

    policy, options, _ = site
    options.update(slow_image=True, wrong_heading=wrong_heading)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(navigation.WEB + "/", wait_until="domcontentloaded")
        navigation._click_path(page, "/basketball", scope='nav[aria-label="Sports categories"] ')
        assert not page.evaluate("document.querySelector('img[src=\"/slow.svg\"]').complete")
        assert navigation._path(page, "/basketball")
        browser.close()
    result = business.execute_business_check({"sports_business_check": "sport_switch"}, policy)
    assert result.status == ("FAILED" if wrong_heading else "PASSED"), result.detail
    if wrong_heading:
        assert "basketball" in result.detail["failure_stage"]
        assert result.detail["public_comparison"]["fields"]["observations"]["actual"][0]["sport"] == "football"


def test_hidden_mobile_target_stays_failed_and_desktop_evidence_is_also_collected(site):
    policy, options, _ = site
    options["hidden_prediction"] = True
    result = business.execute_business_check({"sports_business_check": "responsive_navigation"}, policy)
    assert result.status == "FAILED"
    rows = result.detail["public_comparison"]["fields"]["observations"]["actual"]
    assert rows[0]["missing_targets"] == ["/tips"]
    assert rows[0]["failed_checks"] == ["navigation_targets_390"]
    assert rows[1]["missing_targets"] == rows[1]["failed_checks"] == []
    assert "390" in result.detail["failure_stage"]
    assert sum(e.artifact_type == "screenshot" for e in result.evidence) == 2
    assert sum(e.artifact_type == "trace" for e in result.evidence) == 2


@pytest.mark.parametrize("option,status,code", [
    (None, "PASSED", None),
    ("missing_news", "FAILED", "BROWSER_BUSINESS_CHECK_FAILED"),
    ("missing_prediction_button", "FAILED", "BROWSER_BUSINESS_CHECK_FAILED"),
    ("mixed_sport", "FAILED", "NAVIGATION_STALE_SPORT_DATA"),
])
def test_v2_switch_requires_shared_modules_and_current_sport_routes(site, option, status, code):
    policy, options, _ = site
    if option:
        options[option] = True
    result = business.execute_business_check({"sports_business_check": "sport_switch_modules_v2"}, policy)
    assert result.status == status, result.detail
    if code:
        assert result.error_class == code
    else:
        rows = result.detail["public_comparison"]["fields"]["observations"]["actual"]
        assert [row["sport"] for row in rows] == ["football", "basketball", "football"]
        assert all(row["shared_modules"] == list(navigation.SHARED_MODULES) for row in rows)
        assert rows[1]["match_paths"][0].startswith("/basketball/game/match-")


@pytest.mark.parametrize("hide_prediction,missing_my,status", [
    (True, False, "PASSED"), (False, False, "FAILED"), (True, True, "FAILED"),
])
def test_v2_operations_hidden_prediction_does_not_hide_required_navigation(site, hide_prediction, missing_my, status):
    policy, options, _ = site
    options.update(hidden_prediction=hide_prediction, missing_my=missing_my)
    result = business.execute_business_check({"sports_business_check": "responsive_navigation_ops_v2"}, policy)
    assert result.status == status, result.detail
    rows = result.detail["public_comparison"]["fields"]["observations"]["actual"]
    assert len(rows) == 2
    assert rows[0]["expected_targets"] == ["/", "/my", "/q/news"]
    assert rows[0]["prediction_policy"] == "USER-20261206:hidden"
    if not hide_prediction:
        assert "prediction_hidden_by_operations" in rows[0]["failed_checks"]
    if missing_my:
        assert rows[0]["missing_targets"] == ["/my"]
