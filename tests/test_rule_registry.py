"""Generated checks for the canonical completion and business rule registry."""
from pathlib import Path

import pytest

from app.modules.los.services.rule_registry import (
    FIELD_METADATA, REGISTRY, build_application_rules, check_registered_rule,
    evaluate_application_rules, registry_rules, validate_registry,
)


@pytest.mark.parametrize("rule", registry_rules(), ids=lambda rule: rule["rule_code"])
def test_registry_static_rules_are_exercised(rule):
    assert rule["check_function"] in {
        "mobile_format", "pan_format", "amount_range", "tenure_range", "age_range",
        "allowed_value", "minimum_value", "maximum_value", "numeric_range",
        "apr_not_below_nominal", "fee_lock_or_kfs_reissue", "configured_target",
        "decimal_equal", "reason_code", "different_employee", "idempotent_once",
    }
    check = rule["check_function"]
    context = {
        "minimum": 100, "maximum": 500, "allowed_values": ["SALARIED", "CONTRACT"],
        "apr": 24, "nominal": 24, "accepted": {"fee": 1}, "current": {"fee": 1},
        "configured_targets": ["eSign"], "expected": "100.00", "actual": "100.00",
        "active_reason_codes": ["CUSTOMER_REQUEST"], "maker": 1, "checker": 2,
        "effect_count": 1, "event_count": 1,
    }
    invalid = {
        "mobile_format": "123", "pan_format": "", "amount_range": None,
        "tenure_range": None, "age_range": None, "allowed_value": "UNKNOWN",
        "minimum_value": None, "maximum_value": None, "numeric_range": None,
        "apr_not_below_nominal": None, "fee_lock_or_kfs_reissue": None,
        "configured_target": "UNKNOWN", "decimal_equal": None, "reason_code": "",
        "different_employee": None, "idempotent_once": None,
    }[check]
    invalid_context = dict(context)
    if check == "apr_not_below_nominal": invalid_context.update(apr=23, nominal=24)
    if check == "fee_lock_or_kfs_reissue": invalid_context.update(current={"fee": 2}, kfs_reissued=False)
    if check == "decimal_equal": invalid_context.update(expected="100", actual="99")
    if check == "different_employee": invalid_context.update(maker=1, checker=1)
    if check == "idempotent_once": invalid_context.update(effect_count=2, event_count=2)
    assert not check_registered_rule(rule["rule_code"], invalid, **invalid_context), rule["rule_code"]
    valid = {
        "mobile_format": "9876543210", "pan_format": "ABCDE1234F", "amount_range": 100,
        "tenure_range": 100, "age_range": 100, "allowed_value": "SALARIED",
        "minimum_value": 100, "maximum_value": 500, "numeric_range": 100,
        "apr_not_below_nominal": None, "fee_lock_or_kfs_reissue": None,
        "configured_target": "eSign", "decimal_equal": None,
        "reason_code": "CUSTOMER_REQUEST", "different_employee": None,
        "idempotent_once": None,
    }[check]
    assert check_registered_rule(rule["rule_code"], valid, **context), rule["rule_code"]
    if check in {"amount_range", "tenure_range", "age_range", "numeric_range"}:
        assert not check_registered_rule(rule["rule_code"], 99, **context)
        assert check_registered_rule(rule["rule_code"], 500, **context)
        assert not check_registered_rule(rule["rule_code"], 501, **context)
    if check == "minimum_value":
        assert not check_registered_rule(rule["rule_code"], 99, **context)
        assert check_registered_rule(rule["rule_code"], 100, **context)
    if check == "maximum_value":
        assert check_registered_rule(rule["rule_code"], 500, **context)
        assert not check_registered_rule(rule["rule_code"], 501, **context)


def test_registry_has_ui_field_and_test_for_every_static_rule():
    assert validate_registry()
    source = (Path(__file__).resolve().parents[1] / "frontend/src/main.jsx").read_text(encoding="utf-8")
    tests = Path(__file__).read_text(encoding="utf-8")
    for rule in registry_rules():
        assert rule["field"], rule["rule_code"]
        assert rule["test_id"] in tests, rule["rule_code"]
        ui = "\n".join(path.read_text(encoding="utf-8") for path in (Path(__file__).resolve().parents[1] / "frontend/src").glob("*.jsx"))
        field_key = rule["field"].removeprefix("field-").replace("-", "_")
        assert field_key in ui or rule["field"] in ui, rule["rule_code"]


def test_generated_application_rules_block_missing_employment_and_map_to_financial_field():
    configuration = {"application_stage": {
        "mandatory_sections": ["employment_income"],
        "sections": {"employment_income": {"mandatory_fields": ["employer_name", "net_salary"]}},
    }}
    rules = build_application_rules(configuration)
    employer = next(rule for rule in rules if rule["field_key"] == "employer_name")
    assert employer["tab"] == "Financial"
    assert employer["field"] == "field-employer_name"
    result = evaluate_application_rules(configuration, sections={"employment_income": {"payload": {"net_salary": 50000}, "completion_status": "DRAFT"}})
    missing = next(item for item in result["items"] if item.get("field_key") == "employer_name")
    assert missing["status"] == "Missing"
    assert missing["label"] == "Employer name"
    assert missing["error"] == "Financial tab · Employer name is required"
    assert result["ready"] is False


@pytest.mark.parametrize("template_name", ["required_field", "required_section", "required_document", "no_open_query"])
def test_registry_required_rule_missing_valid_boundary(template_name):
    template = REGISTRY["templates"][template_name]
    assert template["field"]
    assert template["test_id"] in Path(__file__).read_text(encoding="utf-8")
    if template_name == "required_field":
        config = {"application_stage": {"sections": {"employment_income": {"mandatory_fields": ["employer_name"]}}}}
        missing = evaluate_application_rules(config)
        valid = evaluate_application_rules(config, sections={"employment_income": {"payload": {"employer_name": "ABC Ltd"}}})
        assert next(item for item in missing["items"] if item.get("field_key") == "employer_name")["done"] is False
        assert next(item for item in valid["items"] if item.get("field_key") == "employer_name")["done"] is True
        assert not evaluate_application_rules(config, sections={"employment_income": {"payload": {"employer_name": "   "}}})["ready"]
    elif template_name == "required_section":
        config = {"application_stage": {"mandatory_sections": ["test_section"]}}
        assert evaluate_application_rules(config)["ready"] is False
        assert evaluate_application_rules(config, sections={"test_section": {"completion_status": "COMPLETE"}})["ready"] is True
    elif template_name == "required_document":
        config = {"required_documents": ["aadhaar"]}
        assert evaluate_application_rules(config)["ready"] is False
        assert evaluate_application_rules(config, documents=[{"category": "aadhaar", "review_status": "PENDING"}])["ready"] is True
        assert evaluate_application_rules(config, documents=[{"category": "aadhaar", "review_status": "REJECTED"}])["ready"] is False
    else:
        config = {"required_sections": ["borrower"]}
        sections = {"borrower": {"completion_status": "COMPLETE", "payload": {"full_name": "Test Borrower"}}}
        assert evaluate_application_rules(config, sections=sections)["ready"] is True
        assert evaluate_application_rules(config, sections=sections, queries=[{"status": "OPEN"}])["ready"] is False
