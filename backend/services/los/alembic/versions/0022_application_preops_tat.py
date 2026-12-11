"""Persist the policy and calendar-derived Pre-Ops due time."""
from alembic import op
import sqlalchemy as sa

revision = "0022_application_preops_tat"
down_revision = "0021_application_case_tabs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("application_stage_cases", sa.Column("pre_ops_due_at", sa.DateTime(), nullable=True))
    op.add_column("application_stage_cases", sa.Column("pre_ops_tat_hours", sa.Numeric(9, 2), nullable=True))
    op.add_column("application_stage_cases", sa.Column("pre_ops_tat_policy_key", sa.String(80), nullable=True))


def downgrade():
    # Leave captured workflow SLA evidence in place.
    pass
