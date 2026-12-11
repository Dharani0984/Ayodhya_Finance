"""Backfill missing draft product values from the reviewed Loan Products sheet.

Only null values on pending drafts are populated. Approved rows and any non-null
terms entered by a business user remain unchanged; products stay pending review.
"""
from datetime import date

import sqlalchemy as sa
from alembic import op


revision = "0025_product_seed"
down_revision = "0024_application_legacy_case_link"
branch_labels = None
depends_on = None

# Values transcribed from the Loan Products workbook. None means the source did
# not define a bound (for example, Gold Loan redemption or Housing flexible).
CATALOG = {
    ("HOUSING", "STANDARD"): ("Housing Loan", "SECURED", 15, 18.5, 1.25, 1.54, 500000, 7500000, None, None, None, None, "FLEXIBLE", "EMI"),
    ("LAP_MORTGAGE", "STANDARD"): ("Loan Against Property / Mortgage", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "EMI"),
    ("LAP_MORTGAGE", "NORMAL"): ("LAP Normal", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "EMI"),
    ("LAP_MORTGAGE", "SECURED_BULLET"): ("LAP Secured", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "BULLET"),
    ("GOLD_LOAN", "STANDARD"): ("Gold Loan", "SECURED", 18, 36, 1.5, 3, 10000, 500000, None, None, None, None, "UNTIL_GOLD_REDEMPTION", "BULLET"),
    ("CAR_LOAN", "STANDARD"): ("Car Loan (four-wheeler)", "VEHICLE", 9.5, 15, .79, 1.25, 100000, 2500000, 12, 84, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("TWO_WHEELER_LOAN", "STANDARD"): ("Two-Wheeler Loan", "VEHICLE", 16, 22, 1.33, 1.83, 30000, 250000, 12, 48, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("THREE_WHEELER_LOAN", "STANDARD"): ("Three-Wheeler Loan", "VEHICLE", 17, 23, 1.42, 1.92, 50000, 350000, 12, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("COMMERCIAL_VEHICLE_LOAN", "STANDARD"): ("Commercial Vehicle Loan", "VEHICLE", 13.5, 19, 1.12, 1.58, 200000, 5000000, 12, 84, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("PERSONAL_EMPLOYEE", "STANDARD"): ("Personal / Employee Loan", "UNSECURED", 20, 36, 1.67, 3, 10000, 500000, 6, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("CONSUMER_DURABLE_LOAN", "STANDARD"): ("Consumer Durable Loan", "UNSECURED", 0, 24, 0, 2, 5000, 500000, 3, 36, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("EDUCATION_LOAN", "STANDARD"): ("Education Loan", "UNSECURED", 11.5, 14, .96, 1.17, 50000, 3000000, None, 15, "YEARS", "YEARS", "UP_TO", "EMI"),
    ("BNPL", "STANDARD"): ("Buy Now, Pay Later (BNPL)", "REVOLVING", 0, 30, 0, 2.5, 500, 60000, 15, 12, "DAYS", "MONTHS", "DRAWDOWN_TERM", "BNPL"),
    ("SME_BUSINESS", "STANDARD"): ("SME / Business Loan", "UNSECURED", 18, 36, 1.5, 3, 50000, 500000, 6, 24, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    # These codes appear in the earlier dashboard catalog. The aliases map to
    # the corresponding rows in the uploaded Loan Products workbook.
    ("LAP", "STANDARD"): ("Loan Against Property", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "EMI"),
    ("LAP", "BALANCE_TRANSFER"): ("Loan Against Property · Balance Transfer", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "EMI"),
    ("BUSINESS_LOAN", "STANDARD"): ("Business Loan", "UNSECURED", 18, 36, 1.5, 3, 50000, 500000, 6, 24, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("PERSONAL_LOAN", "STANDARD"): ("Personal Loan", "UNSECURED", 20, 36, 1.67, 3, 10000, 500000, 6, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
}


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    rows = bind.execute(sa.select(products).where(
        products.c.approval_status == "DRAFT_PENDING_APPROVAL",
        products.c.published_at.is_(None),
        products.c.is_active.is_(True),
    )).mappings().all()
    fields = (
        "product_name", "category", "rate_min_pa", "rate_max_pa",
        "interest_min_per_100_month", "interest_max_per_100_month", "amount_min",
        "amount_max", "tenure_min", "tenure_max", "tenure_min_unit",
        "tenure_max_unit", "tenure_type", "repayment_type",
    )
    for row in rows:
        seeded = CATALOG.get((row["product_code"], row["sub_product_code"]))
        if seeded is None:
            continue
        values = dict(zip(fields, seeded))
        changes = {key: value for key, value in values.items() if row[key] is None and value is not None}
        if row["tenure_unit"] is None:
            if seeded[10] == seeded[11]:
                changes["tenure_unit"] = seeded[10]
            elif seeded[10] or seeded[11]:
                changes["tenure_unit"] = "MIXED"
        if row["effective_from"] is None:
            changes["effective_from"] = date.today()
        if row["decision_reason"] is None:
            changes["decision_reason"] = "Seeded from Loan Products source sheet; business validation and checker approval required"
        config = dict(row["configuration"] or {})
        for key, value in zip(fields, seeded):
            if value is not None:
                config.setdefault(key, value)
        config.setdefault("policy_limits_pending", True)
        config.setdefault("workflow_requirements_pending_business_approval", True)
        if config != (row["configuration"] or {}):
            changes["configuration"] = config
        if changes:
            bind.execute(products.update().where(products.c.id == row["id"]).values(**changes))


def downgrade():
    # Preserve seeded draft values so previously created drafts remain usable.
    pass
