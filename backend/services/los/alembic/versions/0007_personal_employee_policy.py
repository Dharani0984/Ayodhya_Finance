"""Seed draft Personal Employee product and versioned policy values."""

from datetime import date, datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0007_personal_employee_policy"
down_revision = "0006_workflow_menu_master"
branch_labels = None
depends_on = None


POLICY_SEEDS = [
    ("foir_max_pct", 50, "Maximum FOIR percent"),
    ("bureau_min_score", 700, "Minimum bureau score"),
    ("age_min_at_application_years", 21, "Minimum age at application"),
    ("age_max_at_application_years", 58, "Maximum age at application"),
    ("age_max_at_maturity_years", 60, "Maximum age at loan maturity"),
    ("employment_allowed_types", ["SALARIED"], "Allowed employment types"),
    ("employment_min_current_job_months", 6, "Minimum months in current employment"),
    ("login_fee", {"amount": 2000, "currency": "INR", "purpose": ["LEGAL", "INSPECTION"], "gst_included": True, "refundable": False}, "Login fee policy"),
    ("processing_fee", {"rate_pct": 2, "gst_applicable": True}, "Processing fee policy"),
    ("documentation_charge", {"amount": 2000, "currency": "INR", "collection_stage": "DISBURSEMENT"}, "Documentation charge policy"),
    ("document_handling_charge", {"amount": 500, "currency": "INR", "collection_stage": "DISBURSEMENT"}, "Document handling charge policy"),
    ("dishonour_charge", {"amount": 500, "currency": "INR", "collection_event": "PAYMENT_DISHONOUR"}, "Dishonour charge policy"),
    ("penal_interest_per_month_pct", 3, "Penal interest per month percent"),
    ("preclosure_charge", {"rate_pct": 1, "within_months": 12}, "Pre-closure charge within the configured months"),
    ("at_actuals_charges", {"enabled": True, "amount_source": "ACTUAL_INVOICE"}, "Charges collected at actuals"),
    ("tat_pre_ops_hours", 24, "Pre-Ops target TAT hours"),
    ("tat_credit_hours", 48, "Credit target TAT hours"),
    ("tat_sanction_hours", 24, "Sanction target TAT hours"),
    ("tat_rtd_hours", 24, "RTD target TAT hours"),
    ("tat_disbursement_hours", 4, "Disbursement target TAT hours"),
]


PRODUCT_CONFIGURATION = {
    "currency": "INR",
    "min_amount": 10000,
    "max_amount": 500000,
    "min_tenure_months": 6,
    "max_tenure_months": 60,
    "min_rate_pa": 20,
    "max_rate_pa": 36,
    "policy_limits_pending": True,
    "workflow_requirements_pending_business_approval": True,
    "required_sections": ["borrower", "loan_details"],
    "required_documents": [
        "aadhaar_kyc", "pan", "address_proof", "borrower_photo", "salary_slips_3m",
        "bank_statements_6m", "employment_id",
    ],
    "charges_policy_keys": [
        "login_fee", "processing_fee", "documentation_charge", "document_handling_charge",
        "dishonour_charge", "penal_interest_per_month_pct", "preclosure_charge", "at_actuals_charges",
    ],
    "fields": [
        {"key": "employment_type", "label": "Employment type", "type": "select", "options": ["Salaried"]},
        {"key": "employer_name", "label": "Employer name", "type": "text", "required": True},
        {"key": "employee_id", "label": "Employee ID", "type": "text", "required": True},
        {"key": "employment_start_date", "label": "Current employment start date", "type": "date", "required": True},
        {"key": "gross_monthly_salary", "label": "Gross monthly salary (₹)", "type": "number", "required": True},
        {"key": "net_monthly_salary", "label": "Net monthly salary (₹)", "type": "number", "required": True},
        {"key": "salary_account_bank", "label": "Salary account bank", "type": "text"},
    ],
}


def upgrade():
    op.create_table(
        "policy_master",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("product_code", sa.String(40), nullable=False),
        sa.Column("policy_key", sa.String(80), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("policy_value", sa.JSON(), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()),
        sa.Column("change_reason", sa.String(500)),
        sa.Column("created_by", sa.BigInteger()),
        sa.Column("approved_by", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime()),
        sa.UniqueConstraint("product_code", "policy_key", "version", name="uq_policy_master_version"),
        sa.CheckConstraint("version > 0", name="ck_policy_master_version_positive"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_policy_master_dates"),
    )
    op.create_index("ix_policy_master_lookup", "policy_master", ["product_code", "policy_key", "status", "effective_from"])
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    policies = sa.table(
        "policy_master",
        sa.column("product_code", sa.String(40)), sa.column("policy_key", sa.String(80)),
        sa.column("version", sa.Integer()), sa.column("policy_value", sa.JSON()),
        sa.column("description", sa.String(255)), sa.column("status", sa.String(32)),
        sa.column("effective_from", sa.Date()), sa.column("effective_to", sa.Date()),
        sa.column("change_reason", sa.String(500)), sa.column("created_by", sa.BigInteger()),
        sa.column("approved_by", sa.BigInteger()), sa.column("created_at", sa.DateTime()),
        sa.column("approved_at", sa.DateTime()),
    )
    op.bulk_insert(policies, [{
        "product_code": "PERSONAL_EMPLOYEE", "policy_key": key, "version": 1,
        "policy_value": value, "description": description,
        "status": "DRAFT_PENDING_APPROVAL", "effective_from": date.today(), "effective_to": None,
        "change_reason": "Initial Personal/Employee Loan policy values pending business approval",
        "created_by": None, "approved_by": None, "created_at": now, "approved_at": None,
    } for key, value, description in POLICY_SEEDS])

    products = sa.table(
        "product_versions", sa.column("product_code", sa.String(40)),
        sa.column("sub_product_code", sa.String(40)), sa.column("version", sa.Integer()),
        sa.column("configuration", sa.JSON()), sa.column("published_at", sa.DateTime()),
    )
    product_catalog = {
        "HOUSING": "Housing Loan",
        "LAP_MORTGAGE": "Loan Against Property / Mortgage",
        "GOLD_LOAN": "Gold Loan",
        "CAR_LOAN": "Car Loan",
        "TWO_WHEELER_LOAN": "Two-Wheeler Loan",
        "THREE_WHEELER_LOAN": "Three-Wheeler Loan",
        "COMMERCIAL_VEHICLE_LOAN": "Commercial Vehicle Loan",
        "PERSONAL_EMPLOYEE": "Personal / Employee Loan",
        "CONSUMER_DURABLE_LOAN": "Consumer Durable Loan",
        "EDUCATION_LOAN": "Education Loan",
        "BNPL": "Buy Now, Pay Later",
        "SME_BUSINESS": "SME / Business Loan",
    }
    existing_codes = set(op.get_bind().execute(sa.select(products.c.product_code).where(
        products.c.sub_product_code == "STANDARD", products.c.version == 1
    )).scalars())
    for product_code, product_name in product_catalog.items():
        if product_code in existing_codes:
            continue
        config = dict(PRODUCT_CONFIGURATION) if product_code == "PERSONAL_EMPLOYEE" else {
            "product_name": product_name, "currency": "INR", "min_amount": None, "max_amount": None,
            "min_tenure_months": None, "max_tenure_months": None, "min_rate_pa": None, "max_rate_pa": None,
            "required_sections": [], "required_documents": [], "charges_policy_keys": [], "fields": [],
            "policy_limits_pending": True, "workflow_requirements_pending_business_approval": True,
        }
        op.bulk_insert(products, [{
            "product_code": product_code, "sub_product_code": "STANDARD", "version": 1,
            "configuration": config, "published_at": None,
        }])


def downgrade():
    op.drop_index("ix_policy_master_lookup", table_name="policy_master")
    op.drop_table("policy_master")
