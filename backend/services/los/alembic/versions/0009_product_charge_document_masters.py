"""Extend product catalog and add versioned charge/document masters."""
from datetime import date, datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0009_product_charge_document_masters"
down_revision = "0008_application_branch_reference"
branch_labels = None
depends_on = None


# Values transcribed from the attached Loan Products workbook. Unknown policy
# values stay NULL and pending approval instead of being guessed.
PRODUCTS = [
    ("HOUSING", "STANDARD", "Housing Loan", "SECURED", 15, 18.5, 1.25, 1.54, 500000, 7500000, None, None, None, None, "FLEXIBLE", "EMI"),
    ("LAP_MORTGAGE", "STANDARD", "Loan Against Property / Mortgage", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "EMI"),
    ("GOLD_LOAN", "STANDARD", "Gold Loan", "SECURED", 18, 36, 1.5, 3, 10000, 500000, None, None, None, None, "UNTIL_GOLD_REDEMPTION", "BULLET"),
    ("CAR_LOAN", "STANDARD", "Car Loan (four-wheeler)", "VEHICLE", 9.5, 15, .79, 1.25, 100000, 2500000, 12, 84, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("TWO_WHEELER_LOAN", "STANDARD", "Two-Wheeler Loan", "VEHICLE", 16, 22, 1.33, 1.83, 30000, 250000, 12, 48, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("THREE_WHEELER_LOAN", "STANDARD", "Three-Wheeler Loan", "VEHICLE", 17, 23, 1.42, 1.92, 50000, 350000, 12, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("COMMERCIAL_VEHICLE_LOAN", "STANDARD", "Commercial Vehicle Loan", "VEHICLE", 13.5, 19, 1.12, 1.58, 200000, 5000000, 12, 84, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("PERSONAL_EMPLOYEE", "STANDARD", "Personal / Employee Loan", "UNSECURED", 20, 36, 1.67, 3, 10000, 500000, 6, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("CONSUMER_DURABLE_LOAN", "STANDARD", "Consumer Durable Loan", "UNSECURED", 0, 24, 0, 2, 5000, 500000, 3, 36, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("EDUCATION_LOAN", "STANDARD", "Education Loan", "UNSECURED", 11.5, 14, .96, 1.17, 50000, 3000000, None, 15, "YEARS", "YEARS", "UP_TO", "EMI"),
    ("BNPL", "STANDARD", "Buy Now, Pay Later (BNPL)", "REVOLVING", 0, 30, 0, 2.5, 500, 60000, 15, 12, "DAYS", "MONTHS", "DRAWDOWN_TERM", "BNPL"),
    ("SME_BUSINESS", "STANDARD", "SME / Business Loan", "UNSECURED", 18, 36, 1.5, 3, 50000, 500000, 6, 24, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
]

LAP_VARIANTS = [
    ("LAP_MORTGAGE", "NORMAL", "LAP Normal", "EMI"),
    ("LAP_MORTGAGE", "SECURED_BULLET", "LAP Secured", "BULLET"),
]

CHARGES = [
    ("PROCESSING_FEE", "Processing fee", "PERCENT", 2, True, False, "DISBURSAL", False, None, {}, "2% of sanctioned loan amount plus GST"),
    ("LOGIN_LEGAL_INSPECTION", "Legal and inspection charges", "FLAT", 2000, True, True, "LOGIN", False, 2000, {}, "Up to ₹2,000 per loan, GST inclusive and non-refundable"),
    ("DOCUMENT_CHARGE", "Document charges", "FLAT", 2000, True, True, "DISBURSAL", False, 2000, {}, "Up to ₹2,000 per loan, GST inclusive"),
    ("DOCUMENT_HANDLING", "Document-handling charges", "FLAT", 500, True, True, "DISBURSAL", False, 500, {}, "₹500 per loan, GST inclusive"),
    ("DISHONOUR", "Cheque / ECS / NACH dishonour", "PER_EVENT", 500, True, False, "EVENT", False, 500, {"event": "PAYMENT_DISHONOUR"}, "₹500 per return plus GST"),
    ("RECOVERY_VISIT", "Collection pickup / recovery visit", "PER_EVENT", 100, True, True, "EVENT", False, 100, {}, "₹100 per visit, GST inclusive"),
    ("CASH_CONVENIENCE", "Cash convenience", "PER_EVENT", 100, True, True, "EVENT", False, 100, {}, "₹100 per cash transaction, GST inclusive"),
    ("PENAL_CHARGE", "Penal charge on amount in default", "PERCENT_PER_MONTH", 3, True, False, "EVENT", False, None, {"basis": "AMOUNT_IN_DEFAULT", "not_capitalized": True}, "3% per month for period of default plus GST; penal charge, not penal interest; not capitalised"),
    ("MOD_REGISTRATION_ACTUALS", "MOD / charge-registration expenses", "ACTUALS", None, True, False, "DISBURSAL", False, None, {}, "At actuals plus GST"),
    ("ENCUMBRANCE_CERTIFICATE", "Encumbrance certificate", "ACTUALS", None, True, False, "DISBURSAL", False, None, {}, "At actuals plus GST"),
    ("STAMP_DUTY_REGISTRATION", "Stamp duty / registration", "ACTUALS", None, True, False, "DISBURSAL", False, None, {}, "At actuals plus GST"),
    ("INSURANCE_PREMIUM", "Insurance premium (if opted)", "ACTUALS", None, True, False, "DISBURSAL", False, None, {"optional": True}, "At actuals plus GST, if opted"),
    ("PAYMENT_INSTRUMENT", "Demand draft / payment instrument", "ACTUALS", None, True, False, "EVENT", False, None, {}, "At actuals plus GST"),
    ("LEGAL_RECOVERY_COSTS", "Legal / collection / recovery / arbitration costs", "ACTUALS", None, True, False, "EVENT", False, None, {}, "At actuals plus GST"),
    ("PRECLOSURE", "Pre-closure / pre-payment", "PERCENT", 1, True, False, "CLOSURE", False, None, {"within_months_from_disbursal": 12, "exempt_if": {"rate_type": "FLOATING", "applicant_type": "INDIVIDUAL", "loan_purpose": "NON_BUSINESS"}}, "1% of outstanding amount within 12 months plus GST; no charge for floating-rate individual non-business loans"),
    ("GST_RATE", "GST rate", "PERCENT", 18, False, False, "DISBURSAL", False, None, {"tax_master": True}, "Initial GST percentage pending approval"),
]

DOCUMENTS = [
    ("AADHAAR", "Aadhaar / identity proof", "BORROWER", True, False),
    ("PAN", "PAN", "BORROWER", True, False),
    ("ADDRESS_PROOF", "Address proof", "BORROWER", True, False),
    ("PHOTOGRAPH", "Photograph", "BORROWER", True, False),
    ("SALARY_SLIPS", "Salary slips", "BORROWER", True, False),
    ("ITR", "Income tax returns", "BORROWER", False, False),
    ("BANK_STATEMENT", "Bank statements", "BORROWER", True, False),
    ("PROPERTY_TITLE", "Property title / chain documents", "PROPERTY", True, False),
    ("UTILITY_OR_TAX_PROOF", "Latest utility bill / property tax receipt", "PROPERTY", True, False),
    ("GOLD_PLEDGE_INVENTORY", "Gold ornaments pledge inventory / valuation", "COLLATERAL", True, False),
    ("VEHICLE_QUOTATION", "Vehicle quotation / proforma invoice", "VEHICLE", True, False),
    ("DRIVING_LICENCE", "Driving licence", "BORROWER", True, False),
    ("VEHICLE_PERMIT_ROUTE", "Vehicle permit / fitness / route documents", "VEHICLE", False, False),
    ("VEHICLE_VALUATION", "Used vehicle valuation", "VEHICLE", False, False),
    ("EMPLOYMENT_ID", "Employment / ID proof", "BORROWER", True, False),
    ("NACH_BANK_PROOF", "Bank account proof for NACH / auto-debit", "BORROWER", True, False),
    ("PRODUCT_INVOICE", "Product invoice / quotation", "ASSET", True, False),
    ("ADMISSION_LETTER", "Admission / offer letter", "STUDENT", True, False),
    ("FEE_SCHEDULE", "Fee schedule", "STUDENT", True, False),
    ("ACADEMIC_RECORDS", "Academic records / marksheets / certificates", "STUDENT", True, False),
    ("BUSINESS_REGISTRATION", "Business registration / GST returns", "BUSINESS", True, False),
    ("FINANCIAL_STATEMENTS", "Financial statements / ITR", "BUSINESS", True, False),
    ("VEHICLE_INSURANCE", "Vehicle insurance evidence", "VEHICLE", False, True),
    ("BNPL_CONSENT", "BNPL customer consent / KFS acknowledgement", "BORROWER", True, True),
    ("E_NACH_MANDATE", "eNACH mandate / auto-debit authorization", "BORROWER", True, True),
]

PRODUCT_DOCS = {
    "HOUSING": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "ITR", "BANK_STATEMENT", "PROPERTY_TITLE", "UTILITY_OR_TAX_PROOF"],
    "LAP_MORTGAGE": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "ITR", "BANK_STATEMENT", "PROPERTY_TITLE", "UTILITY_OR_TAX_PROOF"],
    "GOLD_LOAN": ["AADHAAR", "PAN", "PHOTOGRAPH", "GOLD_PLEDGE_INVENTORY"],
    "CAR_LOAN": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "BANK_STATEMENT", "VEHICLE_QUOTATION", "DRIVING_LICENCE", "VEHICLE_INSURANCE"],
    "TWO_WHEELER_LOAN": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "BANK_STATEMENT", "VEHICLE_QUOTATION", "DRIVING_LICENCE"],
    "THREE_WHEELER_LOAN": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "BANK_STATEMENT", "VEHICLE_QUOTATION", "DRIVING_LICENCE", "VEHICLE_PERMIT_ROUTE"],
    "COMMERCIAL_VEHICLE_LOAN": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "BUSINESS_REGISTRATION", "BANK_STATEMENT", "SALARY_SLIPS", "VEHICLE_QUOTATION", "VEHICLE_VALUATION", "DRIVING_LICENCE", "VEHICLE_PERMIT_ROUTE"],
    "PERSONAL_EMPLOYEE": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "BANK_STATEMENT", "EMPLOYMENT_ID"],
    "CONSUMER_DURABLE_LOAN": ["AADHAAR", "PAN", "PHOTOGRAPH", "NACH_BANK_PROOF", "PRODUCT_INVOICE"],
    "EDUCATION_LOAN": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "ADMISSION_LETTER", "FEE_SCHEDULE", "ACADEMIC_RECORDS", "BANK_STATEMENT"],
    "BNPL": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "SALARY_SLIPS", "BANK_STATEMENT", "BNPL_CONSENT", "E_NACH_MANDATE"],
    "SME_BUSINESS": ["AADHAAR", "PAN", "ADDRESS_PROOF", "PHOTOGRAPH", "BUSINESS_REGISTRATION", "BANK_STATEMENT", "FINANCIAL_STATEMENTS", "ITR"],
}

POLICY_KEYS = {
    "foir_max_pct": (None, "Maximum FOIR percent"),
    "bureau_min_score": (None, "Minimum bureau score"),
    "age_min_at_application_years": (None, "Minimum age at application"),
    "age_max_at_application_years": (None, "Maximum age at application"),
    "age_max_at_maturity_years": (None, "Maximum age at maturity"),
    "ltv_max_pct": (None, "Maximum LTV percent"),
    "tat_pre_ops_hours": (24, "Pre-Ops target TAT hours"),
    "tat_credit_hours": (48, "Credit target TAT hours"),
    "tat_sanction_hours": (24, "Sanction target TAT hours"),
    "tat_rtd_hours": (24, "RTD target TAT hours"),
    "tat_disbursement_hours": (4, "Disbursement target TAT hours"),
}


def upgrade():
    op.add_column("product_versions", sa.Column("product_name", sa.String(120)))
    op.add_column("product_versions", sa.Column("category", sa.String(24)))
    op.add_column("product_versions", sa.Column("rate_min_pa", sa.Numeric(7, 3)))
    op.add_column("product_versions", sa.Column("rate_max_pa", sa.Numeric(7, 3)))
    op.add_column("product_versions", sa.Column("interest_min_per_100_month", sa.Numeric(8, 4)))
    op.add_column("product_versions", sa.Column("interest_max_per_100_month", sa.Numeric(8, 4)))
    op.add_column("product_versions", sa.Column("amount_min", sa.Numeric(18, 2)))
    op.add_column("product_versions", sa.Column("amount_max", sa.Numeric(18, 2)))
    op.add_column("product_versions", sa.Column("tenure_min", sa.Integer()))
    op.add_column("product_versions", sa.Column("tenure_max", sa.Integer()))
    op.add_column("product_versions", sa.Column("tenure_unit", sa.String(16)))
    op.add_column("product_versions", sa.Column("tenure_min_unit", sa.String(16)))
    op.add_column("product_versions", sa.Column("tenure_max_unit", sa.String(16)))
    op.add_column("product_versions", sa.Column("tenure_type", sa.String(32)))
    op.add_column("product_versions", sa.Column("repayment_type", sa.String(24)))
    op.add_column("product_versions", sa.Column("approval_status", sa.String(32), nullable=False, server_default="DRAFT_PENDING_APPROVAL"))
    op.add_column("product_versions", sa.Column("effective_from", sa.Date()))
    op.add_column("product_versions", sa.Column("effective_to", sa.Date()))
    op.add_column("product_versions", sa.Column("created_by", sa.BigInteger()))
    op.add_column("product_versions", sa.Column("approved_by", sa.BigInteger()))
    op.add_column("product_versions", sa.Column("approved_at", sa.DateTime()))
    op.add_column("product_versions", sa.Column("decision_reason", sa.String(500)))
    op.add_column("product_versions", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_index("ix_product_versions_approval", "product_versions", ["approval_status", "is_active"])

    op.create_table(
        "charge_versions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("charge_code", sa.String(48), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("calc_type", sa.String(24), nullable=False),
        sa.Column("value", sa.Numeric(18, 4)), sa.Column("gst_applicable", sa.Boolean(), nullable=False),
        sa.Column("gst_inclusive", sa.Boolean(), nullable=False), sa.Column("payable_stage", sa.String(16), nullable=False),
        sa.Column("refundable", sa.Boolean(), nullable=False), sa.Column("max_cap", sa.Numeric(18, 2)),
        sa.Column("rules", sa.JSON(), nullable=False), sa.Column("description", sa.String(500)),
        sa.Column("status", sa.String(32), nullable=False), sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()), sa.Column("change_reason", sa.String(500)),
        sa.Column("created_by", sa.BigInteger()), sa.Column("approved_by", sa.BigInteger()),
        sa.Column("approved_at", sa.DateTime()), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("charge_code", "version", name="uq_charge_version"),
        sa.CheckConstraint("calc_type IN ('PERCENT','FLAT','ACTUALS','PER_EVENT','PERCENT_PER_MONTH')", name="ck_charge_calc_type"),
        sa.CheckConstraint("payable_stage IN ('LOGIN','DISBURSAL','EVENT','CLOSURE')", name="ck_charge_payable_stage"),
        sa.CheckConstraint("value IS NULL OR value >= 0", name="ck_charge_value_nonnegative"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_charge_dates"),
    )
    op.create_index("ix_charge_code_status", "charge_versions", ["charge_code", "status", "effective_from"])
    op.create_table(
        "product_charge_mappings",
        sa.Column("product_version_id", sa.BigInteger(), sa.ForeignKey("product_versions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("charge_version_id", sa.BigInteger(), sa.ForeignKey("charge_versions.id"), primary_key=True),
        sa.Column("is_applicable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "document_checklist_versions",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("document_type", sa.String(48), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(180), nullable=False), sa.Column("mandatory", sa.Boolean(), nullable=False),
        sa.Column("applicant_type", sa.String(24), nullable=False), sa.Column("allowed_formats", sa.JSON(), nullable=False),
        sa.Column("max_size_mb", sa.Numeric(6, 2), nullable=False), sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(32), nullable=False), sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()), sa.Column("change_reason", sa.String(500)),
        sa.Column("created_by", sa.BigInteger()), sa.Column("approved_by", sa.BigInteger()),
        sa.Column("approved_at", sa.DateTime()), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("document_type", "version", name="uq_document_checklist_version"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_document_checklist_dates"),
    )
    op.create_index("ix_document_type_status", "document_checklist_versions", ["document_type", "status", "effective_from"])
    op.create_table(
        "product_document_mappings",
        sa.Column("product_version_id", sa.BigInteger(), sa.ForeignKey("product_versions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("document_version_id", sa.BigInteger(), sa.ForeignKey("document_checklist_versions.id"), primary_key=True),
        sa.Column("needs_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    bind = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    today = date.today()
    products = sa.table("product_versions", *[
        sa.column(name, type_) for name, type_ in (
            ("id", sa.BigInteger()), ("product_code", sa.String(40)), ("sub_product_code", sa.String(40)),
            ("version", sa.Integer()), ("configuration", sa.JSON()), ("published_at", sa.DateTime()),
            ("product_name", sa.String(120)), ("category", sa.String(24)), ("rate_min_pa", sa.Numeric()),
            ("rate_max_pa", sa.Numeric()), ("interest_min_per_100_month", sa.Numeric()),
            ("interest_max_per_100_month", sa.Numeric()), ("amount_min", sa.Numeric()), ("amount_max", sa.Numeric()),
            ("tenure_min", sa.Integer()), ("tenure_max", sa.Integer()), ("tenure_unit", sa.String(16)),
            ("tenure_min_unit", sa.String(16)), ("tenure_max_unit", sa.String(16)), ("tenure_type", sa.String(32)),
            ("repayment_type", sa.String(24)), ("approval_status", sa.String(32)), ("effective_from", sa.Date()),
            ("is_active", sa.Boolean()),
        )
    ])
    seed_by_key = {(p[0], p[1]): p for p in PRODUCTS}
    for row in bind.execute(sa.select(products.c.id, products.c.product_code, products.c.sub_product_code,
            products.c.configuration, products.c.published_at)).mappings():
        source = seed_by_key.get((row["product_code"], row["sub_product_code"]))
        if source is None and row["product_code"] == "LAP_MORTGAGE":
            source = seed_by_key[("LAP_MORTGAGE", "STANDARD")]
        if source is None:
            continue
        _, _, name, category, rate_min, rate_max, per_min, per_max, amount_min, amount_max, tenure_min, tenure_max, min_unit, max_unit, tenure_type, repayment = source
        config = dict(row["configuration"] or {})
        config.update({"product_name": name, "category": category, "rate_min_pa": rate_min, "rate_max_pa": rate_max,
            "interest_min_per_100_month": per_min, "interest_max_per_100_month": per_max,
            "amount_min": amount_min, "amount_max": amount_max, "tenure_min": tenure_min, "tenure_max": tenure_max,
            "tenure_min_unit": min_unit, "tenure_max_unit": max_unit, "tenure_type": tenure_type, "repayment_type": repayment,
            "min_rate_pa": rate_min, "max_rate_pa": rate_max, "min_amount": amount_min, "max_amount": amount_max,
            "min_tenure_months": tenure_min if min_unit == "MONTHS" else None,
            "max_tenure_months": tenure_max if max_unit == "MONTHS" else None,
            "required_documents": [doc.lower() for doc in PRODUCT_DOCS.get(row["product_code"], [])],
            "charges_policy_keys": [],
            "policy_limits_pending": True, "workflow_requirements_pending_business_approval": True})
        bind.execute(products.update().where(products.c.id == row["id"]).values(
            product_name=name, category=category, rate_min_pa=rate_min, rate_max_pa=rate_max,
            interest_min_per_100_month=per_min, interest_max_per_100_month=per_max,
            amount_min=amount_min, amount_max=amount_max, tenure_min=tenure_min, tenure_max=tenure_max,
            tenure_unit=(min_unit if min_unit == max_unit else "MIXED"), tenure_min_unit=min_unit,
            tenure_max_unit=max_unit, tenure_type=tenure_type, repayment_type=repayment,
            approval_status="DRAFT_PENDING_APPROVAL", published_at=None,
            effective_from=today, configuration=config))

    for product_code, sub_code, name, repayment in LAP_VARIANTS:
        row = bind.execute(sa.select(products).where(products.c.product_code == product_code,
            products.c.sub_product_code == sub_code, products.c.version == 1)).mappings().one_or_none()
        if row:
            continue
        base = seed_by_key[(product_code, "STANDARD")]
        _, _, _, category, rate_min, rate_max, per_min, per_max, amount_min, amount_max, tenure_min, tenure_max, min_unit, max_unit, tenure_type, _ = base
        config = {"product_name": name, "category": category, "rate_min_pa": rate_min, "rate_max_pa": rate_max,
            "interest_min_per_100_month": per_min, "interest_max_per_100_month": per_max,
            "min_amount": amount_min, "max_amount": amount_max, "min_tenure_months": 12,
            "max_tenure_months": 120, "min_rate_pa": rate_min, "max_rate_pa": rate_max,
            "required_documents": [doc.lower() for doc in PRODUCT_DOCS[product_code]], "charges_policy_keys": [],
            "policy_limits_pending": True, "workflow_requirements_pending_business_approval": True,
            "required_sections": [], "required_documents": [], "charges_policy_keys": [], "fields": []}
        bind.execute(products.insert().values(product_code=product_code, sub_product_code=sub_code, version=1,
            configuration=config, published_at=None, product_name=name, category=category,
            rate_min_pa=rate_min, rate_max_pa=rate_max, interest_min_per_100_month=per_min,
            interest_max_per_100_month=per_max, amount_min=amount_min, amount_max=amount_max,
            tenure_min=12, tenure_max=120, tenure_unit="MONTHS", tenure_min_unit="MONTHS", tenure_max_unit="MONTHS",
            tenure_type="FIXED_RANGE", repayment_type=repayment, approval_status="DRAFT_PENDING_APPROVAL",
            effective_from=today, is_active=True))

    charge_table = sa.table("charge_versions", *[
        sa.column(n, t) for n, t in (("id", sa.BigInteger()), ("charge_code", sa.String(48)), ("version", sa.Integer()),
        ("name", sa.String(160)), ("calc_type", sa.String(24)), ("value", sa.Numeric()), ("gst_applicable", sa.Boolean()),
        ("gst_inclusive", sa.Boolean()), ("payable_stage", sa.String(16)), ("refundable", sa.Boolean()),
        ("max_cap", sa.Numeric()), ("rules", sa.JSON()), ("description", sa.String(500)), ("status", sa.String(32)),
        ("effective_from", sa.Date()), ("effective_to", sa.Date()), ("change_reason", sa.String(500)),
        ("created_by", sa.BigInteger()), ("approved_by", sa.BigInteger()), ("approved_at", sa.DateTime()), ("created_at", sa.DateTime()))
    ])
    for code, name, calc, value, gst, inclusive, stage, refundable, cap, rules, description in CHARGES:
        bind.execute(charge_table.insert().values(charge_code=code, version=1, name=name, calc_type=calc,
            value=value, gst_applicable=gst, gst_inclusive=inclusive, payable_stage=stage,
            refundable=refundable, max_cap=cap, rules=rules, description=description,
            status="DRAFT_PENDING_APPROVAL", effective_from=today, effective_to=None,
            change_reason="Seeded from Schedule Charges; pending maker-checker approval",
            created_by=None, approved_by=None, approved_at=None, created_at=now))

    document_table = sa.table("document_checklist_versions", *[
        sa.column(n, t) for n, t in (("id", sa.BigInteger()), ("document_type", sa.String(48)), ("version", sa.Integer()),
        ("name", sa.String(180)), ("mandatory", sa.Boolean()), ("applicant_type", sa.String(24)),
        ("allowed_formats", sa.JSON()), ("max_size_mb", sa.Numeric()), ("needs_review", sa.Boolean()),
        ("status", sa.String(32)), ("effective_from", sa.Date()), ("effective_to", sa.Date()),
        ("change_reason", sa.String(500)), ("created_by", sa.BigInteger()), ("approved_by", sa.BigInteger()),
        ("approved_at", sa.DateTime()), ("created_at", sa.DateTime()))
    ])
    document_ids = {}
    for doc_type, name, applicant, mandatory, review in DOCUMENTS:
        bind.execute(document_table.insert().values(document_type=doc_type, version=1, name=name,
            mandatory=mandatory, applicant_type=applicant, allowed_formats=["pdf", "jpg", "jpeg", "png"],
            max_size_mb=10, needs_review=review, status="DRAFT_PENDING_APPROVAL", effective_from=today,
            effective_to=None, change_reason="Seeded from Documents sheet; pending maker-checker approval",
            created_by=None, approved_by=None, approved_at=None, created_at=now))
        document_ids[doc_type] = bind.execute(sa.select(document_table.c.id).where(
            document_table.c.document_type == doc_type, document_table.c.version == 1
        )).scalar_one()

    product_map_table = sa.table("product_charge_mappings", sa.column("product_version_id", sa.BigInteger()),
        sa.column("charge_version_id", sa.BigInteger()), sa.column("is_applicable", sa.Boolean()), sa.column("created_at", sa.DateTime()))
    document_map_table = sa.table("product_document_mappings", sa.column("product_version_id", sa.BigInteger()),
        sa.column("document_version_id", sa.BigInteger()), sa.column("needs_review", sa.Boolean()), sa.column("created_at", sa.DateTime()))
    charge_ids = {row["charge_code"]: row["id"] for row in bind.execute(sa.select(charge_table.c.id, charge_table.c.charge_code)).mappings()}
    property_products = {"HOUSING", "LAP_MORTGAGE"}
    for product in bind.execute(sa.select(products.c.id, products.c.product_code, products.c.sub_product_code)).mappings():
        is_official = product["product_code"] in PRODUCT_DOCS
        codes = [code for code, *_ in CHARGES if code != "GST_RATE"]
        if product["product_code"] not in property_products:
            codes = [code for code in codes if code not in {"MOD_REGISTRATION_ACTUALS", "ENCUMBRANCE_CERTIFICATE", "STAMP_DUTY_REGISTRATION"}]
        for code in codes:
            bind.execute(product_map_table.insert().values(product_version_id=product["id"],
                charge_version_id=charge_ids[code], is_applicable=True, created_at=now))
        if is_official:
            for doc_type in PRODUCT_DOCS[product["product_code"]]:
                bind.execute(document_map_table.insert().values(product_version_id=product["id"],
                    document_version_id=document_ids[doc_type], needs_review=product["product_code"] in {"CAR_LOAN", "BNPL"}, created_at=now))

    # Retain original policy versions for audit, but move charges out of policy.
    policy = sa.table("policy_master", sa.column("product_code", sa.String(40)),
        sa.column("policy_key", sa.String(80)), sa.column("status", sa.String(32)))
    charge_policy_keys = ("login_fee", "processing_fee", "documentation_charge", "document_handling_charge",
        "dishonour_charge", "penal_interest_per_month_pct", "preclosure_charge", "at_actuals_charges")
    bind.execute(policy.update().where(policy.c.product_code == "PERSONAL_EMPLOYEE",
        policy.c.policy_key.in_(charge_policy_keys)).values(status="SUPERSEDED"))

    policy_table = sa.table("policy_master", *[
        sa.column(n, t) for n, t in (("product_code", sa.String(40)), ("policy_key", sa.String(80)),
        ("version", sa.Integer()), ("policy_value", sa.JSON()), ("description", sa.String(255)),
        ("status", sa.String(32)), ("effective_from", sa.Date()), ("effective_to", sa.Date()),
        ("change_reason", sa.String(500)), ("created_by", sa.BigInteger()), ("approved_by", sa.BigInteger()),
        ("created_at", sa.DateTime()), ("approved_at", sa.DateTime()))
    ])
    all_codes = [item[0] for item in PRODUCTS]
    for product_code in ["GLOBAL_DEFAULT", *all_codes]:
        for key, (default_value, description) in POLICY_KEYS.items():
            exists = bind.execute(sa.select(policy_table.c.version).where(policy_table.c.product_code == product_code,
                policy_table.c.policy_key == key)).first()
            if exists:
                continue
            bind.execute(policy_table.insert().values(product_code=product_code, policy_key=key, version=1,
                policy_value=default_value, description=description, status="DRAFT_PENDING_APPROVAL",
                effective_from=today, effective_to=None, change_reason="Initial product policy baseline pending approval",
                created_by=None, approved_by=None, created_at=now, approved_at=None))


def downgrade():
    # Removes the new masters and their mappings; export seeded/admin data before
    # downgrading an environment that has begun using these masters.
    op.drop_table("product_document_mappings")
    op.drop_index("ix_document_type_status", table_name="document_checklist_versions")
    op.drop_table("document_checklist_versions")
    op.drop_table("product_charge_mappings")
    op.drop_index("ix_charge_code_status", table_name="charge_versions")
    op.drop_table("charge_versions")
    op.drop_index("ix_product_versions_approval", table_name="product_versions")
    for name in ("is_active", "decision_reason", "approved_at", "approved_by", "created_by", "effective_to", "effective_from",
                 "approval_status", "repayment_type", "tenure_type", "tenure_max_unit", "tenure_min_unit", "tenure_unit",
                 "tenure_max", "tenure_min", "amount_max", "amount_min", "interest_max_per_100_month",
                 "interest_min_per_100_month", "rate_max_pa", "rate_min_pa", "category", "product_name"):
        op.drop_column("product_versions", name)
