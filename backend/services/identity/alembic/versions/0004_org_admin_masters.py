"""Extend existing org masters with role permissions and employee/branch lifecycle."""
from datetime import date, datetime, timezone
import sqlalchemy as sa
from alembic import op

revision = "0004_org_admin_masters"
down_revision = "0003_org_policy_roles"
branch_labels = None
depends_on = None

ROLE_NAMES = {
    "SM": "Sales Manager", "BM": "Branch Manager", "OPS": "Operations",
    "CREDIT": "Credit", "QC": "Quality Control", "ACCOUNTS": "Accounts",
    "COLLECTIONS": "Collections", "LEGAL": "Legal", "ADMIN": "Admin",
}
ORG_PERMISSIONS = (
    "org.branch.read", "org.branch.manage", "org.employee.read", "org.employee.manage",
    "org.role.read", "org.role.manage", "org.bulk.manage",
)


def upgrade():
    bind = op.get_bind()
    op.add_column("branches", sa.Column("region", sa.String(100)))
    op.add_column("branches", sa.Column("cluster", sa.String(100)))
    op.add_column("branches", sa.Column("effective_from", sa.Date(), nullable=True))
    op.add_column("branches", sa.Column("effective_to", sa.Date()))
    op.add_column("branches", sa.Column("deleted_at", sa.DateTime()))
    op.add_column("users", sa.Column("joining_date", sa.Date()))
    op.add_column("users", sa.Column("exit_date", sa.Date()))
    op.add_column("users", sa.Column("reporting_to_user_id", sa.BigInteger()))
    op.create_index("ix_users_reporting_to", "users", ["reporting_to_user_id"])
    op.create_index("ix_users_exit_date_status", "users", ["status", "exit_date"])

    # Preserve legacy branch assignments before enforcing referential integrity.
    assignments = sa.table("user_branch_roles", sa.column("branch_id", sa.BigInteger()))
    branches = sa.table("branches", sa.column("id", sa.BigInteger()), sa.column("branch_code", sa.String()),
                        sa.column("name", sa.String()), sa.column("status", sa.String()),
                        sa.column("created_at", sa.DateTime()), sa.column("updated_at", sa.DateTime()),
                        sa.column("effective_from", sa.Date()))
    existing_ids = set(bind.execute(sa.select(branches.c.id)).scalars())
    legacy_ids = set(bind.execute(sa.select(assignments.c.branch_id).distinct()).scalars())
    audit = sa.table("access_audit", sa.column("branch_id", sa.BigInteger()))
    legacy_ids.update(bind.execute(sa.select(audit.c.branch_id).distinct()).scalars())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for branch_id in sorted(legacy_ids - existing_ids):
        bind.execute(branches.insert().values(id=branch_id, branch_code=f"LEGACY-{branch_id}",
            name=f"Branch {branch_id}", status="active", created_at=now, updated_at=now,
            effective_from=date.today()))
    bind.execute(branches.update().where(branches.c.effective_from.is_(None)).values(effective_from=date.today()))

    with op.batch_alter_table("user_branch_roles") as batch:
        batch.create_foreign_key("fk_user_branch_roles_branch", "branches", ["branch_id"], ["id"])
    with op.batch_alter_table("access_audit") as batch:
        batch.create_foreign_key("fk_access_audit_branch", "branches", ["branch_id"], ["id"])
    with op.batch_alter_table("users") as batch:
        batch.create_foreign_key("fk_users_reporting_to", "users", ["reporting_to_user_id"], ["id"])

    op.add_column("roles", sa.Column("display_name", sa.String(100)))
    op.add_column("roles", sa.Column("description", sa.String(255)))
    op.add_column("roles", sa.Column("status", sa.String(24), nullable=False, server_default="active"))
    role_table = sa.table("roles", sa.column("id", sa.BigInteger()), sa.column("code", sa.String(48)),
                          sa.column("display_name", sa.String(100)), sa.column("status", sa.String(24)))
    for row in bind.execute(sa.select(role_table.c.id, role_table.c.code)).mappings():
        bind.execute(role_table.update().where(role_table.c.id == row["id"]).values(
            display_name=ROLE_NAMES.get(row["code"], row["code"].replace("_", " ").title()), status="active"))
    for code, name in ROLE_NAMES.items():
        role_id = bind.execute(sa.select(role_table.c.id).where(role_table.c.code == code)).scalar_one_or_none()
        if role_id is None:
            bind.execute(role_table.insert().values(code=code, display_name=name, status="active"))

    op.create_table(
        "role_permission",
        sa.Column("role_id", sa.BigInteger(), sa.ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("permission_code", sa.String(100), primary_key=True),
        sa.Column("is_allowed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "org_bulk_imports",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("batch_id", sa.String(36), nullable=False, unique=True),
        sa.Column("entity_type", sa.String(24), nullable=False),
        sa.Column("rows_payload", sa.JSON(), nullable=False),
        sa.Column("row_errors", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("committed_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("committed_at", sa.DateTime()),
    )
    op.create_index("ix_org_bulk_import_entity_status", "org_bulk_imports", ["entity_type", "status"])

    roles = sa.table("roles", sa.column("id", sa.BigInteger()), sa.column("code", sa.String(48)))
    permissions = sa.table("role_permission", sa.column("role_id", sa.BigInteger()),
        sa.column("permission_code", sa.String(100)), sa.column("is_allowed", sa.Boolean()),
        sa.column("updated_at", sa.DateTime()))
    privileged = set(bind.execute(sa.select(roles.c.id).where(roles.c.code.in_(("SUPER_ADMIN", "ADMIN")))).scalars())
    for role_id in privileged:
        for permission_code in ORG_PERMISSIONS:
            bind.execute(permissions.insert().values(role_id=role_id, permission_code=permission_code,
                is_allowed=True, updated_at=now))
    for row in bind.execute(sa.select(roles.c.id, roles.c.code)).mappings():
        if row["id"] in privileged:
            continue
        bind.execute(permissions.insert().values(role_id=row["id"], permission_code="org.branch.read",
            is_allowed=True, updated_at=now))


def downgrade():
    op.drop_index("ix_org_bulk_import_entity_status", table_name="org_bulk_imports")
    op.drop_table("org_bulk_imports")
    op.drop_table("role_permission")
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("fk_users_reporting_to", type_="foreignkey")
    with op.batch_alter_table("access_audit") as batch:
        batch.drop_constraint("fk_access_audit_branch", type_="foreignkey")
    with op.batch_alter_table("user_branch_roles") as batch:
        batch.drop_constraint("fk_user_branch_roles_branch", type_="foreignkey")
    op.drop_index("ix_users_exit_date_status", table_name="users")
    op.drop_index("ix_users_reporting_to", table_name="users")
    op.drop_column("users", "reporting_to_user_id")
    op.drop_column("users", "exit_date")
    op.drop_column("users", "joining_date")
    op.drop_column("roles", "status")
    op.drop_column("roles", "description")
    op.drop_column("roles", "display_name")
    op.drop_column("branches", "deleted_at")
    op.drop_column("branches", "effective_to")
    op.drop_column("branches", "effective_from")
    op.drop_column("branches", "cluster")
    op.drop_column("branches", "region")
