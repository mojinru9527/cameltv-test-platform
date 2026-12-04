"""Completion scope and temporal outcomes must remain bounded and evidence driven."""

import importlib.util
import json
from pathlib import Path

import pytest

from app.schemas.sports_qa import SportsSuiteIn
from app.services.sports_qa_completion import observe_sync
from app.services.sports_qa_validation import validate_suite
from app.services.sports_qa_match_selection import bind_definition

ROOT = Path(__file__).resolve().parents[3]


def suite():
    return json.loads((ROOT / "docs/sports-qa/suite.test5-completion.json").read_text(encoding="utf-8"))


def test_complete_fifteen_preserves_explicit_new_scope_and_no_live_search_dependency():
    source = suite()
    parsed = SportsSuiteIn.model_validate(source)
    assert len(validate_suite(parsed)["nodes"]) == 15
    assert not source.get("excluded_cases")
    cases = {case["case_id"]: case for case in source["cases"]}
    assert cases["S09"]["node"]["input"] == {
        "url": "https://camelive-g3-test5.elelive.cn/search",
        "sports_business_check": "search_results",
    }
    assert cases["S10"]["node"]["input"]["sports_business_check"] == "user_login_modal"
    assert cases["S13"]["node"]["input"]["sports_business_check"] == "admin_session_access"
    bound = bind_definition(
        source,
        {
            "status": "NO_LIVE_MATCH",
            "message": "no candidate",
            "day": "20261204",
            "expires_at": "2026-12-04T15:00:00+00:00",
        },
    )
    assert not next(c for c in bound["cases"] if c["case_id"] == "S09").get("blocked_reason")


def test_compiler_is_reproducible_and_old_role_scope_is_preserved():
    spec = importlib.util.spec_from_file_location(
        "sports_completion_compiler", ROOT / "scripts/qa/build-sports-baseline.py"
    )
    compiler = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(compiler)
    fixture = json.loads((ROOT / "docs/sports-qa/fixtures/test5-20261203-live.json").read_text(encoding="utf-8"))
    assert compiler.build_completion(fixture) == suite()
    old = compiler.build_business(fixture)
    assert (
        next(c for c in old["cases"] if c["case_id"] == "S13")["node"]["input"]["sports_business_check"]
        == "readonly_role"
    )


@pytest.mark.parametrize(
    "case_id, config",
    [
        ("S01", {"sla_seconds": 15, "poll_seconds": 2, "stable_samples": 2}),
        ("S14", {"sla_seconds": 999, "poll_seconds": 2, "stable_samples": 2}),
        ("S15", {"sla_seconds": 15, "poll_seconds": 0, "stable_samples": 2}),
        ("S15", {"sla_seconds": 15, "poll_seconds": 2, "stable_samples": True}),
        ("S14", {"sla_seconds": 15, "poll_seconds": 2, "stable_samples": 2, "url": "https://production.example"}),
    ],
)
def test_observation_cannot_expand_targets_budget_or_case_scope(case_id, config):
    source = suite()
    next(c for c in source["cases"] if c["case_id"] == case_id)["node"]["input"]["sync_observation"] = config
    with pytest.raises(Exception, match="INVALID_SYNC_OBSERVATION"):
        validate_suite(SportsSuiteIn.model_validate(source))


def temporal(sequence, *, sla=6):
    clock = [0]
    remaining_budgets = []
    observations = iter(sequence)
    last = [sequence[-1]]

    def observe(remaining):
        remaining_budgets.append(remaining)
        last[0] = next(observations, last[0])
        return last[0]

    result = observe_sync(
        observe,
        "n1",
        {"title": "New"},
        {"sla_seconds": sla, "poll_seconds": 2, "stable_samples": 2},
        clock=lambda: clock[0],
        sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds),
    )
    assert all(0 < value <= sla for value in remaining_budgets)
    return result


def record(title="New", identity="n1", available=True):
    return {"available": available, "identity": identity, "values": {"title": title}}


def test_initial_mismatch_can_converge_but_retains_every_observation():
    result = temporal([record("Old"), record(), record()])
    assert result["status"] == "CONSISTENT"
    assert [s["matches"] for s in result["samples"]] == [False, True, True]
    assert result["first_match_seconds"] == 2
    assert result["propagation_delay_seconds"] is None


@pytest.mark.parametrize(
    "sequence, expected",
    [
        ([record("Old")], "INCONSISTENT"),
        ([record(identity="other")], "UNVERIFIABLE"),
        ([record(available=False)], "UNVERIFIABLE"),
        ([record(), record("Old"), record(), record("Old")], "INCONSISTENT"),
    ],
)
def test_deadline_identity_unavailability_and_unstable_samples_are_not_passed(sequence, expected):
    result = temporal(sequence)
    assert result["status"] == expected
    assert result["samples"][-1]["elapsed_seconds"] == 6


def test_slow_observation_cannot_pass_after_deadline():
    clock = [0]

    def observe(remaining):
        clock[0] += 9
        return record()

    result = observe_sync(
        observe,
        "n1",
        {"title": "New"},
        {"sla_seconds": 6, "poll_seconds": 2, "stable_samples": 2},
        clock=lambda: clock[0],
    )
    assert result["status"] != "CONSISTENT"


def test_repeated_poll_evidence_gets_unique_names_without_disabling_archive_checks(tmp_path, monkeypatch):
    from app.aiqe.schemas.contracts import EvidenceFile
    from app.aiqe.services.node_executor import NodeExecution
    from app.services.sports_qa_evidence import redact_runner_execution
    from app.services import execution_evidence_store as store

    files = [EvidenceFile(name="sync-api.response.json", artifact_type="response", mime_type="application/json",
                          content=json.dumps({"sample": index}).encode()) for index in range(3)]
    execution = redact_runner_execution(NodeExecution(status="PASSED", evidence=files), {})
    names = [item.name for item in execution.evidence]
    assert len(set(names)) == 3 and all(name.endswith(".response.json") for name in names)
    assert [json.loads(item.content)["sample"] for item in execution.evidence] == [0, 1, 2]
    monkeypatch.setattr(store, "evidence_root", lambda: tmp_path)
    manifest = store.save_bundle(job_id=1, attempt=1, files=[(item.name, item.content) for item in execution.evidence])
    assert manifest["file_count"] == 3
    with pytest.raises(store.EvidenceStoreError, match="重复"):
        store.save_bundle(job_id=2, attempt=1, files=[("same.json", b"{}"), ("same.json", b"{}")])
