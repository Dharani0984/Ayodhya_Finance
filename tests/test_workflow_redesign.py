"""Regression tests for configured workflow ordering and legacy case mapping."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

MIGRATION = Path(__file__).parents[1] / "backend" / "services" / "los" / "alembic" / "versions" / "0011_workflow_redesign.py"
spec = spec_from_file_location("workflow_redesign_migration", MIGRATION)
workflow = module_from_spec(spec)
spec.loader.exec_module(workflow)

def test_eight_stage_order_and_expected_step_sequence():
    config = workflow.make_configuration({})
    assert [stage["code"] for stage in config["stages"]] == [
        "Application", "Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "QC", "Disbursal"
    ]
    assert [step["label"] for step in config["stages"][6]["steps"]] == ["QC Checklist", "Rework", "QC Approval"]
    assert [step["label"] for step in config["stages"][7]["steps"]][-1] == "Payout (UTR)"
    assert "Decision declined" not in [step["label"] for stage in config["stages"] for step in stage["steps"]]
    assert "Completed" not in [step["label"] for stage in config["stages"] for step in stage["steps"]]

def test_product_configuration_tabs_and_conditional_steps():
    config = workflow.make_configuration({})
    assert len(config["products"]) == 12
    assert "Property" in config["products"]["LAP_MORTGAGE"]["tabs"]
    assert "Vehicle" in config["products"]["CAR_LOAN"]["tabs"]
    assert "Gold" in config["products"]["GOLD_LOAN"]["tabs"]
    assert "Property" not in config["products"]["PERSONAL_EMPLOYEE"]["tabs"]
    pre_sanction = next(stage for stage in config["stages"] if stage["code"] == "Pre-Sanction")
    valuation, legal = pre_sanction["steps"][:2]
    assert valuation["parallel"] and legal["parallel"]
    assert not valuation["mandatory"] and not legal["mandatory"]
    assert valuation["applicable_products"] == ["HOUSING", "LAP_MORTGAGE"]

def test_demo_case_mapping_keeps_case_identity_and_maps_legacy_state():
    migration_path = Path(__file__).parents[1] / "backend" / "services" / "los" / "alembic" / "versions" / "0012_workflow_case_normalization.py"
    mapping_spec = spec_from_file_location("workflow_case_normalization", migration_path)
    mapping = module_from_spec(mapping_spec)
    mapping_spec.loader.exec_module(mapping)
    config = workflow.make_configuration({})
    assert mapping.normalize_case("Sales", "legacy-sales-step", "Submitted", config) == (
        "Pre-Ops", "Document Scrutiny", "Submitted"
    )
    assert mapping.normalize_case("QC", "Completed", "Disbursed", config) == (
        "Disbursal", "Payout (UTR)", "Completed"
    )
    assert mapping.normalize_case("QC", "Completed", "Completed", config) == (
        "QC", "QC Approval", "Completed"
    )
