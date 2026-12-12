"""Retire login-fee collection and normalize charge deductions safely."""
import json
import sqlalchemy as sa
from alembic import op
from datetime import datetime, timezone

revision = "0028_disbursal_fee_model"
down_revision = "0027_personal_employee_credit_workflow"
branch_labels = None
depends_on = None


def _prune_login_fee(value):
    if isinstance(value, list):
        return [cleaned for item in value if not (isinstance(item, str) and item.strip().lower() in {"login_fee", "login_fee_received", "login fee"})
                for cleaned in [_prune_login_fee(item)] if cleaned is not None]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if str(key).lower() in {"login_fee", "login_fee_received", "login_fee_receipts"}:
                continue
            cleaned = _prune_login_fee(item)
            if cleaned is not None:
                result[key] = cleaned
        return result
    if isinstance(value, str) and value.strip().lower() in {"login_fee", "login_fee_received", "login fee"}:
        return None
    return value


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("application_stage_login_fees") and not inspector.has_table("application_stage_login_fees_archive"):
        op.rename_table("application_stage_login_fees", "application_stage_login_fees_archive")

    if inspector.has_table("policy_master"):
        policy_master = sa.Table("policy_master", sa.MetaData(), autoload_with=bind)
        bind.execute(policy_master.update().where(policy_master.c.policy_key == "login_fee").values(status="ARCHIVED"))

    if inspector.has_table("workflow_master"):
        master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
        for row in bind.execute(sa.select(master.c.id, master.c.configuration)).mappings():
            config = _prune_login_fee(row["configuration"] or {})
            bind.execute(master.update().where(master.c.id == row["id"]).values(configuration=config))

    if inspector.has_table("charge_versions"):
        charges = sa.Table("charge_versions", sa.MetaData(), autoload_with=bind)
        if not inspector.has_table("legacy_fee_records_archive"):
            op.create_table("legacy_fee_records_archive",
                sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True, autoincrement=True),
                sa.Column("source_table", sa.String(80), nullable=False),
                sa.Column("source_id", sa.String(80), nullable=False),
                sa.Column("payload", sa.Text(), nullable=False),
                sa.Column("archived_at", sa.DateTime(), nullable=False),
                sa.UniqueConstraint("source_table", "source_id", name="uq_legacy_fee_archive_source"))
            inspector = sa.inspect(bind)
        archive = sa.Table("legacy_fee_records_archive", sa.MetaData(), autoload_with=bind)
        for row in bind.execute(sa.select(charges).where(charges.c.charge_code == "LOGIN_LEGAL_INSPECTION")).mappings():
            exists = bind.execute(sa.select(archive.c.id).where(archive.c.source_table == "charge_versions",
                archive.c.source_id == str(row["id"]))).first()
            if not exists:
                payload = json.dumps(dict(row), default=str, sort_keys=True)
                bind.execute(archive.insert().values(source_table="charge_versions", source_id=str(row["id"]),
                    payload=payload, archived_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        has_stage_check = "ck_charge_payable_stage" in {item.get("name") for item in inspector.get_check_constraints("charge_versions")}
        with op.batch_alter_table("charge_versions") as batch:
            if has_stage_check:
                batch.drop_constraint("ck_charge_payable_stage", type_="check")
            batch.alter_column("payable_stage", existing_type=sa.String(16), type_=sa.String(32), existing_nullable=False)
        # Convert legacy values before adding the stricter CHECK constraint.
        # MySQL validates existing rows while adding a CHECK, so the old LOGIN
        # and DISBURSAL values must already be migrated at that point.
        bind.execute(charges.update().where(charges.c.payable_stage.in_(["LOGIN", "DISBURSAL"])).values(
            payable_stage="DISBURSAL_DEDUCTION"))
        with op.batch_alter_table("charge_versions") as batch:
            batch.create_check_constraint("ck_charge_payable_stage",
                "payable_stage IN ('DISBURSAL_DEDUCTION','EVENT','CLOSURE')")
        bind.execute(charges.update().where(charges.c.charge_code == "LOGIN_LEGAL_INSPECTION").values(
            charge_code="LEGAL_INSPECTION", name="Legal & inspection charges", calc_type="FLAT", value=2000,
            gst_applicable=True, gst_inclusive=True, payable_stage="DISBURSAL_DEDUCTION",
            refundable=False, max_cap=2000,
            rules={"optional": True, "unmapped_until_business_confirmation": True},
            description="Up to ₹2,000 GST-inclusive; non-refundable"))
        if inspector.has_table("product_charge_mappings") and inspector.has_table("product_versions"):
            mappings = sa.Table("product_charge_mappings", sa.MetaData(), autoload_with=bind)
            products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
            personal_ids = sa.select(products.c.id).where(products.c.product_code.in_(["PERSONAL", "PERSONAL_EMPLOYEE", "PERSONAL_LOAN"]))
            legal_ids = sa.select(charges.c.id).where(charges.c.charge_code == "LEGAL_INSPECTION")
            bind.execute(mappings.update().where(mappings.c.product_version_id.in_(personal_ids),
                mappings.c.charge_version_id.in_(legal_ids)).values(is_applicable=False))


def downgrade():
    # Fee collection records are retained in the archive and never moved back
    # into the active flow by an automatic downgrade.
    pass
