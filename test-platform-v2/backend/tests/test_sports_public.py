"""New public checks cannot turn empty data, wrong entities or policy denials green."""

from __future__ import annotations

import ipaddress
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.aiqe.security import PolicyDecision, SafeHttpExecutor, SafeTargetValidator, TargetPolicy
from app.schemas.sports_qa import SportsSuiteIn
from app.services import sports_qa_business as business
from app.services import sports_qa_public as public
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]
POLICY = TargetPolicy(decision=PolicyDecision.ALLOW, project_id=1, allowed_hosts=("camel-test5.elelive.cn",))


def payload(mode, identity="fresh-id"):
    spec = public.PUBLIC_SPECS[mode]
    row = {spec["identity"]: identity, **{key: "Observable " + key for key in spec["fields"]}}
    rows = [row]
    listing = {spec["collection"]: rows} if spec["collection"] else rows
    if mode == "public_faq":
        listing.update(total=1, current=1)
    detail = {**row, "id": identity}
    if mode == "public_faq":
        detail["en_content"] = "Observable FAQ content"
    return listing, [detail] if spec["detail_list"] else detail


def run_check(monkeypatch, mode="public_team", *, listing=None, detail=None, modify=None, policy=POLICY):
    source, lookup = payload(mode)
    source = source if listing is None else listing
    lookup = lookup if detail is None else detail
    requests = []
    spec = public.PUBLIC_SPECS[mode]

    def handler(request):
        requests.append(request)
        if modify:
            response = modify(request, len(requests))
            if response is not None:
                return response
        data = source if request.url.path == "/camel-service" + spec["list"] else lookup
        return httpx.Response(200, json={"status": 200, "data": data})

    executor = SafeHttpExecutor(
        validator=SafeTargetValidator(resolver=lambda *_: [ipaddress.ip_address("8.8.8.8")]),
        client_factory=lambda _: httpx.Client(transport=httpx.MockTransport(handler), trust_env=False),
    )
    monkeypatch.setattr(public, "_executor", lambda: executor)
    result = business.execute_business_check({"sports_business_check": mode}, policy)
    return result, requests


@pytest.mark.parametrize("mode", sorted(public.PUBLIC_MODES))
def test_discovers_then_looks_up_exact_identity_without_login(monkeypatch, mode):
    result, calls = run_check(monkeypatch, mode)
    assert result.status == "PASSED" and result.data["json"]["checks"]["public_read_consistent"]
    assert len(calls) == 2 and all(r.method == "GET" for r in calls)
    spec = public.PUBLIC_SPECS[mode]
    assert calls[1].url.params[spec["query"]] == "fresh-id"
    assert calls[0].headers["node"] == "camel" and calls[1].headers["accept-language"] == "en"
    assert not any(r.headers.get("accesstoken") or r.headers.get("cookie") for r in calls)
    assert result.detail["public_selection"]["entity"]["id"] == "fresh-id"
    assert result.detail["public_comparison"]["identity"] == {"expected": "fresh-id", "actual": "fresh-id"}
    assert len(result.evidence) == 6 and len({e.name for e in result.evidence}) == 6


def test_each_round_discovers_new_identity_and_pins_it_for_lookup(monkeypatch):
    for identity in ["today", "tomorrow"]:
        listing, detail = payload("public_team", identity)
        result, calls = run_check(monkeypatch, listing=listing, detail=detail)
        assert result.status == "PASSED" and calls[-1].url.params["ids"] == identity


def test_competition_uses_contract_hot_records_without_static_fallback(monkeypatch):
    listing, detail = payload("public_competition", "popular-today")
    result, calls = run_check(
        monkeypatch, "public_competition", listing={"records": [], "hotRecords": listing["records"]}, detail=detail
    )
    assert result.status == "PASSED" and calls[-1].url.params["ids"] == "popular-today"


@pytest.mark.parametrize("mode", sorted(public.PUBLIC_MODES))
def test_empty_list_is_fixture_blocked_not_pass_or_product_failure(monkeypatch, mode):
    spec = public.PUBLIC_SPECS[mode]
    listing = {spec["collection"]: []} if spec["collection"] else []
    if mode == "public_faq":
        listing.update(total=0, current=1)
    result, calls = run_check(monkeypatch, mode, listing=listing)
    assert result.status == "BLOCKED" and result.error_class == "PUBLIC_FIXTURE_EMPTY"
    assert len(calls) == 1 and not result.data["json"]["checks"]["public_read_consistent"]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: [{**d[0], "id": "wrong-id"}],
        lambda d: [{**d[0], "name": "changed"}],
        lambda d: d + d,
    ],
)
def test_wrong_id_changed_name_and_ambiguous_lookup_preserve_failure_evidence(monkeypatch, mutate):
    _, detail = payload("public_team")
    result, _ = run_check(monkeypatch, detail=mutate(detail))
    assert result.status == "FAILED"
    assert result.error_class in {"PUBLIC_ENTITY_MISMATCH", "PUBLIC_DETAIL_AMBIGUOUS"}
    assert result.detail["failure_stage"] == "核对本轮同ID详情"
    assert any(e.name == "public-stop.json" for e in result.evidence)


def test_conflicting_candidate_rows_are_not_arbitrarily_picked(monkeypatch):
    result, calls = run_check(monkeypatch, listing=[{"id": "x", "name": "one"}, {"id": "x", "name": "two"}])
    assert result.status == "FAILED" and result.error_class == "PUBLIC_AMBIGUOUS_ENTITY"
    assert len(calls) == 1


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (503, '{"status":500,"msg":"upstream failed"}', "PUBLIC_HTTP_ERROR"),
        (200, '{"status":400,"msg":"business rejection"}', "PUBLIC_BUSINESS_REJECTED"),
        (200, "<html>error page</html>", "PUBLIC_RESPONSE_INVALID"),
        (200, '{"status":"200","data":[]}', "PUBLIC_RESPONSE_INVALID"),
        (200, '{"status":{"unexpected":"object"},"data":[]}', "PUBLIC_RESPONSE_INVALID"),
        (200, '{"status":200,"data":{"records":[]}}', "PUBLIC_COLLECTION_INVALID"),
    ],
)
def test_http200_alone_cannot_pass_and_business_errors_are_visible(monkeypatch, status, body, expected):
    result, calls = run_check(monkeypatch, modify=lambda *_: httpx.Response(status, text=body))
    assert result.status == "FAILED" and result.error_class == expected
    assert len(calls) == 1
    assert any(e.artifact_type == "response" for e in result.evidence)
    if expected != "PUBLIC_COLLECTION_INVALID":
        assert result.detail["business_error"]["http_status"] == status
        code = result.detail["business_error"]["code"]
        assert code is None or type(code) in {int, str}


def test_faq_content_mismatch_and_invalid_pagination_fail(monkeypatch):
    listing, detail = payload("public_faq")
    listing["records"][0]["en_content"] = "Original listed body"
    result, _ = run_check(monkeypatch, "public_faq", listing=listing, detail={**detail, "en_content": "different"})
    assert result.error_class == "PUBLIC_ENTITY_MISMATCH"
    result, calls = run_check(monkeypatch, "public_faq", listing={**listing, "total": 0})
    assert result.error_class == "PUBLIC_PAGE_INVALID" and len(calls) == 1


@pytest.mark.parametrize("content", [None, "", "<p>&nbsp;</p>", "Substantive FAQ answer"])
def test_faq_list_can_omit_body_but_detail_must_have_real_content(monkeypatch, content):
    listing, detail = payload("public_faq")
    assert "en_content" not in listing["records"][0]
    result, calls = run_check(monkeypatch, "public_faq", listing=listing, detail={**detail, "en_content": content})
    assert len(calls) == 2
    assert result.status == ("PASSED" if content == "Substantive FAQ answer" else "FAILED")
    if result.status == "FAILED":
        assert result.error_class == "PUBLIC_DETAIL_CONTENT_MISSING"


@pytest.mark.parametrize(
    "policy",
    [
        replace(POLICY, decision=PolicyDecision.DENY),
        replace(POLICY, expires_at=datetime.now(UTC) - timedelta(seconds=5)),
        replace(POLICY, allowed_hosts=("another.example",)),
    ],
)
def test_denied_expired_or_wrong_host_policy_prevents_any_network(monkeypatch, policy):
    result, calls = run_check(monkeypatch, policy=policy)
    assert result.status == "BLOCKED" and result.error_class == "PUBLIC_TARGET_OR_NETWORK_BLOCKED"
    assert not calls


def test_redirect_is_not_followed_even_to_same_host_sync_endpoint(monkeypatch):
    result, calls = run_check(
        monkeypatch,
        modify=lambda *_: httpx.Response(302, headers={"location": "/camel-service/ee/sports_live/sync_team"}),
    )
    assert result.status == "BLOCKED" and len(calls) == 1
    assert result.detail["transport_error"] == "REDIRECT_LIMIT_EXCEEDED"


def test_response_truncation_cannot_be_used_as_complete_json(monkeypatch):
    result, calls = run_check(monkeypatch, policy=replace(POLICY, max_response_bytes=30))
    assert result.status == "BLOCKED" and result.error_class == "PUBLIC_RESPONSE_BUDGET" and len(calls) == 1


def test_network_failure_keeps_stage_and_transport_evidence(monkeypatch):
    def fail(*_):
        raise httpx.ReadTimeout("timed out")

    result, calls = run_check(monkeypatch, modify=fail)
    assert result.status == "BLOCKED" and result.detail["transport_error"] == "TIMEOUT"
    assert result.detail["failure_stage"] == "读取列表并选择本轮数据" and len(calls) == 1


def test_policy_expiry_between_list_and_detail_stops_second_request(monkeypatch):
    moment = datetime(2026, 12, 5, tzinfo=UTC)
    times = iter([moment, moment, moment + timedelta(seconds=3)])
    monkeypatch.setattr(public, "datetime", SimpleNamespace(now=lambda _: next(times)))
    result, calls = run_check(monkeypatch, policy=replace(POLICY, expires_at=moment + timedelta(seconds=1)))
    assert result.status == "BLOCKED" and result.detail["transport_error"] == "TARGET_POLICY_EXPIRED"
    assert len(calls) == 1 and result.detail["public_selection"]["entity"]["id"] == "fresh-id"


@pytest.mark.parametrize(
    "listing,code",
    [
        ([{"id": "x", "name": 42}], "PUBLIC_RECORD_INVALID"),
        ([{"id": "x", "name": ""}], "PUBLIC_FIXTURE_EMPTY"),
        ([{"id": str(i), "name": "name"} for i in range(501)], "PUBLIC_SELECTION_BUDGET"),
    ],
)
def test_ineligible_malformed_and_over_budget_candidates_do_not_trigger_detail(monkeypatch, listing, code):
    result, calls = run_check(monkeypatch, listing=listing)
    assert result.error_class == code and len(calls) == 1
    assert result.status == ("FAILED" if code == "PUBLIC_RECORD_INVALID" else "BLOCKED")


def test_report_preserves_selection_comparison_and_transport_diagnostics():
    from app.services.sports_qa_report import _diagnostic

    detail = {
        "public_selection": {"entity": {"id": "chosen"}},
        "public_comparison": {"identity": {"actual": "wrong"}},
        "transport_error": "TIMEOUT",
        "failure_stage": "核对详情",
    }
    job = SimpleNamespace(result_json=json.dumps({"detail": detail}))
    node = SimpleNamespace(execution_job_id=1, error_class="PUBLIC_ENTITY_MISMATCH")
    result = _diagnostic(SimpleNamespace(get=lambda *_: job), {"node": node}, {"node": {"input": {}}})
    for key in detail:
        assert result[key] == detail[key]


def test_public_suite_is_four_new_fixed_reads_without_live_match_prerequisite():
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-public-reads.json").read_text(encoding="utf8"))
    graph = validate_suite(SportsSuiteIn.model_validate(source))
    assert len(graph["nodes"]) == 4 and not source.get("match_selection")
    assert {c["case_id"] for c in source["cases"]} == set(public.PUBLIC_CASES)


@pytest.mark.parametrize(
    "change,expected",
    [
        (lambda c: c["node"]["input"].update(url=public.PREFIX + "/ee/sports_live/sync_team"), "INVALID_PUBLIC_READ"),
        (lambda c: c["node"]["input"].update(headers={"node": "another"}), "INVALID_PUBLIC_READ"),
        (lambda c: c["node"]["input"].update(method="POST"), "INVALID_PUBLIC_READ"),
        (
            lambda c: c["node"]["input"].update(select_entity={"collection_path": "$.data", "entity_id": "fixed"}),
            "INVALID_PUBLIC_READ",
        ),
        (lambda c: c["node"]["input"].update(sports_business_check="public_team"), "INVALID_BUSINESS_CHECK"),
    ],
)
def test_suite_cannot_replace_targets_credentials_mode_or_data_selection(change, expected):
    source = json.loads((ROOT / "docs/sports-qa/suite.test5-public-reads.json").read_text(encoding="utf8"))
    change(source["cases"][0])
    with pytest.raises(Exception, match=expected):
        validate_suite(SportsSuiteIn.model_validate(source))


def test_public_endpoints_and_fields_exist_in_frozen_contract():
    doc = json.loads(
        (ROOT / "test-platform-v2/tests/api-testing/specs/test5-contracts/camel-service.openapi.json").read_text(
            encoding="utf8"
        )
    )
    for spec in public.PUBLIC_SPECS.values():
        assert "get" in doc["paths"][spec["list"]] and "get" in doc["paths"][spec["detail"]]
        parameters = doc["paths"][spec["detail"]]["get"]["parameters"]
        assert any(p["name"] == spec["query"] and p["required"] for p in parameters)
