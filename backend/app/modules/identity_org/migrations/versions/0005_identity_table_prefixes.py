"""Apply the identity_org table prefix without discarding existing records."""
from alembic import op

revision = "0005_identity_table_prefixes"
down_revision = "0004_org_admin_masters"
branch_labels = None
depends_on = None


TABLES = (
    "users", "roles", "branches", "user_branch_roles", "role_permission",
    "access_audit", "org_bulk_imports",
)


def upgrade():
    for name in TABLES:
        op.rename_table(name, f"identity_{name}")


def downgrade():
    for name in reversed(TABLES):
        op.rename_table(f"identity_{name}", name)
