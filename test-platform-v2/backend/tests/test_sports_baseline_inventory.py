"""Coverage counts must never masquerade as executed cases or production approval."""

import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location("sports_inventory", ROOT / "scripts/qa/sports_baseline_inventory.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


def test_coverage_ledger_preserves_real_denominators():
    result = inventory.summary(inventory.load_catalog())
    assert result["module_groups"] == 30 and result["admin_menu_entries"] == 66
    assert result["check_templates"] == 119 and result["live_verified_test5"] == 15
    assert result["planned"] == 104 and result["fully_covered_modules"] == 0
    assert result["functional_coverage_percent"] is None and result["production_verified"] == 0


def test_new_check_cannot_inherit_original_verification():
    catalog = inventory.load_catalog()
    case = catalog["checks"][0]
    case["implementation_status"] = "LIVE_VERIFIED_TEST5"
    case["existing_case_id"] = "S01"
    with pytest.raises(ValueError, match="cannot inherit"):
        inventory.validate_catalog(catalog)


def test_production_plan_has_no_login_writes_or_execution_route():
    catalog = inventory.load_catalog()
    plan = inventory.profile_plan(catalog, "production_public")
    assert not plan["execution_ready"] and not plan["workflow_created"] and not plan["schedule_created"]
    assert not plan["production_origins"] and "PRODUCTION_DENIED" in plan["production_backend_support"]
    selected = [c for c in catalog["checks"] if c["case_id"] in plan["check_ids"]]
    modules = {m["module_id"]: m for m in catalog["modules"]}
    assert selected and all(
        c["effect"] == "READ_ONLY" and modules[c["module_id"]]["surface"] == "frontend" for c in selected
    )
    assert "cases" not in plan and "nodes" not in plan


@pytest.mark.parametrize("path", ["/ee/version/refreshAllNode", "/ee/sports_live/sync_team", "/ee/client/logout"])
def test_get_with_side_effect_cannot_be_readonly(path):
    assert inventory.contract_safety("GET", path) == "SIDE_EFFECT_OR_TEST_SIGNAL_REQUIRES_BLOCK"
    assert inventory.contract_safety("GET", "/ee/faq/list") == "READ_SEMANTICS_UNREVIEWED"


def test_original_login_cannot_be_promoted_to_anonymous_production():
    catalog = inventory.load_catalog()
    case = next(c for c in catalog["checks"] if c["case_id"] == "S10")
    case["effect"] = "READ_ONLY"
    with pytest.raises(ValueError, match="cannot be widened"):
        inventory.validate_catalog(catalog)


def test_production_authority_cannot_be_embedded_in_inventory():
    for key, value in [("origins", ["https://example.com"]), ("schedule_enabled", True), ("frequency", 60)]:
        catalog = inventory.load_catalog()
        catalog["profiles"]["production_public"][key] = value
        with pytest.raises(ValueError, match="not authorized"):
            inventory.validate_catalog(catalog)


def test_invalid_or_empty_contracts_are_not_counted_as_ready():
    result = inventory.summary(inventory.load_catalog())
    bad = {Path(c["file"]).name: c["status"] for c in result["unusable_contracts"]}
    assert bad["admin-service.openapi.json"] == "INVALID_JSON"
    assert bad["gateway-service.openapi.json"] == bad["konfi-service.openapi.json"] == "NO_OPERATIONS"
    assert any(c["path"] == "/ee/version/refreshAllNode" for c in result["get_operations_with_side_effect_signals"])
