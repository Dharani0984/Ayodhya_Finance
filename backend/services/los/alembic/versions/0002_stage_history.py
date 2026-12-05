"""Record stage transitions and the elapsed time in the previous stage."""

import sqlalchemy as sa
from alembic import op

revision = "0002_stage_history"
down_revision = "0001_los_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stage_history",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("actor_id", sa.BigInteger(), nullable=False),
        sa.Column("from_stage", sa.String(48), nullable=False),
        sa.Column("to_stage", sa.String(48), nullable=False),
        sa.Column("remarks", sa.String(500), nullable=False),
        sa.Column("elapsed_seconds", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_stage_history_application", "stage_history", ["application_id", "id"])


def downgrade():
    op.drop_table("stage_history")
