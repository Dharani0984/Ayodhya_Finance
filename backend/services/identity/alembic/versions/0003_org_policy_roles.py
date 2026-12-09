"""Add branch master, employee display name and policy maker/checker roles."""

import sqlalchemy as sa
from alembic import op


revision = "0003_org_policy_roles"
down_revision = "0002_access_audit"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "branches",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("branch_code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.add_column("users", sa.Column("full_name", sa.String(160), nullable=True))
    roles = sa.table("roles", sa.column("code", sa.String(48)))
    bind = op.get_bind()
    existing = set(bind.execute(sa.select(roles.c.code)).scalars())
    additions = [{"code": code} for code in ("POLICY_MAKER", "POLICY_APPROVER") if code not in existing]
    if additions:
        op.bulk_insert(roles, additions)


def downgrade():
    roles = sa.table("roles", sa.column("code", sa.String(48)))
    op.get_bind().execute(roles.delete().where(roles.c.code.in_(("POLICY_MAKER", "POLICY_APPROVER"))))
    op.drop_column("users", "full_name")
    op.drop_table("branches")
