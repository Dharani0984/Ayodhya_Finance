"""Add atomic receipt numbering for Application-stage collections."""
from alembic import op
import sqlalchemy as sa

revision = "0016_application_receipt_counter"
down_revision = "0015_application_stage"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "application_stage_receipt_counters",
        sa.Column("branch_id", sa.BigInteger(), primary_key=True),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("last_value", sa.BigInteger(), nullable=False, server_default="0"),
    )


def downgrade():
    # Preserve receipt sequence history.
    pass
