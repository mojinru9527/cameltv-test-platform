"""Operator crash recovery and bounded execution, without external targets."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("sports_batch", ROOT / "scripts/qa/sports_batch.py")
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)


def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(batch.time, "sleep", lambda _: None)
    monkeypatch.setattr(batch.time, "time", lambda: 1000)
    args = SimpleNamespace(
        output=tmp_path,
        control_url="http://127.0.0.1:8367",
        project_id=1,
        suite_id="approved",
        version_task_id=1,
        max_runs=2,
        interval=0,
        timeout=10,
        poll=1,
    )
    calls, sessions, reports = [], {}, []

    def request(_, method, path, **kwargs):
        calls.append((method, path, kwargs))
        if path.endswith("/suites"):
            return [{"id": "approved", "checksum": "frozen"}]
        if path.endswith("/preflight"):
            return {"ok": True}
        if method == "POST":
            key = kwargs["json"]["idempotency_key"]
            sessions.setdefault(key, f"s{len(sessions) + 1}")
            return {"session_id": sessions[key]}
        return {
            "session_id": path.rsplit("/", 1)[-1],
            "suite_checksum": "frozen",
            "run_id": "run",
            "terminal": True,
            "outcome": "PASS",
            "passed": 13,
            "total": 13,
            "cases": [],
            "excluded_cases": [{"case_id": "S09", "reason": "known cross-environment link"}],
        }

    def run(transport=request):
        return batch.run_batch(None, args, transport, lambda report, _: reports.append(report))

    return args, calls, sessions, reports, request, run


def test_two_rounds_and_completed_resume_do_not_duplicate(tmp_path, monkeypatch):
    _, calls, sessions, reports, _, run = setup(tmp_path, monkeypatch)
    assert run() == 0
    assert len(sessions) == len(reports) == 2
    assert len({key for key in sessions}) == 2
    assert run() == 0
    assert len([c for c in calls if c[0] == "POST"]) == 2
    text = (tmp_path / "连续验收汇总.md").read_text(encoding="utf-8")
    assert "13/13" in text and "排除 S09" in text and "15/15" not in text


def test_ambiguous_post_reuses_persisted_key(tmp_path, monkeypatch):
    _, calls, sessions, _, request, run = setup(tmp_path, monkeypatch)

    def lose_response(client, method, path, **kwargs):
        result = request(client, method, path, **kwargs)
        if method == "POST":
            raise OSError("connection lost after server committed")
        return result

    with pytest.raises(OSError):
        run(lose_response)
    assert len(sessions) == 1
    assert run() == 0
    posts = [c[2]["json"]["idempotency_key"] for c in calls if c[0] == "POST"]
    assert posts[0] == posts[1] != posts[2]
    assert len(sessions) == 2


def test_interrupt_after_session_saved_resumes_get_only(tmp_path, monkeypatch):
    _, calls, sessions, _, request, run = setup(tmp_path, monkeypatch)

    def interrupt(client, method, path, **kwargs):
        if method == "GET" and "/sessions/" in path:
            raise KeyboardInterrupt
        return request(client, method, path, **kwargs)

    with pytest.raises(KeyboardInterrupt):
        run(interrupt)
    assert run() == 0
    assert len([c for c in calls if c[0] == "POST"]) == len(sessions) == 2


def test_expired_second_round_stops_without_launch(tmp_path, monkeypatch):
    _, _, sessions, _, request, run = setup(tmp_path, monkeypatch)

    def expire(client, method, path, **kwargs):
        if path.endswith("/preflight") and sessions:
            return {"ok": False, "issues": [{"code": "APPROVAL_REQUIRED"}]}
        return request(client, method, path, **kwargs)

    assert run(expire) == 2
    assert len(sessions) == 1
    assert "APPROVAL_REQUIRED" in (tmp_path / "连续验收汇总.md").read_text(encoding="utf-8")


def test_mismatched_resume_target_and_checksum_rejected(tmp_path, monkeypatch):
    args, _, _, _, request, run = setup(tmp_path, monkeypatch)
    assert run() == 0
    args.project_id = 2
    with pytest.raises(RuntimeError, match="恢复参数"):
        run()
    args.project_id = 1

    def changed(client, method, path, **kwargs):
        if path.endswith("/suites"):
            return [{"id": "approved", "checksum": "changed"}]
        return request(client, method, path, **kwargs)

    with pytest.raises(RuntimeError, match="指纹"):
        run(changed)


def test_timeout_does_not_cancel_or_launch_next_round(tmp_path, monkeypatch):
    _, calls, sessions, _, request, run = setup(tmp_path, monkeypatch)
    clock = iter([0, 11])
    monkeypatch.setattr(batch.time, "monotonic", lambda: next(clock))

    def pending(client, method, path, **kwargs):
        result = request(client, method, path, **kwargs)
        if "/sessions/" in path:
            result["terminal"] = False
        return result

    assert run(pending) == 3
    assert len(sessions) == 1
    assert not any("cancel" in c[1] for c in calls)
    assert json.loads((tmp_path / "batch-state.json").read_text(encoding="utf-8"))["status"] == "WAITING"
    monkeypatch.setattr(batch.time, "monotonic", lambda: 0)
    assert run() == 0
    assert len(sessions) == 2


def test_failure_preserved_and_admin_release_stops_next_round(tmp_path, monkeypatch):
    _, _, sessions, _, request, run = setup(tmp_path, monkeypatch)

    def failed(client, method, path, **kwargs):
        result = request(client, method, path, **kwargs)
        if "/sessions/" in path:
            result.update(
                outcome="FAIL",
                passed=12,
                failed=1,
                cases=[
                    {
                        "case_id": "S11",
                        "outcome": "FAIL",
                        "reasons": ["AUTH_LOGOUT_UNVERIFIED"],
                        "diagnostic": {"admin_session_cleanup": {"required": True, "logout_verified": False}},
                        "assertions": [{"key": "nav", "status": "FAIL", "expected": 200, "actual": 302}],
                        "evidence": [{"id": "proof", "type": "LOG"}],
                    }
                ],
            )
        return result

    assert run(failed) == 2
    assert len(sessions) == 1
    text = (tmp_path / "连续验收汇总.md").read_text(encoding="utf-8")
    assert "AUTH_LOGOUT_UNVERIFIED" in text and "302" in text and "proof" in text


def test_exclusive_journal_lock(tmp_path):
    with batch.journal_lock(tmp_path / "state.json"):
        with pytest.raises(RuntimeError, match="重复启动"):
            with batch.journal_lock(tmp_path / "state.json"):
                pytest.fail("second writer acquired lock")


def test_later_pass_does_not_hide_first_failure(tmp_path, monkeypatch):
    _, _, sessions, _, request, run = setup(tmp_path, monkeypatch)

    def first_failure(client, method, path, **kwargs):
        result = request(client, method, path, **kwargs)
        if "/sessions/s1" in path:
            result.update(outcome="FAIL", passed=12, failed=1)
        return result

    assert run(first_failure) == 1
    assert len(sessions) == 2
    state = json.loads((tmp_path / "batch-state.json").read_text(encoding="utf-8"))
    assert [r["report"]["outcome"] for r in state["rounds"]] == ["FAIL", "PASS"]


def test_approval_expiry_does_not_prevent_recovering_committed_session(tmp_path, monkeypatch):
    _, _, sessions, _, request, run = setup(tmp_path, monkeypatch)

    def lose_response(client, method, path, **kwargs):
        result = request(client, method, path, **kwargs)
        if method == "POST":
            raise OSError("response lost")
        return result

    with pytest.raises(OSError):
        run(lose_response)

    def expired(client, method, path, **kwargs):
        if path.endswith("/preflight"):
            return {"ok": False, "issues": [{"code": "APPROVAL_REQUIRED"}]}
        return request(client, method, path, **kwargs)

    assert run(expired) == 2
    assert len(sessions) == 1
    state = json.loads((tmp_path / "batch-state.json").read_text(encoding="utf-8"))
    assert state["rounds"][0]["status"] == "COMPLETED"


def progress_state(rounds=3):
    hashes = {
        f"{key}_sha256": "frozen-source"
        for key in ("runner", "driver", "executor", "auth", "business", "comparison", "match_selection", "policy")
    }
    return {
        "status": "COMPLETED",
        "target": {"rounds": rounds},
        "case_ids": ["S01"],
        "operator_events": [],
        "rounds": [
            {
                "report": {
                    "session_id": f"session-{index}",
                    "status": "COMPLETED",
                    "terminal": True,
                    "outcome": "PASS",
                    "cases": [
                        {
                            "case_id": "S01",
                            "outcome": "PASS",
                            "assertions": [{"status": "PASS"}],
                            "artifact_ids": ["proof"],
                            "diagnostic": {"runtime_provenance": dict(hashes)},
                        }
                    ],
                }
            }
            for index in range(rounds)
        ],
    }


def test_three_round_closure_does_not_hide_product_failure_or_claim_long_term_stability():
    state = progress_state()
    state["rounds"][1]["report"]["outcome"] = "FAIL"
    state["rounds"][1]["report"]["cases"][0]["outcome"] = "FAIL"
    progress = batch.trial_progress(state)
    assert progress["three_round_execution_observed"]
    assert progress["business_outcomes"] == {"PASS": 2, "FAIL": 1}
    assert not progress["sample_threshold_reached"]
    assert "待验证" in progress["long_term_stability"]


@pytest.mark.parametrize(
    "change", ["old_journal", "interrupted", "version_changed", "missing_provenance", "unreleased", "duplicate_session"]
)
def test_incomplete_observation_never_claims_unattended_same_version_execution(change):
    state = progress_state()
    case = state["rounds"][1]["report"]["cases"][0]
    if change == "old_journal":
        state.pop("operator_events")
    elif change == "interrupted":
        state["operator_events"].append({"kind": "RESUMED", "at": 1})
    elif change == "version_changed":
        case["diagnostic"]["runtime_provenance"]["business_sha256"] = "different"
    elif change == "missing_provenance":
        case["diagnostic"]["runtime_provenance"].pop("runner_sha256")
    elif change == "duplicate_session":
        state["rounds"][1]["report"]["session_id"] = "session-0"
    else:
        case["diagnostic"]["admin_session_cleanup"] = {"required": True, "logout_verified": False}
    assert not batch.trial_progress(state)["three_round_execution_observed"]


def test_twenty_rounds_do_not_count_excluded_or_evidence_missing_cases_as_samples():
    state = progress_state(20)
    state["case_ids"].append("S02")
    progress = batch.trial_progress(state)
    assert progress["case_samples_with_assertions_and_evidence"] == {"S01": 20, "S02": 0}
    assert not progress["sample_threshold_reached"]
    state["case_ids"].remove("S02")
    progress = batch.trial_progress(state)
    assert progress["sample_threshold_reached"]
    assert progress["long_term_stability"] == "待复核样本可比性"
    for item in state["rounds"]:
        item["report"]["cases"][0]["artifact_ids"] = []
    assert not batch.trial_progress(state)["sample_threshold_reached"]


def test_timeout_and_resume_events_are_preserved(tmp_path, monkeypatch):
    _, _, _, _, request, run = setup(tmp_path, monkeypatch)

    def interrupt(client, method, path, **kwargs):
        if method == "POST":
            raise KeyboardInterrupt
        return request(client, method, path, **kwargs)

    with pytest.raises(KeyboardInterrupt):
        run(interrupt)
    assert run() == 0
    state = json.loads((tmp_path / "batch-state.json").read_text(encoding="utf-8"))
    assert [e["kind"] for e in state["operator_events"]] == ["INTERRUPTED", "RESUMED"]
