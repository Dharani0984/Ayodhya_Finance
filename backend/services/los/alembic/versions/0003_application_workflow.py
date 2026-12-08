"""Persist LOS application sections, document evidence and internal queries."""

import sqlalchemy as sa
from alembic import op

revision = "0003_application_workflow"
down_revision = "0002_stage_history"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "application_sections",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("section_code", sa.String(48), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("completion_status", sa.String(24), nullable=False, server_default="DRAFT"),
        sa.Column("updated_by", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("application_id", "section_code", name="uq_application_section"),
    )
    op.create_index("ix_application_sections_app", "application_sections", ["application_id"])

    op.create_table(
        "application_documents",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("stage", sa.String(48), nullable=False),
        sa.Column("sub_stage", sa.String(64), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("file_name", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("review_status", sa.String(24), nullable=False, server_default="PENDING"),
        sa.Column("uploaded_by", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(), nullable=False),
        sa.Column("reviewed_by", sa.BigInteger()),
        sa.Column("reviewed_at", sa.DateTime()),
        sa.Column("review_remarks", sa.String(500)),
        sa.CheckConstraint("size_bytes > 0", name="ck_application_document_size"),
    )
    op.create_index("ix_application_documents_app", "application_documents", ["application_id", "stage", "category"])

    op.create_table(
        "application_queries",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("application_id", sa.BigInteger(), sa.ForeignKey("application_details.id"), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("query_text", sa.String(2000), nullable=False),
        sa.Column("raised_by", sa.BigInteger(), nullable=False),
        sa.Column("assigned_role", sa.String(48), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="OPEN"),
        sa.Column("response_text", sa.String(2000)),
        sa.Column("responded_by", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_application_queries_app", "application_queries", ["application_id", "status"])


def downgrade():
    op.drop_table("application_queries")
    op.drop_table("application_documents")
    op.drop_table("application_sections")
