"""Create reference-data master tables with module prefixes."""
from alembic import op
import sqlalchemy as sa

revision = "masters_0001_reference_masters"
down_revision = None
branch_labels = None
depends_on = None


def common_columns():
    return [
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="ACTIVE"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    ]


def upgrade():
    op.create_table(
        "masters_vendors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("vendor_type", sa.String(24), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("contact", sa.JSON(), nullable=False),
        sa.Column("gst_number", sa.String(20)),
        sa.Column("pan_number", sa.String(12)),
        sa.Column("bank_details_encrypted", sa.Text()),
        sa.Column("empanelment_status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("empanelment_from", sa.Date()),
        sa.Column("empanelment_to", sa.Date()),
        sa.Column("fee_schedule", sa.JSON(), nullable=False),
        *common_columns(),
    )
    op.create_index("ix_masters_vendors_type", "masters_vendors", ["vendor_type"])
    op.create_index("ix_masters_vendors_name", "masters_vendors", ["name"])
    op.create_table(
        "masters_vendor_branches",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("branch_id", sa.Integer(), nullable=False), *common_columns(),
        sa.UniqueConstraint("vendor_id", "branch_id", "deleted_at", name="uq_masters_vendor_branch"),
    )
    op.create_table(
        "masters_vendor_cities",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("city_id", sa.Integer(), nullable=False), *common_columns(),
        sa.UniqueConstraint("vendor_id", "city_id", "deleted_at", name="uq_masters_vendor_city"),
    )
    op.create_table(
        "masters_banks",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(180), nullable=False),
        sa.Column("ifsc_prefix", sa.String(4), nullable=False), *common_columns(),
    )
    op.create_index("ix_masters_banks_ifsc_prefix", "masters_banks", ["ifsc_prefix"])
    op.create_table(
        "masters_lenders",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(180), nullable=False),
        sa.Column("lender_type", sa.String(40), nullable=False), sa.Column("agreement_from", sa.Date()),
        sa.Column("agreement_to", sa.Date()), *common_columns(),
    )
    op.create_table(
        "masters_states",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("code", sa.String(12), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False), *common_columns(),
    )
    op.create_table(
        "masters_cities",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("state_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(20)), sa.Column("name", sa.String(120), nullable=False), *common_columns(),
    )
    op.create_index("ix_masters_cities_state_name", "masters_cities", ["state_id", "name"])
    op.create_table(
        "masters_pincodes",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("pincode", sa.String(6), nullable=False),
        sa.Column("city_id", sa.Integer(), nullable=False), *common_columns(),
    )
    op.create_index("ix_masters_pincodes_code", "masters_pincodes", ["pincode"])
    op.create_table(
        "masters_branch_serviceability",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("branch_id", sa.Integer(), nullable=False),
        sa.Column("pincode_id", sa.Integer(), nullable=False), *common_columns(),
        sa.UniqueConstraint("branch_id", "pincode_id", "deleted_at", name="uq_masters_branch_pincode"),
    )
    op.create_table(
        "masters_reason_codes",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("code", sa.String(60), nullable=False),
        sa.Column("reason_type", sa.String(24), nullable=False), sa.Column("text", sa.String(500), nullable=False),
        sa.Column("stage", sa.String(80)), *common_columns(),
    )
    op.create_index("ix_masters_reason_type_code", "masters_reason_codes", ["reason_type", "code"])
    op.create_table(
        "masters_holidays",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(180), nullable=False),
        sa.Column("holiday_date", sa.Date(), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False), sa.Column("state_id", sa.Integer()),
        sa.Column("branch_id", sa.Integer()), sa.Column("source", sa.String(300)), *common_columns(),
    )
    op.create_index("ix_masters_holidays_date", "masters_holidays", ["holiday_date", "scope"])
    op.create_table(
        "masters_weekly_offs",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("state_id", sa.Integer()), sa.Column("branch_id", sa.Integer()),
        sa.Column("weekday", sa.Integer(), nullable=False), sa.Column("week_of_month", sa.Integer()), *common_columns(),
    )
    op.create_table(
        "masters_working_hours",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("state_id", sa.Integer()), sa.Column("branch_id", sa.Integer()),
        sa.Column("opens_at", sa.Time(), nullable=False), sa.Column("closes_at", sa.Time(), nullable=False), *common_columns(),
    )
    op.create_table(
        "masters_audit_events",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("event_id", sa.String(36), nullable=False, unique=True),
        sa.Column("entity", sa.String(60), nullable=False), sa.Column("entity_id", sa.Integer()),
        sa.Column("action", sa.String(24), nullable=False), sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False), sa.Column("occurred_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "masters_bulk_imports",
        sa.Column("batch_id", sa.String(36), primary_key=True), sa.Column("resource", sa.String(24), nullable=False),
        sa.Column("rows_json", sa.JSON(), nullable=False), sa.Column("errors_json", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Integer(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("committed_at", sa.DateTime()),
    )


def downgrade():
    for name in (
        "masters_bulk_imports", "masters_audit_events", "masters_working_hours", "masters_weekly_offs",
        "masters_holidays", "masters_reason_codes", "masters_branch_serviceability", "masters_pincodes",
        "masters_cities", "masters_states", "masters_lenders", "masters_banks", "masters_vendor_cities",
        "masters_vendor_branches", "masters_vendors",
    ):
        op.drop_table(name)
