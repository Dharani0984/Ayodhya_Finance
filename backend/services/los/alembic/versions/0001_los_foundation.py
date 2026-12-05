"""Create product configuration and application tables."""

import sqlalchemy as sa
from alembic import op

revision = "0001_los_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_versions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("product_code", sa.String(40), nullable=False),
        sa.Column("sub_product_code", sa.String(40), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("published_at", sa.DateTime()),
        sa.UniqueConstraint("product_code", "sub_product_code", "version"),
    )
    op.create_table(
        "application_details",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_number", sa.String(40), nullable=False, unique=True),
        sa.Column("customer_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("sourced_by_user_id", sa.BigInteger(), nullable=False),
        sa.Column("branch_id", sa.BigInteger(), nullable=False),
        sa.Column("role_id", sa.BigInteger(), nullable=False),
        sa.Column("latitude", sa.Numeric(9, 6)),
        sa.Column("longitude", sa.Numeric(9, 6)),
        sa.Column("location_captured_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "(latitude IS NULL AND longitude IS NULL AND location_captured_at IS NULL) OR "
            "(latitude IS NOT NULL AND longitude IS NOT NULL AND location_captured_at IS NOT NULL "
            "AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180)",
            name="ck_application_location",
        ),
    )
    op.create_index("ix_application_branch_created", "application_details", ["branch_id", "created_at"])
    op.create_table(
        "loan_requirement",
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), primary_key=True),
        sa.Column("product_version_id", sa.BigInteger(), sa.ForeignKey("product_versions.id"), nullable=False),
        sa.Column("requested_amount", sa.Numeric(18, 2), nullable=False),
        sa.Column("tenure_months", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(255)),
        sa.Column("product_fields", sa.JSON(), nullable=False),
        sa.CheckConstraint("requested_amount > 0 AND tenure_months > 0", name="ck_requested_terms"),
    )
    op.create_table(
        "los_summary",
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), primary_key=True),
        sa.Column("stage", sa.String(48), nullable=False),
        sa.Column("sub_stage", sa.String(48), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("assignee_user_id", sa.BigInteger()),
        sa.Column("stage_entered_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_los_queue", "los_summary", ["stage", "sub_stage", "status"])


def downgrade():
    op.drop_table("los_summary")
    op.drop_table("loan_requirement")
    op.drop_table("application_details")
    op.drop_table("product_versions")
