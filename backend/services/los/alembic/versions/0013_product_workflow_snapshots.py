"""Expand per-product workflow configurations without changing case data."""
from datetime import datetime, timezone
from alembic import op
import sqlalchemy as sa

revision = "0013_product_workflow_snapshots"
down_revision = "0012_workflow_case_normalization"
branch_labels = None
depends_on = None

def build_product_configs(configuration):
    all_stages = configuration.get("stages", [])
    products = dict(configuration.get("products") or {})
    for code, product in products.items():
        configured_stages = []
        for source in all_stages:
            stage = dict(source)
            eligible_steps = [
                dict(step) for step in source.get("steps", [])
                if not step.get("applicable_products") or code in step["applicable_products"]
            ]
            stage["steps"] = eligible_steps
            stage["sub_stages"] = [step["label"] for step in eligible_steps]
            if stage.get("entry_substage") not in stage["sub_stages"]:
                stage["entry_substage"] = stage["sub_stages"][0] if stage["sub_stages"] else None
            configured_stages.append(stage)
        products[code] = {**product, "stages": configured_stages}
    return {**configuration, "products": products,
        "back_loops": {
            "credit_query": {"from_stage": "Credit", "to_stage": "Application", "to_step": "Sales Submission"},
            "adverse_legal_or_valuation": {"from_stage": "Pre-Sanction", "to_stage": "Credit", "to_step": "Credit Appraisal"},
            "qc_fail": {"from_stage": "QC", "to_stage": "Post-Ops", "to_step": "FAILED_POST_OPS_STEP"},
            "disbursement_approval_reject": {"from_stage": "Disbursal", "to_stage": "Disbursal", "to_step": "Disbursement Request"},
        },
        "lock_rules": {"after_step": "Sales Submission", "stage": "Application", "reopen_only_when_query_open": True},
        "maker_checker_rules": {
            "Deviation Review": {"maker_must_differ_from_checker": True},
            "Sanction Decision": {"maker_must_differ_from_checker": True},
            "Disbursement Approval": {"maker_must_differ_from_checker": True},
        },
        "sequential_steps": True,
        "allowed_stage_transitions": [
            {"from": "Application", "to": "Pre-Ops"},
            {"from": "Pre-Ops", "to": "Credit"},
            {"from": "Credit", "to": "Pre-Sanction"},
            {"from": "Credit", "to": "Application"},
            {"from": "Pre-Sanction", "to": "Sanction"},
            {"from": "Pre-Sanction", "to": "Credit"},
            {"from": "Sanction", "to": "Post-Ops"},
            {"from": "Sanction", "to": "Sanction"},
            {"from": "Post-Ops", "to": "QC"},
            {"from": "QC", "to": "Disbursal"},
            {"from": "QC", "to": "Post-Ops"},
            {"from": "Disbursal", "to": "Disbursal"},
        ],
    }

def upgrade():
    bind = op.get_bind()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    row = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not row:
        return
    configuration = build_product_configs(row["configuration"] or {})
    revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or row["revision"]) + 1
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=configuration, revision=revision_num, updated_at=now,
    ))
    bind.execute(versions.insert().values(
        revision=revision_num, configuration=configuration, status="APPROVED",
        maker_id=None, checker_id=None, change_reason="Per-product workflow configuration baseline",
        created_at=now, approved_at=now,
    ))

def downgrade():
    # Preserve the approved version because cases may already use this revision.
    pass
