"""Link Application-stage records to the canonical LOS case tables."""

import sqlalchemy as sa
from alembic import op

revision = "0024_application_legacy_case_link"
down_revision = "0023_salary_account_flag_requirement"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("application_stage_cases")}
    if "legacy_application_id" not in columns:
        op.add_column(
            "application_stage_cases",
            sa.Column("legacy_application_id", sa.BigInteger(), nullable=True),
        )

    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("application_stage_cases")}
    if "ix_application_stage_legacy_application" not in indexes:
        op.create_index(
            "ix_application_stage_legacy_application",
            "application_stage_cases",
            ["legacy_application_id"],
        )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("application_stage_cases")}
    if "ix_application_stage_legacy_application" in indexes:
        op.drop_index("ix_application_stage_legacy_application", table_name="application_stage_cases")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("application_stage_cases")}
    if "legacy_application_id" in columns:
        op.drop_column("application_stage_cases", "legacy_application_id")
