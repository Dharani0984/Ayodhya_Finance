"""Add durable Pre-Ops KYC, screening, and query timing state."""
import sqlalchemy as sa
from alembic import op

revision = "0033_preops_workspaces"
down_revision = "0032_backfill_employment_income_section"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "preops_case_state",
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), primary_key=True),
        sa.Column("kyc_consent", sa.JSON(), nullable=False),
        sa.Column("kyc_results", sa.JSON(), nullable=False),
        sa.Column("screening", sa.JSON(), nullable=False),
        sa.Column("completed_steps", sa.JSON(), nullable=False),
        sa.Column("updated_by", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.add_column("application_queries", sa.Column("linked_field", sa.String(120)))
    op.add_column("application_queries", sa.Column("linked_document_id", sa.BigInteger()))
    op.add_column("application_queries", sa.Column("reason_code", sa.String(64)))
    op.add_column("application_queries", sa.Column("due_at", sa.DateTime()))
    op.add_column("application_queries", sa.Column("tat_paused_at", sa.DateTime()))
    op.add_column("application_queries", sa.Column("tat_pause_seconds", sa.BigInteger(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("application_queries", "tat_pause_seconds")
    op.drop_column("application_queries", "tat_paused_at")
    op.drop_column("application_queries", "due_at")
    op.drop_column("application_queries", "linked_document_id")
    op.drop_column("application_queries", "reason_code")
    op.drop_column("application_queries", "linked_field")
    op.drop_table("preops_case_state")
