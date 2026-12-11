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

def test_demo_case_mapping_maps_legacy_state():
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


def test_per_product_stage_metadata_and_workflow_rules():
    product_migration_path = Path(__file__).parents[1] / "backend" / "services" / "los" / "alembic" / "versions" / "0013_product_workflow_snapshots.py"
    product_spec = spec_from_file_location("product_workflow_snapshots", product_migration_path)
    product_migration = module_from_spec(product_spec)
    product_spec.loader.exec_module(product_migration)
    config = product_migration.build_product_configs(workflow.make_configuration({}))
    lap_stages = config["products"]["LAP_MORTGAGE"]["stages"]
    personal_stages = config["products"]["PERSONAL_EMPLOYEE"]["stages"]
    pre_sanction_lap = next(stage for stage in lap_stages if stage["code"] == "Pre-Sanction")
    pre_sanction_personal = next(stage for stage in personal_stages if stage["code"] == "Pre-Sanction")
    assert [step["label"] for step in pre_sanction_lap["steps"][:2]] == ["Valuation", "Legal (TSR)"]
    assert [step["label"] for step in pre_sanction_personal["steps"]] == ["Conditions Review", "Final Credit Approval"]
    assert all(step.get("owner_role") and isinstance(step.get("mandatory"), bool) for stage in lap_stages for step in stage["steps"])
    assert config["step_statuses"] == ["Pending", "In Progress", "Completed", "Query Raised", "Rework"]
    assert config["lock_rules"]["after_step"] == "Sales Submission"
    assert config["lock_rules"]["reopen_only_when_query_open"] is True
    assert all(rule["maker_must_differ_from_checker"] for rule in config["maker_checker_rules"].values())
    assert config["back_loops"]["qc_fail"]["to_step"] == "FAILED_POST_OPS_STEP"
    assert config["back_loops"]["disbursement_approval_reject"]["to_step"] == "Disbursement Request"
    assert ("Application", "Pre-Ops") in {(edge["from"], edge["to"]) for edge in config["allowed_stage_transitions"]}
    assert ("QC", "Disbursal") in {(edge["from"], edge["to"]) for edge in config["allowed_stage_transitions"]}
    assert ("QC", "Post-Ops") in {(edge["from"], edge["to"]) for edge in config["allowed_stage_transitions"]}
