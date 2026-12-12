"""Create adapter-owned provider log, MOCK controls and hashed negative list."""
from alembic import op
import sqlalchemy as sa

revision = "0001_preops_adapter"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "integration_adapter_api_call_log",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("provider", sa.String(48), nullable=False),
        sa.Column("operation", sa.String(64), nullable=False),
        sa.Column("mode", sa.String(12), nullable=False),
        sa.Column("request_masked", sa.JSON(), nullable=False),
        sa.Column("response_masked", sa.JSON()),
        sa.Column("error", sa.String(500)),
        sa.Column("elapsed_ms", sa.Integer(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_adapter_api_calls_provider_time", "integration_adapter_api_call_log", ["provider", "occurred_at"])
    op.create_table(
        "integration_adapter_mock_controls",
        sa.Column("provider", sa.String(48), primary_key=True),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("updated_by", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "integration_adapter_negative_list",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
        sa.Column("match_type", sa.String(24), nullable=False),
        sa.Column("value_hash", sa.String(64), nullable=False),
        sa.Column("value_masked", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="ACTIVE"),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_adapter_negative_list_hash", "integration_adapter_negative_list", ["match_type", "value_hash", "status"])


def downgrade():
    op.drop_table("integration_adapter_negative_list")
    op.drop_table("integration_adapter_mock_controls")
    op.drop_index("ix_adapter_api_calls_provider_time", table_name="integration_adapter_api_call_log")
    op.drop_table("integration_adapter_api_call_log")
