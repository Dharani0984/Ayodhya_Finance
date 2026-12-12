"""Configure Personal/Employee sanction through disbursal and persist its state."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0029_post_sanction_workflow"
down_revision = "0028_disbursal_fee_model"
branch_labels = None
depends_on = None


STAGES = [
    ("Sanction", [("Sanction Decision", "SANCTION"), ("Sanction Order + KFS", "SANCTION"), ("Customer Acceptance", "OPS")]),
    ("Post-Ops", [("Agreement Generation", "POSTOPS"), ("Agreement Verification", "POSTOPS"), ("eSign", "POSTOPS"), ("eNACH Mandate", "POSTOPS"), ("Pre-disbursement Clearance", "POSTOPS")]),
    ("QC", [("QC Checklist", "QC"), ("Rework", "QC"), ("QC Approval", "QC")]),
    ("Disbursal", [("Bank Verification", "DISBURSEMENT"), ("Disbursement Request", "DISBURSEMENT"), ("Disbursement Approval", "DISBURSEMENT"), ("Payout (UTR)", "DISBURSEMENT")]),
]
STAGE_TAT_POLICY_KEYS = {
    "Sanction": "tat_sanction_hours",
    "Post-Ops": "tat_rtd_hours",
    "QC": "tat_rtd_hours",
    "Disbursal": "tat_disbursement_hours",
}


def _configure(flow):
    flow = dict(flow)
    configured = [dict(item) for item in flow.get("stages", [])]
    for stage_name, steps in STAGES:
        stage = next((row for row in configured if row.get("label") == stage_name), None)
        if not stage:
            continue
        stage["steps"] = [{"code": "".join(ch.lower() if ch.isalnum() else "_" for ch in label).strip("_"),
            "label": label, "sort_order": order, "owner_role": owner, "mandatory": label != "Rework",
            "parallel": False, "applicable_products": None, "tat_policy_key": STAGE_TAT_POLICY_KEYS[stage_name]}
            for order, (label, owner) in enumerate(steps, 1)]
        stage["sub_stages"] = [label for label, _ in steps]
        stage["entry_substage"] = steps[0][0]
    flow["stages"] = configured
    flow["post_sanction_workflow"] = {
        "enabled": True, "integration_mode": "MOCK",
        "sanction_validity_policy_key": "sanction_validity_days",
        "disbursement_payment_mode_policy_key": "disbursement_payment_mode_rules",
        "disbursement_approval_policy_key": "disbursement_approval_limits",
        "reconciliation_policy_key": "disbursement_reconciliation_rules",
        "sanction_order_template_type": "SANCTION_ORDER",
        "kfs_template_type": "KFS",
        "agreement_template_type": "AGREEMENT",
        "qc_checklist_template_type": "QC_CHECKLIST",
        "notification_template_type": "POST_SANCTION_NOTIFICATION",
        "qc_rework_reason_type": "QC_REWORK",
        "agreement_verification_checks": ["sanction_terms", "kfs", "fee_breakup", "signatures"],
    }
    return flow


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("post_sanction_workflow_state"):
        op.create_table("post_sanction_workflow_state",
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), primary_key=True),
            sa.Column("step_state", sa.JSON(), nullable=False),
            sa.Column("sanction", sa.JSON()), sa.Column("fee_breakup", sa.JSON()),
            sa.Column("documents", sa.JSON(), nullable=False), sa.Column("agreement", sa.JSON()),
            sa.Column("esign", sa.JSON()), sa.Column("enach", sa.JSON()), sa.Column("fallback_payment", sa.JSON()),
            sa.Column("conditions", sa.JSON(), nullable=False), sa.Column("qc", sa.JSON()),
            sa.Column("bank_verification", sa.JSON()), sa.Column("disbursement_request", sa.JSON()),
            sa.Column("disbursement_approval", sa.JSON()), sa.Column("payout", sa.JSON()),
            sa.Column("postops_maker_id", sa.BigInteger()), sa.Column("qc_maker_id", sa.BigInteger()),
            sa.Column("payout_idempotency_key", sa.String(100), unique=True),
            sa.Column("payout_attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("reconciliation_status", sa.String(32)), sa.Column("tat_due_at", sa.DateTime()),
            sa.Column("tat_breached", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("updated_by", sa.BigInteger()), sa.Column("updated_at", sa.DateTime(), nullable=False))
    if not inspector.has_table("post_sanction_approvals"):
        op.create_table("post_sanction_approvals",
            sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
            sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
            sa.Column("approval_type", sa.String(32), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("proposed", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
            sa.Column("checker_id", sa.BigInteger()), sa.Column("comment", sa.String(1000)),
            sa.Column("reason_code", sa.String(60)), sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("decided_at", sa.DateTime()),
            sa.UniqueConstraint("application_id", "approval_type", "version", name="uq_post_sanction_approval_version"))
    if inspector.has_table("post_sanction_approvals"):
        index_names = {index["name"] for index in sa.inspect(bind).get_indexes("post_sanction_approvals")}
        if "ix_post_sanction_approval_pending" not in index_names:
            op.create_index("ix_post_sanction_approval_pending", "post_sanction_approvals", ["approval_type", "status"])

    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    current = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not current:
        return
    configuration = dict(current["configuration"] or {})
    products = dict(configuration.get("products") or {})
    for code, flow in list(products.items()):
        if "PERSONAL" in str(code).upper() or "EMPLOYEE" in str(code).upper():
            products[code] = _configure(flow)
    configuration["products"] = products
    if configuration != (current["configuration"] or {}):
        revision = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
        stamp = datetime.now(timezone.utc).replace(tzinfo=None)
        master_values = {"configuration": configuration, "revision": revision}
        if "updated_at" in master.c:
            master_values["updated_at"] = stamp
        bind.execute(master.update().where(master.c.id == 1).values(**master_values))
        bind.execute(versions.insert().values(revision=revision, configuration=configuration,
            status="APPROVED", maker_id=None, checker_id=None,
            change_reason="Personal / Employee sanction to disbursal workflow", created_at=stamp, approved_at=stamp))

    summary = sa.Table("los_summary", sa.MetaData(), autoload_with=bind)
    history = sa.Table("stage_history", sa.MetaData(), autoload_with=bind)
    requirements = sa.Table("loan_requirement", sa.MetaData(), autoload_with=bind)
    products_table = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    personal_products = sa.select(products_table.c.id).where(sa.or_(
        products_table.c.product_code.ilike("%PERSONAL%"), products_table.c.product_code.ilike("%EMPLOYEE%")))
    personal_applications = sa.select(requirements.c.application_id).where(
        requirements.c.product_version_id.in_(personal_products))
    rows = bind.execute(sa.select(summary).where(summary.c.stage == "Post-Ops",
        summary.c.sub_stage == "Security Creation", summary.c.application_id.in_(personal_applications))).mappings().all()
    for row in rows:
        bind.execute(summary.update().where(summary.c.application_id == row["application_id"]).values(
            sub_stage="Pre-disbursement Clearance", stage_entered_at=stamp))
        values = {"application_id": row["application_id"], "actor_id": 0,
            "from_stage": "Post-Ops", "to_stage": "Post-Ops", "remarks": "Security Creation disabled for Personal / Employee Loan",
            "elapsed_seconds": 0, "created_at": stamp}
        if "from_sub_stage" in history.c: values.update(from_sub_stage="Security Creation", to_sub_stage="Pre-disbursement Clearance")
        if "from_status" in history.c: values.update(from_status=row["status"], to_status=row["status"])
        bind.execute(history.insert().values(**values))


def downgrade():
    # Workflow history and payout idempotency records are retained on rollback.
    pass
