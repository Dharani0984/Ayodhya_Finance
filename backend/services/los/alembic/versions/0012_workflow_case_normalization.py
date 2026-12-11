"""Normalize legacy workflow rows to the approved workflow step vocabulary."""
from alembic import op
import sqlalchemy as sa

revision = "0012_workflow_case_normalization"
down_revision = "0011_workflow_redesign"
branch_labels = None
depends_on = None

STAGE_RENAMES = {"Sales": "Application", "Disbursement": "Disbursal"}
STEP_ALIASES = {
    ("Application", "Sales"): "Lead Registration",
    ("Application", "Login"): "Login Fee",
    ("Application", "PSR"): "PSR Upload",
    ("Pre-Sanction", "Pre-Sanction Credit"): "Final Credit Approval",
    ("Sanction", "Generate Sanction Order"): "Sanction Order + KFS",
    ("Sanction", "Decision declined"): "Sanction Decision",
    ("Post-Ops", "Agreement and KFS Verification"): "Agreement Verification",
    ("QC", "Quality Check"): "QC Checklist",
    ("QC", "Completed"): "QC Approval",
    ("Disbursal", "Disbursement"): "Payout (UTR)",
    ("Disbursal", "Payout"): "Payout (UTR)",
}

def normalize_case(stage, step, status, configuration):
    original_stage = stage
    stage = STAGE_RENAMES.get(stage, stage)
    if original_stage == "QC" and status == "Disbursed":
        return "Disbursal", "Payout (UTR)", "Completed"
    if original_stage == "Sales" and status == "Submitted":
        stage = "Pre-Ops"
    definition = next((item for item in configuration.get("stages", []) if item.get("code") == stage), None)
    if definition is None:
        return stage, step, status
    valid = definition.get("sub_stages") or []
    candidate = STEP_ALIASES.get((stage, step), step)
    if candidate not in valid:
        candidate = definition.get("entry_substage") or (valid[0] if valid else step)
    return stage, candidate, status

def upgrade():
    bind = op.get_bind()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    row = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not row:
        return
    configuration = row["configuration"] or {}
    summary = sa.Table("los_summary", sa.MetaData(), autoload_with=bind)
    for item in bind.execute(sa.select(summary.c.application_id, summary.c.stage, summary.c.sub_stage, summary.c.status)).mappings():
        stage, step, status = normalize_case(item["stage"], item["sub_stage"], item["status"], configuration)
        if (stage, step, status) != (item["stage"], item["sub_stage"], item["status"]):
            bind.execute(summary.update().where(summary.c.application_id == item["application_id"]).values(
                stage=stage, sub_stage=step, status=status,
            ))
    history = sa.Table("stage_history", sa.MetaData(), autoload_with=bind)
    for item in bind.execute(sa.select(history)).mappings():
        from_stage, from_step, _ = normalize_case(item["from_stage"], item["from_sub_stage"], "", configuration)
        to_stage, to_step, _ = normalize_case(item["to_stage"], item["to_sub_stage"], "", configuration)
        bind.execute(history.update().where(history.c.id == item["id"]).values(
            from_stage=from_stage, from_sub_stage=from_step, to_stage=to_stage, to_sub_stage=to_step,
        ))

def downgrade():
    # Labels may have been used by new case transitions; preserve data on downgrade.
    pass
