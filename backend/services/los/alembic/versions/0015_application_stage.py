"""Create LOS-owned Application-stage lead and case records."""
from alembic import op
import sqlalchemy as sa

revision = "0015_application_stage"
down_revision = "0014_workflow_transition_matrix"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "application_stage_cases",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("lead_number", sa.String(48), nullable=False, unique=True),
        sa.Column("application_number", sa.String(64), unique=True),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("branch_name_snapshot", sa.String(160), nullable=False),
        sa.Column("sourcing_employee_id", sa.BigInteger(), nullable=False),
        sa.Column("sourcing_employee_name_snapshot", sa.String(160), nullable=False),
        sa.Column("sourcing_employee_code_snapshot", sa.String(64), nullable=False),
        sa.Column("sourcing_employee_role_snapshot", sa.String(32), nullable=False),
        sa.Column("product_code", sa.String(48), nullable=False),
        sa.Column("sub_product_code", sa.String(48), nullable=False),
        sa.Column("customer_name", sa.String(200), nullable=False),
        sa.Column("mobile", sa.String(24), nullable=False),
        sa.Column("pan", sa.String(10)),
        sa.Column("email", sa.String(254)),
        sa.Column("date_of_birth", sa.Date(), nullable=False),
        sa.Column("requested_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tenure_months", sa.Integer(), nullable=False),
        sa.Column("loan_purpose", sa.String(255)),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("source_name_code", sa.String(160)),
        sa.Column("remarks", sa.Text()),
        sa.Column("duplicate_override", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("duplicate_override_reason_code", sa.String(64)),
        sa.Column("duplicate_override_reason", sa.String(500)),
        sa.Column("stage", sa.String(40), nullable=False, server_default="Application"),
        sa.Column("step", sa.String(80), nullable=False, server_default="Lead Registration"),
        sa.Column("status", sa.String(40), nullable=False, server_default="Lead"),
        sa.Column("step_state", sa.JSON(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("sales_locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("submitted_at", sa.DateTime()),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("deleted_at", sa.DateTime()),
    )
    op.create_index("ix_application_stage_mobile_pan", "application_stage_cases", ["mobile", "pan"])
    op.create_index("ix_application_stage_branch_status", "application_stage_cases", ["branch_id", "status"])
    op.create_index("ix_application_stage_product", "application_stage_cases", ["product_code", "sub_product_code"])

    op.create_table(
        "application_number_counters",
        sa.Column("branch_id", sa.BigInteger(), primary_key=True),
        sa.Column("product_code", sa.String(48), primary_key=True),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("last_value", sa.BigInteger(), nullable=False, server_default="0"),
    )

    op.create_table(
        "application_stage_sections",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("application_stage_cases.id"), nullable=False),
        sa.Column("section_code", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("completion_status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("updated_by", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("case_id", "section_code", name="uq_app_stage_section"),
    )
    op.create_table(
        "application_stage_documents",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("application_stage_cases.id"), nullable=False),
        sa.Column("document_code", sa.String(80), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("password_protected", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("received_physically", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("review_status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("rejection_reason", sa.String(500)),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "application_stage_login_fees",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("application_stage_cases.id"), nullable=False),
        sa.Column("receipt_number", sa.String(64), nullable=False, unique=True),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("gst_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("total_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("payment_mode", sa.String(32), nullable=False),
        sa.Column("reference_number", sa.String(120)),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("collected_by", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="POSTED"),
        sa.Column("reversal_reason", sa.String(500)),
        sa.Column("reversal_maker_id", sa.BigInteger()),
        sa.Column("reversal_checker_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "application_stage_history",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("application_stage_cases.id"), nullable=False),
        sa.Column("actor_id", sa.BigInteger()),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("from_step", sa.String(80)),
        sa.Column("to_step", sa.String(80)),
        sa.Column("from_status", sa.String(40)),
        sa.Column("to_status", sa.String(40)),
        sa.Column("reason", sa.String(500)),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    # Keep application records and numbering history if this migration is rolled back.
    pass
