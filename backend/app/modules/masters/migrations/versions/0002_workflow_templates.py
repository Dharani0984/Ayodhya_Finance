"""Add versionable templates for LOS workflow conditions."""
from alembic import op
import sqlalchemy as sa

revision = "masters_0002_workflow_templates"
down_revision = "masters_0001_reference_masters"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "masters_workflow_templates",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("template_type", sa.String(40), nullable=False),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("product_code", sa.String(40)),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("description", sa.String(1000), nullable=False),
        sa.Column("condition_type", sa.String(24), nullable=False),
        sa.Column("owner_role", sa.String(48), nullable=False),
        sa.Column("due_stage", sa.String(48), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="ACTIVE"),
        sa.Column("deleted_at", sa.DateTime()),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_by", sa.BigInteger()), sa.Column("updated_by", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("template_type", "code", "product_code", name="uq_masters_workflow_template"),
    )
    op.create_index("ix_masters_workflow_template_type", "masters_workflow_templates",
                    ["template_type", "product_code", "status"])


def downgrade():
    # Keep configured templates to preserve audit/history references.
    pass
