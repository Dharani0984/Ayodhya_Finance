"""Enforce local branch references for LOS applications."""
import sqlalchemy as sa
from alembic import op

revision = "0008_app_branch_ref"
down_revision = "0007_personal_employee_policy"
branch_labels = None
depends_on = None


def _has_branch_foreign_key(bind):
    return any(
        fk.get("referred_table") == "branch_references"
        and fk.get("constrained_columns") == ["branch_id"]
        and fk.get("referred_columns") == ["branch_id"]
        for fk in sa.inspect(bind).get_foreign_keys("application_details")
    )


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("branch_references"):
        op.create_table(
            "branch_references",
            sa.Column("branch_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
            sa.Column("branch_code", sa.String(32), nullable=False, unique=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        )

    references = sa.table(
        "branch_references",
        sa.column("branch_id", sa.BigInteger()),
        sa.column("branch_code", sa.String()),
        sa.column("name", sa.String()),
        sa.column("status", sa.String()),
    )
    applications = sa.table("application_details", sa.column("branch_id", sa.BigInteger()))
    app_branch_ids = {
        branch_id
        for branch_id in bind.execute(
            sa.select(applications.c.branch_id).distinct()
        ).scalars()
        if branch_id is not None
    }
    reference_branch_ids = set(
        bind.execute(sa.select(references.c.branch_id)).scalars()
    )
    for branch_id in sorted(app_branch_ids - reference_branch_ids):
        bind.execute(
            references.insert().values(
                branch_id=branch_id,
                branch_code=f"LEGACY-{branch_id}",
                name=f"Branch {branch_id}",
                status="active",
            )
        )

    if not _has_branch_foreign_key(bind):
        with op.batch_alter_table("application_details") as batch:
            batch.create_foreign_key(
                "fk_application_details_branch",
                "branch_references",
                ["branch_id"],
                ["branch_id"],
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("application_details") and _has_branch_foreign_key(bind):
        with op.batch_alter_table("application_details") as batch:
            batch.drop_constraint("fk_application_details_branch", type_="foreignkey")
    if sa.inspect(bind).has_table("branch_references"):
        op.drop_table("branch_references")
