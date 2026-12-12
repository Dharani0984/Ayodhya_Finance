"""Add credit and pre-sanction workspace records and product workflow config."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0027_personal_employee_credit_workflow"
down_revision = "0026_excel_catalog_cleanup"
branch_labels = None
depends_on = None


def _step(code, label, order, owner, tat_key):
    return {"code": code, "label": label, "sort_order": order, "owner_role": owner,
            "mandatory": True, "parallel": False, "applicable_products": None,
            "tat_policy_key": tat_key}


def _update_flow(flow):
    flow = dict(flow)
    stages = [dict(item) for item in flow.get("stages", [])]
    for stage in stages:
        if stage.get("label") == "Credit":
            stage["steps"] = [
                _step("credit_allocation", "Credit Allocation", 1, "CREDIT", "tat_credit_hours"),
                _step("credit_appraisal", "Credit Appraisal", 2, "CREDIT", "tat_credit_hours"),
                _step("deviation_review", "Deviation Review", 3, "CREDIT", "tat_credit_hours"),
                _step("credit_recommendation", "Credit Recommendation", 4, "CREDIT", "tat_credit_hours"),
            ]
            stage["sub_stages"] = [row["label"] for row in stage["steps"]]
            stage["entry_substage"] = "Credit Allocation"
        elif stage.get("label") == "Pre-Sanction":
            stage["steps"] = [
                _step("conditions_review", "Conditions Review", 1, "PRESANCTION", "tat_sanction_hours"),
                _step("final_credit_approval", "Final Credit Approval", 2, "PRESANCTION", "tat_sanction_hours"),
            ]
            stage["sub_stages"] = [row["label"] for row in stage["steps"]]
            stage["entry_substage"] = "Conditions Review"
    flow["stages"] = stages
    flow["credit_workspace"] = {
        "enabled": True,
        "allocation_policy_key": "credit_allocation",
        "deviation_matrix_policy_key": "credit_deviation_approval_matrix",
        "authority_matrix_policy_key": "credit_approval_authority_matrix",
        "rate_bands_policy_key": "credit_rate_bands",
        "condition_template_type": "CREDIT_CONDITION",
        "bank_analysis_mode": "MOCK",
    }
    return flow


def _create_table_if_missing(name, *elements):
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *elements)


def _create_index_if_missing(name, table_name, *columns):
    inspector = sa.inspect(op.get_bind())
    existing = {item["name"] for item in inspector.get_indexes(table_name)}
    if name not in existing:
        op.create_index(name, table_name, list(columns))


def upgrade():
    _create_table_if_missing(
        "credit_workflow_state",
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), primary_key=True),
        sa.Column("assigned_analyst_id", sa.BigInteger()),
        sa.Column("priority", sa.String(24), nullable=False, server_default="NORMAL"),
        sa.Column("tat_started_at", sa.DateTime()), sa.Column("tat_due_at", sa.DateTime()),
        sa.Column("tat_paused_at", sa.DateTime()), sa.Column("tat_breached", sa.Boolean(), nullable=False, server_default=sa.false()),
        # MySQL rejects defaults on JSON columns on supported server versions.
        # The service supplies {} on its first insert, so keep the column
        # non-nullable without a database-level JSON default.
        sa.Column("step_state", sa.JSON(), nullable=False),
        sa.Column("decision_locked_at", sa.DateTime()), sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    _create_table_if_missing(
        "credit_assignments",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("analyst_id", sa.BigInteger(), nullable=False), sa.Column("assigned_by", sa.BigInteger(), nullable=False),
        sa.Column("allocation_type", sa.String(16), nullable=False), sa.Column("reason", sa.String(500)),
        sa.Column("workload_snapshot", sa.JSON(), nullable=False), sa.Column("assigned_at", sa.DateTime(), nullable=False),
        sa.Column("released_at", sa.DateTime()),
    )
    _create_index_if_missing("ix_credit_assignments_active", "credit_assignments", "analyst_id", "released_at")
    _create_table_if_missing(
        "credit_appraisals",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("original_values", sa.JSON(), nullable=False),
        sa.Column("assessed_values", sa.JSON(), nullable=False), sa.Column("bank_analysis", sa.JSON(), nullable=False),
        sa.Column("bureau_summary", sa.JSON(), nullable=False), sa.Column("eligibility", sa.JSON(), nullable=False),
        sa.Column("recommendation", sa.JSON(), nullable=False), sa.Column("credit_memo", sa.JSON(), nullable=False),
        sa.Column("comments", sa.JSON(), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("application_id", "version", name="uq_credit_appraisal_version"),
    )
    _create_index_if_missing("ix_credit_appraisals_case", "credit_appraisals", "application_id", "version")
    _create_table_if_missing(
        "credit_deviations",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("appraisal_id", sa.BigInteger(), sa.ForeignKey("credit_appraisals.id")),
        sa.Column("rule_code", sa.String(80), nullable=False), sa.Column("deviation_type", sa.String(48), nullable=False),
        sa.Column("actual_value", sa.JSON()), sa.Column("policy_value", sa.JSON()),
        sa.Column("reason_code", sa.String(60), nullable=False), sa.Column("mitigant", sa.String(2000), nullable=False),
        sa.Column("approver_role", sa.String(48), nullable=False), sa.Column("status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("checker_id", sa.BigInteger()),
        sa.Column("checker_comment", sa.String(1000)), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    _create_index_if_missing("ix_credit_deviations_case_status", "credit_deviations", "application_id", "status")
    _create_table_if_missing(
        "credit_conditions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("condition_type", sa.String(24), nullable=False), sa.Column("description", sa.String(1000), nullable=False),
        sa.Column("owner_role", sa.String(48), nullable=False), sa.Column("due_stage", sa.String(48), nullable=False),
        sa.Column("source_template_code", sa.String(80)), sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("created_by", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    _create_index_if_missing("ix_credit_conditions_case", "credit_conditions", "application_id", "condition_type", "status")
    _create_table_if_missing(
        "credit_decisions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("decision_type", sa.String(32), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(32), nullable=False), sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("maker_id", sa.BigInteger(), nullable=False),
        sa.Column("checker_id", sa.BigInteger()), sa.Column("reason_code", sa.String(60)),
        sa.Column("checker_comment", sa.String(1000)), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime()),
        sa.UniqueConstraint("application_id", "decision_type", "version", name="uq_credit_decision_version"),
    )
    _create_index_if_missing("ix_credit_decisions_case", "credit_decisions", "application_id", "decision_type", "version")

    bind = op.get_bind()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    current = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not current:
        return
    configuration = dict(current["configuration"] or {})
    products = dict(configuration.get("products") or {})
    products_updated = set()
    for code, flow in list(products.items()):
        code_upper = str(code).upper()
        if "PERSONAL" in code_upper or "EMPLOYEE" in code_upper:
            products[code] = _update_flow(flow)
            products_updated.add(code)
    if not products_updated and "PERSONAL_EMPLOYEE" in products:
        products["PERSONAL_EMPLOYEE"] = _update_flow(products["PERSONAL_EMPLOYEE"])
    configuration["products"] = products
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    if configuration != (current["configuration"] or {}):
        revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
        bind.execute(master.update().where(master.c.id == 1).values(
            configuration=configuration, revision=revision_num, updated_at=stamp))
        bind.execute(versions.insert().values(revision=revision_num, configuration=configuration,
            status="APPROVED", maker_id=None, checker_id=None,
            change_reason="Personal / Employee Credit and Pre-Sanction workflow baseline",
            created_at=stamp, approved_at=stamp))

    # Active personal/employee cases formerly sitting on collateral checks now
    # continue at Conditions Review. Their prior history remains untouched.
    summary = sa.Table("los_summary", sa.MetaData(), autoload_with=bind)
    requirements = sa.Table("loan_requirement", sa.MetaData(), autoload_with=bind)
    products_table = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    personal_product_ids = sa.select(products_table.c.id).where(
        sa.or_(products_table.c.product_code.ilike("%PERSONAL%"),
               products_table.c.product_code.ilike("%EMPLOYEE%")))
    personal_app_ids = sa.select(requirements.c.application_id).where(
        requirements.c.product_version_id.in_(personal_product_ids))
    bind.execute(summary.update().where(summary.c.application_id.in_(personal_app_ids),
        summary.c.stage == "Pre-Sanction", summary.c.sub_stage.in_(["Valuation", "Legal (TSR)"])).values(
            sub_stage="Conditions Review", status="Recommended", stage_entered_at=stamp))

    if sa.inspect(bind).has_table("application_stage_cases"):
        intake = sa.Table("application_stage_cases", sa.MetaData(), autoload_with=bind)
        bind.execute(intake.update().where(
            sa.or_(intake.c.product_code.ilike("%PERSONAL%"), intake.c.product_code.ilike("%EMPLOYEE%")),
            intake.c.stage == "Pre-Sanction", intake.c.step.in_(["Valuation", "Legal (TSR)"])
        ).values(step="Conditions Review", updated_at=stamp))


def downgrade():
    # Preserve credit decisions and user-created workflow records on rollback.
    pass
