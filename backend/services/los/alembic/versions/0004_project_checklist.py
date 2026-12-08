"""Create the persistent project delivery checklist."""

import sqlalchemy as sa
from alembic import op


revision = "0004_project_checklist"
down_revision = "0003_application_workflow"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "project_checklist",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("checklist_key", sa.String(64), nullable=False, unique=True),
        sa.Column("area", sa.String(48), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("definition_of_done", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PENDING"),
        sa.Column("is_blocking", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("owner", sa.String(120)),
        sa.Column("notes", sa.Text()),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.BigInteger()),
        sa.Column("updated_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING', 'IN_PROGRESS', 'COMPLETED', 'BLOCKED')",
            name="ck_project_checklist_status",
        ),
    )
    op.create_index("ix_project_checklist_area_order", "project_checklist", ["area", "sort_order"])


def downgrade():
    op.drop_index("ix_project_checklist_area_order", table_name="project_checklist")
    op.drop_table("project_checklist")
