"""Correct automatic charge defaults on untouched, pending workbook seed rows.

The original seed attached every schedule charge to each product. Keep only the
standard origination charges selected by the workbook seed; makers can add
optional/event/actuals charges deliberately. Previously approved or user-edited
product versions are not changed.
"""
import sqlalchemy as sa
from alembic import op


revision = "0026_excel_catalog_cleanup"
down_revision = "0025_product_value_seed"
branch_labels = None
depends_on = None

CORE_CHARGES = {
    "PROCESSING_FEE",
    "LOGIN_LEGAL_INSPECTION",
    "DOCUMENT_CHARGE",
    "DOCUMENT_HANDLING",
}


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    mappings = sa.Table("product_charge_mappings", sa.MetaData(), autoload_with=bind)
    charges = sa.Table("charge_versions", sa.MetaData(), autoload_with=bind)

    # Only touch unedited seed drafts. Approved products and drafts created or
    # revised by an employee retain their deliberate product-charge choices.
    seeded_drafts = sa.select(products.c.id).where(
        products.c.created_by.is_(None),
        products.c.approval_status == "DRAFT_PENDING_APPROVAL",
        products.c.published_at.is_(None),
        products.c.is_active.is_(True),
    )
    optional_charge_ids = sa.select(charges.c.id).where(charges.c.charge_code.not_in(CORE_CHARGES))
    bind.execute(mappings.update().where(
        mappings.c.product_version_id.in_(seeded_drafts),
        mappings.c.charge_version_id.in_(optional_charge_ids),
    ).values(is_applicable=False))


def downgrade():
    # Do not reactivate optional charges implicitly during rollback.
    pass
