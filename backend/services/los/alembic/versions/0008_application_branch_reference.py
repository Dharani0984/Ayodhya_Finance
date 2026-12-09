"""Enforce local branch references for LOS applications."""
import sqlalchemy as sa
from alembic import op

revision = "0008_application_branch_reference"
down_revision = "0007_personal_employee_policy"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "branch_references",
        sa.Column("branch_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("branch_code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
    )
    references = sa.table("branch_references", sa.column("branch_id", sa.BigInteger()),
        sa.column("branch_code", sa.String()), sa.column("name", sa.String()), sa.column("status", sa.String()))
    applications = sa.table("application_details", sa.column("branch_id", sa.BigInteger()))
    existing = set(op.get_bind().execute(sa.select(applications.c.branch_id).distinct()).scalars())
    for branch_id in sorted(existing):
        op.get_bind().execute(references.insert().values(branch_id=branch_id,
            branch_code=f"LEGACY-{branch_id}", name=f"Branch {branch_id}", status="active"))
    with op.batch_alter_table("application_details") as batch:
        batch.create_foreign_key("fk_application_details_branch", "branch_references", ["branch_id"], ["branch_id"])


def downgrade():
    with op.batch_alter_table("application_details") as batch:
        batch.drop_constraint("fk_application_details_branch", type_="foreignkey")
    op.drop_table("branch_references")
