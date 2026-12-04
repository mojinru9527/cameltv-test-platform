"""Frozen business baseline, session lifecycle and query-only scope regressions."""

import importlib.util
import ipaddress
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.aiqe.security.safe_target import SafeTargetValidator, TargetDenied
from app.aiqe.security.target_policy import PolicyDecision, TargetPolicy
from app.schemas.sports_qa import SportsSuiteIn
from app.services import sports_qa_auth as auth
from app.services import sports_qa_comparison as comparison
from app.services.sports_qa_queries import READ_POST_URLS
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("maximum", [64 * 1024, 4 * 1024 * 1024])
def test_sports_runner_preserves_server_budget_instead_of_resetting_defaults(maximum):
    spec = importlib.util.spec_from_file_location("sports_policy_limits", ROOT / "scripts/qa/aiqe_local_runner.py")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    policy = TargetPolicy(decision=PolicyDecision.ALLOW, allowed_hosts=("test.example",),
                          allowed_methods=("GET", "HEAD"), max_response_bytes=maximum,
                          max_request_bytes=12345, connect_timeout_ms=2345, read_timeout_ms=6789)
    restored = runner._policy_from_payload({"sports_qa": True, "target_policy": policy.snapshot()})
    assert restored.max_response_bytes == maximum
    assert restored.max_request_bytes == 12345
    assert restored.connect_timeout_ms == 2345 and restored.read_timeout_ms == 6789
    assert restored.allowed_hosts == policy.allowed_hosts and restored.allowed_methods == policy.allowed_methods
    assert restored.policy_hash == policy.policy_hash
    # This sports repair deliberately leaves the legacy non-sports path unchanged.
    other = runner._policy_from_payload({"target_policy": policy.snapshot()})
    assert other.max_response_bytes == 512 * 1024


def test_live_guard_truncation_is_not_misreported_as_a_missing_match(monkeypatch):
    result = SimpleNamespace(status_code=200, error=None, request={"method": "GET"},
                             response={"body": '{"data":', "body_truncated": True})
    monkeypatch.setattr(comparison, "SafeHttpExecutor", lambda: SimpleNamespace(request=lambda *a: result))
    execution = comparison.execute_live_page(
        lambda: pytest.fail("must not execute after a truncated observation"),
        {"api_url": "https://test.example/list", "entity_id": "m1", "allowed_status_ids": [2, 4]}, None,
    )
    assert execution.status == "BLOCKED" and execution.error_class == "LIVE_OBSERVATION_TRUNCATED"
    assert "截断" in execution.detail["error_message"]


@pytest.mark.parametrize("truncated", [False, True])
def test_failed_business_action_is_not_hidden_by_an_unavailable_recheck(monkeypatch, truncated):
    from app.aiqe.services.node_executor import NodeExecution

    responses = iter([
        SimpleNamespace(status_code=200, error=None, request={}, response={"body": json.dumps(
            {"data": {"group": [{"match": [{"id": "m1", "status_id": 2}]}]}})}),
        SimpleNamespace(status_code=200 if truncated else 503, error=None, request={},
                        response={"body": '{"data":', "body_truncated": truncated}),
    ])
    monkeypatch.setattr(comparison, "SafeHttpExecutor", lambda: SimpleNamespace(request=lambda *a: next(responses)))
    failed = NodeExecution(status="FAILED", error_class="PRODUCT_ASSERTION_FAILED", detail={}, data={})
    execution = comparison.execute_live_page(lambda: failed,
        {"api_url": "https://test.example/list", "entity_id": "m1", "allowed_status_ids": [2, 4]}, None)
    assert execution.status == "FAILED" and execution.error_class == "PRODUCT_ASSERTION_FAILED"
    assert len(execution.evidence) == 4


def definition():
    return json.loads((ROOT / "docs/sports-qa/suite.test5-15.json").read_text(encoding="utf-8"))


def test_fifteen_case_denominator_and_blockers_are_explicit():
    suite = SportsSuiteIn.model_validate(definition())
    graph = validate_suite(suite)
    assert [case.case_id for case in suite.cases] == [f"S{i:02}" for i in range(1, 16)]
    assert len(graph["nodes"]) == 15
    assert sum(bool(case.blocked_reason) for case in suite.cases) == 5
    assert graph["nodes"][4]["input"]["_sports_blocked_reason"].startswith("AUTH_FIXTURE_MISSING")


def test_checked_in_manifest_matches_builder():
    spec = importlib.util.spec_from_file_location("sports_builder", ROOT / "scripts/qa/build-sports-baseline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fixture = json.loads((ROOT / "docs/sports-qa/fixtures/test5-20261203-live.json").read_text(encoding="utf-8"))
    assert module.build(fixture) == definition()
    older = json.loads((ROOT / "docs/sports-qa/fixtures/test5-20261203.json").read_text(encoding="utf-8"))
    assert module.build(older) == json.loads(
        (ROOT / "docs/sports-qa/suite.test5-15.v1.json").read_text(encoding="utf-8")
    )
    v2 = json.loads((ROOT / "docs/sports-qa/fixtures/test5-20261203-v2.json").read_text(encoding="utf-8"))
    assert module.build(v2) == json.loads((ROOT / "docs/sports-qa/suite.test5-15.v2.json").read_text(encoding="utf-8"))


def test_read_post_grant_roundtrips_and_cannot_save():
    policy = TargetPolicy(
        decision=PolicyDecision.ALLOW,
        allowed_hosts=("camel-test5.elelive.cn",),
        allowed_ports=(443,),
        allowed_methods=("GET", "HEAD", "POST"),
        read_post_urls=tuple(sorted(READ_POST_URLS)),
    )
    restored = TargetPolicy.from_snapshot(policy.snapshot())
    assert restored.read_post_urls == policy.read_post_urls
    validator = SafeTargetValidator(resolver=lambda host, port: [ipaddress.ip_address("8.8.8.8")])
    validator.validate("https://camel-test5.elelive.cn/camel-service/ee/news/list_visible", restored, method="POST")
    for path in ("news/save", "news/audit", "search/batchAddNewsToEs"):
        with pytest.raises(TargetDenied, match="READ_QUERY_PATH_NOT_ALLOWED"):
            validator.validate("https://camel-test5.elelive.cn/camel-service/ee/" + path, restored, method="POST")


def test_case_cannot_add_unregistered_query_or_comparison_target():
    suite = definition()
    suite["read_query_urls"] = ["https://camel-test5.elelive.cn/camel-service/ee/news/save"]
    with pytest.raises(Exception, match="READ_QUERY_NOT_REGISTERED"):
        validate_suite(SportsSuiteIn.model_validate(suite))
    suite = definition()
    suite["cases"][-1]["node"]["input"]["sports_comparison"]["api_url"] = "https://example.com/"
    with pytest.raises(Exception, match="TARGET_NOT_APPROVED"):
        validate_suite(SportsSuiteIn.model_validate(suite))


def test_admin_lease_requires_profile_instead_of_reusing_shared_session(monkeypatch):
    monkeypatch.delenv("SPORTS_QA_ADMIN_PROFILE", raising=False)
    with pytest.raises(auth.SportsAuthError, match="AUTH_PROFILE_REQUIRED"):
        with auth.admin_session(
            {"url": auth.ADMIN_ORIGIN + "/main", "sports_storage_state": '{"cookies":[]}'},
            SimpleNamespace(project_id=1),
        ):
            raise AssertionError("must not execute")


@pytest.mark.parametrize("body_fails", [False, True])
def test_admin_lease_uses_referer_and_logs_out_even_if_check_fails(monkeypatch, tmp_path, body_fails):
    profile = tmp_path / "profile.private.json"
    profile.write_text(
        json.dumps({"origin": auth.ADMIN_ORIGIN, "project_id": 1, "user_code": "fixture", "sms_code": "fixture-code"})
    )
    monkeypatch.setenv("SPORTS_QA_ADMIN_PROFILE", str(profile))
    monkeypatch.setattr(auth, "SafeTargetValidator", lambda: SimpleNamespace(validate=lambda *a, **k: None))
    calls, state = [], {"active": False}

    def handler(request):
        calls.append((request.method, request.url.path))
        assert request.headers.get("referer") == auth.ADMIN_ORIGIN + "/main"
        if request.url.path == "/logout":
            state["active"] = False
            return httpx.Response(302, headers={"location": "/login"})
        if request.url.path in {"/nav", "/main"}:
            return (
                httpx.Response(200, json={"items": [{"title": "体育直播"}]})
                if state["active"]
                else httpx.Response(302, headers={"location": "/login"})
            )
        if request.method == "POST":
            state["active"] = True
            return httpx.Response(
                200, json={"success": True}, headers={"set-cookie": "fixture_session=private; Path=/; Secure"}
            )
        return httpx.Response(200, text="login")

    def factory(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(handler), **kwargs)

    proof = None
    try:
        with auth.admin_session(
            {"url": auth.ADMIN_ORIGIN + "/main", "sports_storage_state": '{"cookies":[]}'},
            SimpleNamespace(project_id=1),
            client_factory=factory,
        ) as (inputs, client, proof):
            assert json.loads(inputs["sports_storage_state"])["cookies"][0]["value"] == "private"
            if body_fails:
                raise ValueError("business failure")
    except ValueError:
        assert body_fails
    assert proof["logout_verified"] and not state["active"]
    assert calls.count(("POST", "/login")) == calls.count(("GET", "/logout")) == 1
    assert not (tmp_path / "admin-storage-state.private.json").exists()


@pytest.mark.parametrize(
    "identity,word,expected", [("m1", "Home", "PASSED"), ("m2", "Home", "FAILED"), ("m1", "Other", "FAILED")]
)
def test_consistency_requires_identity_and_fields(monkeypatch, identity, word, expected):
    result = SimpleNamespace(
        status_code=200,
        error=None,
        request={"method": "GET"},
        response={"body": json.dumps({"id": identity, "name": word})},
    )
    monkeypatch.setattr(comparison, "SafeHttpExecutor", lambda: SimpleNamespace(request=lambda *a: result))
    execution = SimpleNamespace(
        status="PASSED",
        error_class="",
        detail={},
        data={"url": "https://test.example/m1", "body_text": "Home"},
        evidence=[],
    )
    spec = {
        "api_url": "https://test.example/api",
        "entity_id": "m1",
        "identity_path": "$.id",
        "value_paths": ["$.name"],
    }
    checked = comparison.compare_page_with_api(execution, spec, None)
    assert checked.status == expected
    assert len(checked.evidence) == 2


def test_entity_selection_survives_reordering_and_group_changes():
    target = {"id": "target", "home_team": {"name": "Home"}, "away_team": {"name": "Away"}}
    body = {
        "data": {
            "living_group": [{"match": [{"id": "other"}]}],
            "country_group": [{"competition_match": [{"match": [target]}]}],
        }
    }
    rule = {"entity_id": "target", "collection_path": "$..match[*]"}
    assert comparison.select_entity(body, rule) == target
    execution = SimpleNamespace(status="PASSED", error_class="", detail={}, data={"json": body})
    assert comparison.select_api_entity(execution, rule).data["json"]["_sports_selected_match"]["id"] == "target"
    rule["entity_id"] = "missing"
    assert comparison.select_entity(body, rule) is None


def test_fixture_window_requires_timezone():
    suite = definition()
    suite["fixture_expires_at"] = "2026-12-03T22:30:00"
    with pytest.raises(ValueError, match="explicit timezone"):
        SportsSuiteIn.model_validate(suite)


def test_auth_error_envelope_is_not_an_authenticated_menu():
    assert not auth._authenticated(httpx.Response(200, json={"success": False, "code": -1}))


def test_finished_live_fixture_blocks_before_opening_browser(monkeypatch):
    result = SimpleNamespace(
        status_code=200,
        error=None,
        request={"method": "GET"},
        response={"body": json.dumps({"data": {"g": [{"match": [{"id": "m1", "status_id": 8}]}]}})},
    )
    monkeypatch.setattr(comparison, "SafeHttpExecutor", lambda: SimpleNamespace(request=lambda *a: result))
    called = []
    checked = comparison.execute_live_page(
        lambda: called.append(True),
        {
            "api_url": "https://test.example/list",
            "entity_id": "m1",
            "allowed_status_ids": [2, 3, 4, 5, 6, 7],
        },
        None,
    )
    assert checked.status == "BLOCKED"
    assert checked.error_class == "MATCH_STATE_CHANGED"
    assert not called
    assert len(checked.evidence) == 2


def test_failed_business_action_stays_fail_even_if_generic_content_passes():
    from app.services.sports_qa_report import _attempt_outcome

    outcome, reasons = _attempt_outcome(
        {"node": {"assertions": [{"assertion_key": "content"}]}},
        {
            "attempt": SimpleNamespace(status="FAILED"),
            "assertions": [SimpleNamespace(assertion_key="content", status="PASS")],
        },
        [],
        None,
        1,
    )
    assert outcome == "FAIL"
    assert "DRIVER_ACTION_FAILED" in reasons


def test_entity_missing_does_not_become_product_mismatch(monkeypatch):
    result = SimpleNamespace(status_code=200, error=None, request={}, response={"body": '{"data": {"groups": []}}'})
    monkeypatch.setattr(comparison, "SafeHttpExecutor", lambda: SimpleNamespace(request=lambda *a: result))
    execution = SimpleNamespace(
        status="PASSED", error_class="", detail={}, data={"url": "https://test.example/m1"}, evidence=[]
    )
    checked = comparison.compare_page_with_api(
        execution,
        {
            "api_url": "https://test.example/list",
            "entity_id": "m1",
            "identity_path": "$.id",
            "value_paths": ["$.name"],
            "entity_collection": "$..match[*]",
        },
        None,
    )
    assert checked.status == "BLOCKED"
    assert checked.error_class == "FIXTURE_ENTITY_NOT_OBSERVABLE"


def test_runner_rejects_stale_loaded_code_instead_of_executing(monkeypatch):
    spec = importlib.util.spec_from_file_location("sports_runtime_drift", ROOT / "scripts/qa/aiqe_local_runner.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from app.aiqe.services import node_executor

    monkeypatch.setattr(module, "_LOADED_RUNTIME", {"runner_sha256": "previous-version"})
    monkeypatch.setattr(module, "_claim", lambda *a: {"id": 1, "attempt": 1})
    monkeypatch.setattr(
        module,
        "_payload",
        lambda *a: {"sports_qa": True, "driver": "http", "input": {"url": "https://test.example/read"}},
    )
    monkeypatch.setattr(module, "_policy_from_payload", lambda *a: TargetPolicy(decision=PolicyDecision.ALLOW))

    def must_not_execute(*a, **kw):
        raise AssertionError("stale worker must not execute business steps")

    monkeypatch.setattr(node_executor, "execute_node", must_not_execute)
    reports = []
    monkeypatch.setattr(module, "_report", lambda *a, **kw: reports.append(kw))
    result = module.run_once(None, {}, "sports-local", upload_evidence=False)
    assert result["node_status"] == "BLOCKED"
    assert result["error_class"] == "RUNNER_CODE_CHANGED"
    assert reports[0]["ok"] is False


def test_link_origin_check_never_follows_a_production_link():
    from app.aiqe.drivers.playwright_driver import PlaywrightAction, PlaywrightActionError, PlaywrightDriver

    locator = SimpleNamespace(get_attribute=lambda *a, **kw: "https://production.example/match/m1")
    locator.first = locator
    page = SimpleNamespace(url="https://test.example/search", locator=lambda selector: locator)
    driver = PlaywrightDriver(policy=TargetPolicy(decision=PolicyDecision.ALLOW, allowed_hosts=("test.example",)))
    driver._started, driver._page = True, page
    with pytest.raises(PlaywrightActionError, match="production.example"):
        driver.perform(PlaywrightAction(type="assert_link_origin", selector="a", expected="https://test.example"))
