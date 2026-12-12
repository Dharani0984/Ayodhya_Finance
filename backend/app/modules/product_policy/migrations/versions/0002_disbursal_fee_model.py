"""Archive login-fee policy and normalize legal/disbursal charges."""
import json
import sqlalchemy as sa
from alembic import op
from datetime import datetime, timezone

revision = "pp_0002_disbursal_fee_model"
down_revision = "pp_0001_policy_engine"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    policies = sa.Table("product_policy_policies", sa.MetaData(), autoload_with=bind)
    if not inspector.has_table("product_policy_policies_archive"):
        op.create_table("product_policy_policies_archive",
            sa.Column("id", sa.BigInteger(), primary_key=True),
            sa.Column("product_code", sa.String(40), nullable=False),
            sa.Column("policy_key", sa.String(80), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("policy_value", sa.JSON(), nullable=False),
            sa.Column("description", sa.String(255)),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("effective_from", sa.Date(), nullable=False),
            sa.Column("effective_to", sa.Date()),
            sa.Column("created_by", sa.BigInteger()),
            sa.Column("approved_by", sa.BigInteger()),
            sa.Column("approved_at", sa.DateTime()))
    archive = sa.Table("product_policy_policies_archive", sa.MetaData(), autoload_with=bind)
    old_policies = bind.execute(sa.select(policies).where(policies.c.policy_key == "login_fee")).mappings().all()
    for row in old_policies:
        exists = bind.execute(sa.select(archive.c.id).where(archive.c.id == row["id"])).first()
        if not exists:
            bind.execute(archive.insert().values(**dict(row)))
    if old_policies:
        bind.execute(policies.update().where(policies.c.policy_key == "login_fee").values(status="ARCHIVED"))

    charges = sa.Table("product_policy_charges", sa.MetaData(), autoload_with=bind)
    if "payable_stage" in charges.c:
        if not inspector.has_table("legacy_fee_records_archive"):
            op.create_table("legacy_fee_records_archive",
                sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
                sa.Column("source_table", sa.String(80), nullable=False),
                sa.Column("source_id", sa.String(80), nullable=False),
                sa.Column("payload", sa.Text(), nullable=False),
                sa.Column("archived_at", sa.DateTime(), nullable=False),
                sa.UniqueConstraint("source_table", "source_id", name="uq_legacy_fee_archive_source"))
        archive = sa.Table("legacy_fee_records_archive", sa.MetaData(), autoload_with=bind)
        for row in bind.execute(sa.select(charges).where(charges.c.charge_code == "LOGIN_LEGAL_INSPECTION")).mappings():
            exists = bind.execute(sa.select(archive.c.id).where(archive.c.source_table == "product_policy_charges",
                archive.c.source_id == str(row["id"]))).first()
            if not exists:
                bind.execute(archive.insert().values(source_table="product_policy_charges", source_id=str(row["id"]),
                    payload=json.dumps(dict(row), default=str, sort_keys=True),
                    archived_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        with op.batch_alter_table("product_policy_charges") as batch:
            batch.alter_column("payable_stage", existing_type=sa.String(16),
                               type_=sa.String(32), existing_nullable=False)
        bind.execute(charges.update().where(charges.c.payable_stage.in_(["LOGIN", "DISBURSAL"])).values(
            payable_stage="DISBURSAL_DEDUCTION"))
        bind.execute(charges.update().where(charges.c.charge_code == "LOGIN_LEGAL_INSPECTION").values(
            charge_code="LEGAL_INSPECTION", name="Legal & inspection charges", calc_type="FLAT", value=2000,
            gst_applicable=True, gst_inclusive=True, payable_stage="DISBURSAL_DEDUCTION",
            refundable=False, max_cap=2000,
            rules={"optional": True, "unmapped_until_business_confirmation": True}))
        if inspector.has_table("product_policy_charge_mappings"):
            mappings = sa.Table("product_policy_charge_mappings", sa.MetaData(), autoload_with=bind)
            products = sa.Table("product_policy_products", sa.MetaData(), autoload_with=bind)
            personal_ids = sa.select(products.c.id).where(products.c.product_code.in_(["PERSONAL", "PERSONAL_EMPLOYEE", "PERSONAL_LOAN"]))
            legal_ids = sa.select(charges.c.id).where(charges.c.charge_code == "LEGAL_INSPECTION")
            bind.execute(mappings.update().where(mappings.c.product_version_id.in_(personal_ids),
                mappings.c.charge_version_id.in_(legal_ids)).values(is_applicable=False))


def downgrade():
    # Leave archived policy rows and charge history intact.
    pass
