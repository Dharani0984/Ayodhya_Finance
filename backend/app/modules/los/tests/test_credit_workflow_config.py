import importlib.util
from pathlib import Path


MIGRATION = (Path(__file__).resolve().parents[4] / "services" / "los" / "alembic" /
             "versions" / "0027_personal_employee_credit_workflow.py")


def _migration():
    spec = importlib.util.spec_from_file_location("credit_workflow_migration", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_personal_credit_and_pre_sanction_steps_match_configured_scope():
    flow = {"stages": [
        {"code": "Credit", "label": "Credit", "steps": []},
        {"code": "Pre-Sanction", "label": "Pre-Sanction", "steps": []},
    ]}
    configured = _migration()._update_flow(flow)
    stages = {stage["label"]: stage for stage in configured["stages"]}
    assert stages["Credit"]["sub_stages"] == [
        "Credit Allocation", "Credit Appraisal", "Deviation Review", "Credit Recommendation"]
    assert stages["Pre-Sanction"]["sub_stages"] == ["Conditions Review", "Final Credit Approval"]
    assert not {"Valuation", "Legal (TSR)"}.intersection(stages["Pre-Sanction"]["sub_stages"])
    assert configured["credit_workspace"]["enabled"] is True

