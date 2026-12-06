"""Generated task assets must preserve runtime contracts and honest coverage gaps."""

import importlib.util
import json
from pathlib import Path

import pytest

from app.schemas.sports_qa import SportsSuiteIn
from app.services.sports_qa_match_selection import TOKEN, strings
from app.services.sports_qa_validation import validate_suite

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("sports_tasks", ROOT / "scripts/qa/sports_baseline_tasks.py")
tasks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tasks)


def test_existing_suites_pass_actual_platform_validation_without_changing_nodes():
    catalog = tasks.load_catalog()
    tickets, suites = tasks.build_bundle(catalog)
    baseline = json.loads(tasks.BASELINE.read_text(encoding="utf8"))
    assert suites["daily-test5.json"] == baseline
    old = {case["case_id"]: case for case in baseline["cases"]}
    all_module_ids = set()
    for name, suite in suites.items():
        graph = validate_suite(SportsSuiteIn.model_validate(suite))
        assert len(graph["nodes"]) == len(suite["cases"])
        assert all(old[case["case_id"]] == case for case in suite["cases"])
        assert not any(case.get("blocked_reason") for case in suite["cases"])
        if name != "daily-test5.json":
            all_module_ids.update(case["case_id"] for case in suite["cases"])
    assert all_module_ids == set(old)
    assert len(suites) == 8 and len(old) == 15
    assert all(s["requires_fresh_human_approval"] for s in tickets["existing_runnable_suites"])


def test_non_match_modules_do_not_request_match_selection():
    _, suites = tasks.build_bundle(tasks.load_catalog())
    for suite in suites.values():
        dynamic = any(TOKEN.search(value) for value in strings(suite["cases"]))
        assert bool(suite.get("match_selection")) == dynamic


def test_all_planned_templates_have_tickets_with_independent_admin_leaf_acceptance():
    catalog = tasks.load_catalog()
    tickets, _ = tasks.build_bundle(catalog)
    by_id = {t["task_id"]: t for t in tickets["tasks"]}
    planned = [c for c in catalog["checks"] if c["implementation_status"] == "PLANNED"]
    assert len(planned) == tickets["implementation_templates"] == 104
    assert tickets["expanded_new_subchecks"] == 254
    for case in planned:
        ticket = by_id["DEV-" + case["case_id"]]
        assert not ticket["execution_ready"] and ticket["state"] in {"NOT_STARTED", "IN_PROGRESS"}
        assert case["expected"] in ticket["acceptance"]
        assert ticket["source_ref"] == case["source_ref"]
        assert "node" not in ticket and "cases" not in ticket
        module = next(m for m in catalog["modules"] if m["module_id"] == case["module_id"])
        if module["surface"] == "admin":
            assert [s["scope"] for s in ticket["subchecks"]] == module["coverage_units"]
    subchecks = [s for t in tickets["tasks"] for s in t.get("subchecks", [])]
    assert len({s["check_id"] for s in subchecks}) == 254
    assert sum(t["state"] == "IN_PROGRESS" for t in tickets["tasks"]) == 9
    slices = tickets["new_implementation_slices"]["slices"]
    assert sum(s["state"] == "LIVE_VERIFIED_TEST5" for s in slices) == 12
    assert sum(s["state"] == "IMPLEMENTED_NOT_LIVE_VERIFIED" for s in slices) == 0
    assert all(s["verification"]["outcome"] == "PASS" for s in slices if s["state"] == "LIVE_VERIFIED_TEST5")
    assert len({s["case_id"] for s in slices}) == 12


def test_dependency_graph_cannot_accept_missing_or_cyclic_tasks():
    for dependencies, match in [(["MISSING"], "Unknown dependency"), (["self"], "Cyclic")]:
        with pytest.raises(ValueError, match=match):
            tasks.validate_tasks({"tasks": [{"task_id": "self", "depends_on": dependencies}]})
    with pytest.raises(ValueError, match="Duplicate"):
        tasks.validate_tasks({"tasks": [{"task_id": "a"}, {"task_id": "a"}]})


def test_bundle_has_no_production_dispatch_or_new_approval():
    files, manifest = tasks.bundle_files()
    assert (
        not manifest["production_suite_created"]
        and not manifest["schedule_created"]
        and not manifest["approval_created"]
    )
    assert not any("production" in name for name in files)
    tickets = json.loads(files["development-tasks.json"])
    assert not tickets["production_enabled"] and not tickets["auto_approve"]
    by_id = {t["task_id"]: t for t in tickets["tasks"]}
    assert by_id["FOUNDATION-PRODUCTION"]["depends_on"] == ["ACCEPT-DAILY"]
    for ticket in tickets["tasks"]:
        if ticket.get("effect") in tasks.RESTRICTED:
            assert "FOUNDATION-ISOLATION" in ticket["depends_on"]
            assert ticket["task_id"] not in by_id["ACCEPT-DAILY"]["depends_on"]


def test_source_or_output_drift_requires_regeneration(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "DEFAULT_OUTPUT", tmp_path)
    tasks.write_bundle(tmp_path)
    first = (tmp_path / "manifest.json").read_bytes()
    tasks.write_bundle(tmp_path)
    assert (tmp_path / "manifest.json").read_bytes() == first
    tasks.check_bundle(tmp_path)
    changed = tmp_path / "module-m04-test5.json"
    changed.write_text("{}", encoding="utf8")
    with pytest.raises(ValueError, match="missing or stale"):
        tasks.check_bundle(tmp_path)


def test_output_cannot_escape_sports_directory(tmp_path):
    with pytest.raises(ValueError, match="stay inside"):
        tasks.write_bundle(tmp_path)


def test_committed_bundle_matches_current_sources():
    tasks.check_bundle(tasks.DEFAULT_OUTPUT)


def test_source_hash_ignores_checkout_line_endings_but_detects_content_change(tmp_path):
    file = tmp_path / "source.json"
    file.write_bytes(b'{"value":1}\r\n')
    first = tasks.digest(file)
    file.write_bytes(b'{"value":1}\n')
    assert tasks.digest(file) == first
    file.write_bytes(b'{"value":2}\n')
    assert tasks.digest(file) != first
