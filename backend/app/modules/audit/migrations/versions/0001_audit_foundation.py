"""Create append-only audit and approval records; safely copy legacy access audit."""
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy import MetaData, Table, create_engine, inspect, select

revision = "audit_0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def _copy_legacy_access_rows(bind):
    identity_url = os.getenv("IDENTITY_DATABASE_URL")
    if not identity_url:
        return
    source_engine = create_engine(identity_url, pool_pre_ping=True)
    try:
        if not inspect(source_engine).has_table("identity_access_audit"):
            return
        legacy = Table("identity_access_audit", MetaData(), autoload_with=source_engine)
        destination = Table("audit_events", MetaData(), autoload_with=bind)
        with source_engine.connect() as source:
            rows = source.execute(select(legacy)).mappings().all()
        for row in rows:
            event_id = str(uuid5(NAMESPACE_URL, f"ayodhya:identity-access-audit:{row['id']}"))
            if bind.execute(select(destination.c.id).where(destination.c.event_id == event_id)).first():
                continue
            occurred = row["created_at"] or datetime.now(timezone.utc).replace(tzinfo=None)
            bind.execute(destination.insert().values(
                event_id=event_id, actor_id=row["actor_id"], actor_name=f"Employee {row['actor_id']}",
                actor_role=f"ROLE_ID:{row['role_id']}", branch_id=row["branch_id"], occurred_at=occurred,
                module="identity_org", entity="employee_access", entity_id=str(row["employee_id"]),
                action=str(row["action"]).upper(), old_value=None,
                new_value={"employee_id": row["employee_id"], "role_id": row["role_id"]},
                ip_address=None, request_id=f"legacy-identity-access-audit-{row['id']}", reason=None,
            ))
        source_count = len(rows)
        event_ids = [str(uuid5(NAMESPACE_URL, f"ayodhya:identity-access-audit:{row['id']}")) for row in rows]
        copied_count = bind.execute(select(sa.func.count()).select_from(destination).where(
            destination.c.event_id.in_(event_ids)
        )).scalar_one() if event_ids else 0
        if copied_count != source_count:
            raise RuntimeError(f"Legacy access audit copy verification failed: source={source_count}, copied={copied_count}")
    finally:
        source_engine.dispose()


def upgrade():
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("event_id", sa.String(36), nullable=False, unique=True),
        sa.Column("actor_id", sa.BigInteger()), sa.Column("actor_name", sa.String(160), nullable=False),
        sa.Column("actor_role", sa.String(80), nullable=False), sa.Column("branch_id", sa.BigInteger()),
        sa.Column("occurred_at", sa.DateTime(), nullable=False), sa.Column("module", sa.String(80), nullable=False),
        sa.Column("entity", sa.String(120), nullable=False), sa.Column("entity_id", sa.String(100)),
        sa.Column("action", sa.String(40), nullable=False), sa.Column("old_value", sa.JSON()),
        sa.Column("new_value", sa.JSON()), sa.Column("ip_address", sa.String(64)),
        sa.Column("request_id", sa.String(100)), sa.Column("reason", sa.String(1000)),
    )
    op.create_index("ix_audit_event_actor_time", "audit_events", ["actor_id", "occurred_at"])
    op.create_index("ix_audit_event_module_entity", "audit_events", ["module", "entity", "entity_id"])
    op.create_index("ix_audit_event_action_time", "audit_events", ["action", "occurred_at"])
    op.create_table(
        "audit_pending_changes",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("request_id", sa.String(36), nullable=False, unique=True),
        sa.Column("module", sa.String(80), nullable=False), sa.Column("entity", sa.String(120), nullable=False),
        sa.Column("entity_id", sa.String(100)), sa.Column("operation", sa.String(40), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("maker_name", sa.String(160)),
        sa.Column("maker_role", sa.String(80), nullable=False), sa.Column("branch_id", sa.BigInteger()),
        sa.Column("old_value", sa.JSON()), sa.Column("new_value", sa.JSON()),
        sa.Column("request_data", sa.JSON(), nullable=False), sa.Column("approval_url", sa.String(300)),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("checker_id", sa.BigInteger()), sa.Column("checker_role", sa.String(80)),
        sa.Column("reason", sa.String(1000)), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime()),
    )
    op.create_index("ix_audit_pending_status_time", "audit_pending_changes", ["status", "created_at"])
    op.create_index("ix_audit_pending_maker", "audit_pending_changes", ["maker_id", "status"])
    bind = op.get_bind()
    _copy_legacy_access_rows(bind)
    if bind.dialect.name == "sqlite":
        op.execute("CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit_events are append-only'); END")
        op.execute("CREATE TRIGGER audit_events_no_delete BEFORE DELETE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit_events are append-only'); END")
    elif bind.dialect.name == "mysql":
        op.execute("CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit_events are append-only'")
        op.execute("CREATE TRIGGER audit_events_no_delete BEFORE DELETE ON audit_events FOR EACH ROW SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit_events are append-only'")


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS audit_events_no_update")
        op.execute("DROP TRIGGER IF EXISTS audit_events_no_delete")
    elif bind.dialect.name == "mysql":
        op.execute("DROP TRIGGER IF EXISTS audit_events_no_update")
        op.execute("DROP TRIGGER IF EXISTS audit_events_no_delete")
    op.drop_table("audit_pending_changes")
    op.drop_index("ix_audit_event_action_time", table_name="audit_events")
    op.drop_index("ix_audit_event_module_entity", table_name="audit_events")
    op.drop_index("ix_audit_event_actor_time", table_name="audit_events")
    op.drop_table("audit_events")
