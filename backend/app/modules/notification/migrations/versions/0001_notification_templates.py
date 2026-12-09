"""Create versioned, maker-checker notification templates."""
from alembic import op
import sqlalchemy as sa

revision = "notification_0001_templates"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notification_templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("template_code", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False),
        sa.Column("event_name", sa.String(120), nullable=False),
        sa.Column("language", sa.String(16), nullable=False),
        sa.Column("variables", sa.JSON(), nullable=False),
        sa.Column("subject", sa.String(200)),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("approval_status", sa.String(32), nullable=False, server_default="DRAFT_PENDING_APPROVAL"),
        sa.Column("maker_id", sa.Integer(), nullable=False),
        sa.Column("checker_id", sa.Integer()),
        sa.Column("checker_remarks", sa.String(1000)),
        sa.Column("effective_from", sa.Date()),
        sa.Column("effective_to", sa.Date()),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="ACTIVE"),
        sa.Column("deleted_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("template_code", "version", name="uq_notification_template_version"),
    )
    op.create_index("ix_notification_template_search", "notification_templates", ["template_code", "channel", "event_name"])
    op.create_table(
        "notification_audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.String(36), nullable=False, unique=True),
        sa.Column("template_id", sa.Integer()), sa.Column("action", sa.String(24), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=False), sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("event_id", sa.String(100), nullable=False, unique=True),
        sa.Column("event_name", sa.String(120), nullable=False), sa.Column("recipient", sa.String(254), nullable=False),
        sa.Column("channel", sa.String(16), nullable=False), sa.Column("language", sa.String(16), nullable=False),
        sa.Column("template_id", sa.Integer()), sa.Column("rendered_content", sa.Text()),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("received_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("notification_audit_events")
    op.drop_table("notification_deliveries")
    op.drop_table("notification_templates")
