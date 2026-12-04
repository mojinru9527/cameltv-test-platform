"""Per-round data selection, immutable rule approval and no-live isolation."""

from __future__ import annotations

import copy
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.aiqe.security import PolicyDecision, TargetPolicy
from app.services import sports_qa_match_selection as live

NOW = datetime(2026, 12, 3, 2, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("truncated_call", [0, 1, 2])
def test_truncated_api_homepage_or_calendar_response_is_never_used(truncated_call):
    calls = []

    def request(req, policy):
        index = len(calls)
        calls.append(req.url)
        text = (
            html() if index == 1 else json.dumps(body(record(), day="20261202" if truncated_call == 2 else "20261203"))
        )
        return SimpleNamespace(
            error=None,
            status_code=200,
            request={"url": req.url},
            response={"body": text, "body_truncated": index == truncated_call},
        )

    result = live.discover_match(
        {"max_age_seconds": 1800},
        TargetPolicy(decision=PolicyDecision.ALLOW),
        now=NOW,
        executor=SimpleNamespace(request=request),
    )
    assert result["status"] == "LIVE_SOURCE_TRUNCATED"
    assert result["match"] is None and len(calls) == truncated_call + 1
    assert "预算截断" in result["message"]


def test_large_sources_select_only_when_the_server_policy_budget_is_sufficient():
    payload = json.dumps({**body(record()), "padding": "x" * 600000})
    homepage = html() + " " * 600000

    def request(req, policy):
        text = payload if "/home_match?" in req.url else homepage
        truncated = len(text.encode()) > policy.max_response_bytes
        return SimpleNamespace(
            error=None,
            status_code=200,
            request={"url": req.url},
            response={"body": text[: policy.max_response_bytes], "body_truncated": truncated},
        )

    execute = SimpleNamespace(request=request)
    small = TargetPolicy(decision=PolicyDecision.ALLOW)
    assert (
        live.discover_match({"max_age_seconds": 1800}, small, now=NOW, executor=execute)["status"]
        == "LIVE_SOURCE_TRUNCATED"
    )
    large = TargetPolicy(decision=PolicyDecision.ALLOW, max_response_bytes=4 * 1024 * 1024)
    result = live.discover_match({"max_age_seconds": 1800}, large, now=NOW, executor=execute)
    assert result["status"] == "SELECTED" and result["match"]["id"] == "match1"
    assert all(not entry["response"]["body_truncated"] for entry in result["observations"])
    assert small.max_response_bytes == 512 * 1024


def test_local_response_budget_update_preserves_all_target_permissions():
    spec = importlib.util.spec_from_file_location("sports_bootstrap", ROOT / "scripts/qa/bootstrap-sports-local.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original = {
        "allowed_hosts": ["camel-test5.elelive.cn"],
        "allowed_methods": ["GET", "HEAD"],
        "allowed_readonly_post_paths": ["/news/query"],
        "allow_private_cidrs": ["192.168.50.170/32"],
    }
    changed = module.response_budget_policy(original, 4 * 1024 * 1024)
    assert {k: v for k, v in changed.items() if k != "max_response_bytes"} == original
    assert "max_response_bytes" not in original
    for invalid in (0, 512 * 1024 - 1, 8 * 1024 * 1024 + 1):
        with pytest.raises(ValueError):
            module.response_budget_policy(original, invalid)


def record(identity="match1", status=2, age=1200, **extra):
    return {
        "id": identity,
        "status_id": status,
        "match_time": int(NOW.timestamp()) - age,
        "home_team": {"id": "h1", "name": "Home Team"},
        "away_team": {"id": "a1", "name": "Away Team"},
        **extra,
    }


def body(*records, day="20261203"):
    return {"status": 200, "data": {"today": day, "country_group": [{"competition_match": [{"match": list(records)}]}]}}


def html(identity="match1"):
    return f'<a href="/football/match-home-vs-away/live/{identity}">Home Team</a>'


def snapshot(identity="match1", when=NOW):
    return {
        "status": "SELECTED",
        "message": "selected",
        "mode": "live_football",
        "selected_at": when.isoformat(),
        "expires_at": (when + timedelta(minutes=30)).isoformat(),
        "day": when.astimezone(live.SHANGHAI).strftime("%Y%m%d"),
        "match": {
            "id": identity,
            "home": "Home Team",
            "away": "Away Team",
            "path": "/football/match-home-vs-away/live/" + identity,
            "status_id": 2,
        },
        "observations": [],
    }


def definition():
    return json.loads((ROOT / "docs/sports-qa/suite.test5-15.auto-live.json").read_text(encoding="utf-8"))


def test_selects_nested_live_record_and_ignores_duplicate_groups():
    source = body(record(), record())
    assert live.choose_match(source, html(), NOW)["id"] == "match1"
    source = body(record("ended", 8), record("match2", 4), record())
    assert live.choose_match(source, html() + html("match2") + html("ended"), NOW)["id"] == "match1"


@pytest.mark.parametrize(
    "change",
    [
        {"status_id": 8},
        {"match_time": int(NOW.timestamp()) - 20000},
        {"match_time": int(NOW.timestamp()) + 60},
        {"is_blocked": 1},
        {"home_team": {"id": "h1", "name": "${SECRET:bad}"}},
        {"real_time_data": {"status_id": 8}},
    ],
)
def test_never_selects_ended_stale_blocked_or_injected_data(change):
    assert live.choose_match(body(record(**change)), html(), NOW) is None


def test_conflicting_duplicate_and_external_link_are_not_used():
    assert live.choose_match(body(record(), record(status=8)), html(), NOW) is None
    external = html().replace('href="/', 'href="https://web.camel1.live/')
    assert live.choose_match(body(record()), external, NOW) is None


def test_each_round_reads_fresh_sources_and_preserves_observation_hashes():
    requests = []
    current = ["match1"]

    def request(req, policy):
        requests.append(req.url)
        text = json.dumps(body(record(current[0]))) if "/home_match?" in req.url else html(current[0])
        return SimpleNamespace(error=None, status_code=200, request={"url": req.url}, response={"body": text})

    policy = TargetPolicy(decision=PolicyDecision.ALLOW)
    executor = SimpleNamespace(request=request)
    first = live.discover_match({"max_age_seconds": 1800}, policy, now=NOW, executor=executor)
    current[0] = "match2"
    second = live.discover_match({"max_age_seconds": 1800}, policy, now=NOW + timedelta(minutes=1), executor=executor)
    assert first["match"]["id"] == "match1" and second["match"]["id"] == "match2"
    assert len(requests) == 4 and "day=20261203" in requests[0]
    for obs in first["observations"]:
        value = obs.copy()
        digest = value.pop("sha256")
        assert live.checksum(value) == digest


def test_no_live_and_network_failure_are_distinct_and_do_not_reuse_old_data():
    policy = TargetPolicy(decision=PolicyDecision.ALLOW)

    def request(req, policy):
        return SimpleNamespace(
            error=None,
            status_code=200,
            request={},
            response={"body": json.dumps(body(record(status=8))) if "/home_match?" in req.url else html()},
        )

    result = live.discover_match({"max_age_seconds": 1800}, policy, now=NOW, executor=SimpleNamespace(request=request))
    assert result["status"] == "NO_LIVE_MATCH" and result["match"] is None
    bound = live.bind_definition(definition(), result)
    blocked = {c["case_id"] for c in bound["cases"] if (c.get("blocked_reason") or "").startswith("NO_LIVE_MATCH")}
    assert blocked == live.MATCH_CASES
    assert not next(c for c in bound["cases"] if c["case_id"] == "S04").get("blocked_reason")

    def failed(*args):
        return SimpleNamespace(error="unavailable", status_code=None, request={}, response={})

    failed_result = live.discover_match(
        {"max_age_seconds": 1800}, policy, now=NOW, executor=SimpleNamespace(request=failed)
    )
    assert failed_result["status"] == "LIVE_SOURCE_UNAVAILABLE" and failed_result["match"] is None


def test_shanghai_date_is_computed_for_each_round():
    seen = []

    def fail(req, policy):
        seen.append(req.url)
        return SimpleNamespace(error="unavailable", status_code=None, request={}, response={})

    policy = TargetPolicy(decision=PolicyDecision.ALLOW)
    live.discover_match(
        {"max_age_seconds": 1800},
        policy,
        now=datetime(2026, 12, 3, 16, 1, tzinfo=UTC),
        executor=SimpleNamespace(request=fail),
    )
    assert seen[0].endswith("day=20261204")


def test_binding_uses_same_id_in_all_six_cases_and_preserves_template():
    from app.schemas.sports_qa import SportsSuiteIn
    from app.services.sports_qa_validation import validate_suite

    template = definition()
    original = copy.deepcopy(template)
    bound = live.bind_definition(template, snapshot())
    graph = validate_suite(SportsSuiteIn.model_validate(bound))
    assert len(graph["nodes"]) == 15 and template == original
    assert bound["match_selection"] is None and bound["fixture_expires_at"] == snapshot()["expires_at"]
    for case in bound["cases"]:
        if case["case_id"] in live.MATCH_CASES:
            assert case["node"]["input"]["live_guard"]["entity_id"] == "match1"
    assert "${SPORTS_MATCH:" not in json.dumps(bound)
    assert next(c for c in bound["cases"] if c["case_id"] == "S09")["node"]["input"]["url"].endswith(
        "q=Home%20Team&f=home"
    )


def test_dynamic_rules_reject_fixed_expiry_unknown_tokens_or_target_changes():
    from app.schemas.sports_qa import SportsSuiteIn
    from app.services.sports_qa_validation import validate_suite

    for change in ("expiry", "unknown", "host"):
        template = definition()
        if change == "expiry":
            template["fixture_expires_at"] = NOW.isoformat()
        if change == "unknown":
            template["cases"][0]["node"]["input"]["select_entity"]["entity_id"] = "${SPORTS_MATCH:unknown}"
        if change == "host":
            template["cases"][0]["node"]["input"]["url"] = "https://${SPORTS_MATCH:home}/matches"
        with pytest.raises(Exception, match="DYNAMIC_FIXTURE_EXPIRY|MATCH_BINDING_INVALID"):
            validate_suite(SportsSuiteIn.model_validate(template))


def test_midnight_uses_adjacent_business_date_after_fresh_recheck():
    now = datetime(2026, 12, 3, 16, 5, tzinfo=UTC)
    current = record()
    current["match_time"] = int(now.timestamp()) - 600
    requests = []

    def request(req, policy):
        requests.append(req.url)
        text = json.dumps(body(current, day="20261203")) if "/home_match?" in req.url else html()
        return SimpleNamespace(error=None, status_code=200, request={"url": req.url}, response={"body": text})

    result = live.discover_match(
        {"max_age_seconds": 1800},
        TargetPolicy(decision=PolicyDecision.ALLOW),
        now=now,
        executor=SimpleNamespace(request=request),
    )
    assert result["status"] == "SELECTED" and result["day"] == "20261203"
    assert result["calendar_day"] == "20261204" and result["match"]["id"] == "match1"
    assert requests[0].endswith("day=20261204") and requests[-1].endswith("day=20261203")
    assert len(result["observations"]) == 3


def test_business_calendar_cannot_request_unbounded_old_dates():
    seen = []

    def request(req, policy):
        seen.append(req.url)
        text = json.dumps(body(day="19990101")) if "/home_match?" in req.url else html()
        return SimpleNamespace(error=None, status_code=200, request={}, response={"body": text})

    result = live.discover_match(
        {"max_age_seconds": 1800},
        TargetPolicy(decision=PolicyDecision.ALLOW),
        now=NOW,
        executor=SimpleNamespace(request=request),
    )
    assert result["status"] == "LIVE_SOURCE_UNAVAILABLE" and result["match"] is None
    assert len(seen) == 2
