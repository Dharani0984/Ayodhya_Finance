"""Link Application-stage records to the canonical LOS case tables."""

import sqlalchemy as sa
from alembic import op

revision = "0024_application_legacy_case_link"
down_revision = "0023_salary_account_flag_requirement"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "application_stage_cases",
        sa.Column("legacy_application_id", sa.BigInteger(), nullable=True),
    )
    op.create_index(
        "ix_application_stage_legacy_application",
        "application_stage_cases",
        ["legacy_application_id"],
    )


def downgrade():
    op.drop_index("ix_application_stage_legacy_application", table_name="application_stage_cases")
    op.drop_column("application_stage_cases", "legacy_application_id")
