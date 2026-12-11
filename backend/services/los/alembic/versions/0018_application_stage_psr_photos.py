"""Add private geo-tagged PSR photo metadata."""
from alembic import op
import sqlalchemy as sa

revision = "0018_application_stage_psr_photos"
down_revision = "0017_personal_employee_application_config"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "application_stage_psr_photos",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.BigInteger(), sa.ForeignKey("application_stage_cases.id"), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("captured_at", sa.DateTime(), nullable=False),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_application_stage_psr_case", "application_stage_psr_photos", ["case_id", "uploaded_at"])


def downgrade():
    # Retain field visit evidence.
    pass
