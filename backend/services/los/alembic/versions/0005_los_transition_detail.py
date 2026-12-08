"""Retain status and sub-stage values in LOS transition history."""

import sqlalchemy as sa
from alembic import op


revision = "0005_los_transition_detail"
down_revision = "0004_project_checklist"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("stage_history", sa.Column("from_sub_stage", sa.String(64), nullable=True))
    op.add_column("stage_history", sa.Column("to_sub_stage", sa.String(64), nullable=True))
    op.add_column("stage_history", sa.Column("from_status", sa.String(32), nullable=True))
    op.add_column("stage_history", sa.Column("to_status", sa.String(32), nullable=True))


def downgrade():
    op.drop_column("stage_history", "to_status")
    op.drop_column("stage_history", "from_status")
    op.drop_column("stage_history", "to_sub_stage")
    op.drop_column("stage_history", "from_sub_stage")
