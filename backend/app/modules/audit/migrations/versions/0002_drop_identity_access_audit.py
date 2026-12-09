"""Drop the legacy identity copy only after its rows are verified in audit DB."""
from uuid import NAMESPACE_URL, uuid5
import os

import sqlalchemy as sa
from alembic import op
from sqlalchemy import MetaData, Table, create_engine, inspect, select

revision = "audit_0002_drop_identity_audit"
down_revision = "audit_0001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    identity_url = os.getenv("IDENTITY_DATABASE_URL")
    if not identity_url:
        raise RuntimeError("IDENTITY_DATABASE_URL is required to verify and retire the legacy audit table")
    source_engine = create_engine(identity_url, pool_pre_ping=True)
    try:
        if not inspect(source_engine).has_table("identity_access_audit"):
            return
        legacy = Table("identity_access_audit", MetaData(), autoload_with=source_engine)
        with source_engine.connect() as source:
            rows = source.execute(select(legacy.c.id)).scalars().all()
        ids = [str(uuid5(NAMESPACE_URL, f"ayodhya:identity-access-audit:{row_id}")) for row_id in rows]
        destination = Table("audit_events", MetaData(), autoload_with=op.get_bind())
        copied = op.get_bind().execute(select(sa.func.count()).select_from(destination).where(
            destination.c.event_id.in_(ids)
        )).scalar_one() if ids else 0
        if copied != len(rows):
            raise RuntimeError(f"Refusing to drop legacy audit table: source={len(rows)}, verified destination={copied}")
        with source_engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE identity_access_audit")
    finally:
        source_engine.dispose()


def downgrade():
    # Historical access rows are intentionally not recreated in Identity.
    pass
