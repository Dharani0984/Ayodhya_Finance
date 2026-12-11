"""Backfill the complete versioned product catalog from the Loan Products sheet.

The previous migration enriched rows already present but did not insert products
that were absent from the legacy catalog. This migration adds missing catalog
keys and fills only null values on matching rows, preserving existing IDs and
non-null approved business values.
"""
from datetime import date, datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0010_catalog_seed"
down_revision = "0009_product_charge_doc"
branch_labels = None
depends_on = None

PRODUCTS = [
    ("HOUSING", "STANDARD", "Housing Loan", "SECURED", 15, 18.5, 1.25, 1.54, 500000, 7500000, None, None, None, None, "FLEXIBLE", "EMI"),
    ("LAP_MORTGAGE", "STANDARD", "Loan Against Property / Mortgage", "SECURED", 18, 30, 1.5, 2.5, 100000, 7500000, 1, 10, "YEARS", "YEARS", "FIXED_RANGE", "EMI"),
    ("GOLD_LOAN", "STANDARD", "Gold Loan", "SECURED", 18, 36, 1.5, 3, 10000, 500000, None, None, None, None, "UNTIL_GOLD_REDEMPTION", "BULLET"),
    ("CAR_LOAN", "STANDARD", "Car Loan (four-wheeler)", "VEHICLE", 9.5, 15, 0.79, 1.25, 100000, 2500000, 12, 84, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("TWO_WHEELER_LOAN", "STANDARD", "Two-Wheeler Loan", "VEHICLE", 16, 22, 1.33, 1.83, 30000, 250000, 12, 48, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("THREE_WHEELER_LOAN", "STANDARD", "Three-Wheeler Loan", "VEHICLE", 17, 23, 1.42, 1.92, 50000, 350000, 12, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("COMMERCIAL_VEHICLE_LOAN", "STANDARD", "Commercial Vehicle Loan", "VEHICLE", 13.5, 19, 1.12, 1.58, 200000, 5000000, 12, 84, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("PERSONAL_EMPLOYEE", "STANDARD", "Personal / Employee Loan", "UNSECURED", 20, 36, 1.67, 3, 10000, 500000, 6, 60, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("CONSUMER_DURABLE_LOAN", "STANDARD", "Consumer Durable Loan", "UNSECURED", 0, 24, 0, 2, 5000, 500000, 3, 36, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
    ("EDUCATION_LOAN", "STANDARD", "Education Loan", "UNSECURED", 11.5, 14, 0.96, 1.17, 50000, 3000000, None, 15, "YEARS", "YEARS", "UP_TO", "EMI"),
    ("BNPL", "STANDARD", "Buy Now, Pay Later (BNPL)", "REVOLVING", 0, 30, 0, 2.5, 500, 60000, 15, 12, "DAYS", "MONTHS", "DRAWDOWN_TERM", "BNPL"),
    ("SME_BUSINESS", "STANDARD", "SME / Business Loan", "UNSECURED", 18, 36, 1.5, 3, 50000, 500000, 6, 24, "MONTHS", "MONTHS", "FIXED_RANGE", "EMI"),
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

CHARGE_CODES = [
    "PROCESSING_FEE", "LOGIN_LEGAL_INSPECTION", "DOCUMENT_CHARGE", "DOCUMENT_HANDLING",
    "DISHONOUR", "RECOVERY_VISIT", "CASH_CONVENIENCE", "PENAL_CHARGE",
    "MOD_REGISTRATION_ACTUALS", "ENCUMBRANCE_CERTIFICATE", "STAMP_DUTY_REGISTRATION",
    "INSURANCE_PREMIUM", "PAYMENT_INSTRUMENT", "LEGAL_RECOVERY_COSTS", "PRECLOSURE",
]
PROPERTY_CODES = {"HOUSING", "LAP_MORTGAGE"}


def _product_values(item, version, today):
    (code, subcode, name, category, rate_min, rate_max, interest_min, interest_max,
     amount_min, amount_max, tenure_min, tenure_max, min_unit, max_unit, tenure_type, repayment) = item
    config = {
        "product_name": name, "category": category, "rate_min_pa": rate_min, "rate_max_pa": rate_max,
        "interest_min_per_100_month": interest_min, "interest_max_per_100_month": interest_max,
        "amount_min": amount_min, "amount_max": amount_max, "tenure_min": tenure_min, "tenure_max": tenure_max,
        "tenure_min_unit": min_unit, "tenure_max_unit": max_unit, "tenure_type": tenure_type,
        "repayment_type": repayment, "required_documents": [x.lower() for x in PRODUCT_DOCS.get(code, [])],
        "policy_limits_pending": True, "workflow_requirements_pending_business_approval": True,
    }
    return {
        "product_code": code, "sub_product_code": subcode, "version": version, "configuration": config,
        "published_at": None, "product_name": name, "category": category,
        "rate_min_pa": rate_min, "rate_max_pa": rate_max,
        "interest_min_per_100_month": interest_min, "interest_max_per_100_month": interest_max,
        "amount_min": amount_min, "amount_max": amount_max, "tenure_min": tenure_min, "tenure_max": tenure_max,
        "tenure_unit": min_unit if min_unit == max_unit else "MIXED",
        "tenure_min_unit": min_unit, "tenure_max_unit": max_unit, "tenure_type": tenure_type,
        "repayment_type": repayment, "approval_status": "DRAFT_PENDING_APPROVAL", "effective_from": today,
        "effective_to": None, "created_by": None, "approved_by": None, "approved_at": None,
        "decision_reason": "Seeded from Loan Products sheet; pending business approval", "is_active": True,
    }


def _merge_missing(existing, seeded):
    values = {}
    for key, value in seeded.items():
        if key == "version":
            continue
        current = existing.get(key)
        if current is None:
            values[key] = value
        elif key == "configuration":
            config = dict(current or {})
            for config_key, config_value in (value or {}).items():
                config.setdefault(config_key, config_value)
            if config != current:
                values[key] = config
    return values


def upgrade():
    bind = op.get_bind()
    today = date.today()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    product_charge = sa.Table("product_charge_mappings", sa.MetaData(), autoload_with=bind)
    charges = sa.Table("charge_versions", sa.MetaData(), autoload_with=bind)
    product_document = sa.Table("product_document_mappings", sa.MetaData(), autoload_with=bind)
    documents = sa.Table("document_checklist_versions", sa.MetaData(), autoload_with=bind)

    charge_ids = dict(bind.execute(sa.select(charges.c.charge_code, charges.c.id)).all())
    document_ids = dict(bind.execute(sa.select(documents.c.document_type, documents.c.id)).all())

    catalog = list(PRODUCTS)
    lap = next(item for item in PRODUCTS if item[0] == "LAP_MORTGAGE")
    for subcode, name, repayment in (("NORMAL", "LAP Normal", "EMI"), ("SECURED_BULLET", "LAP Secured", "BULLET")):
        catalog.append((lap[0], subcode, name, *lap[3:14], "FIXED_RANGE", repayment))

    for item in catalog:
        code, subcode = item[0], item[1]
        existing = bind.execute(sa.select(products).where(
            products.c.product_code == code, products.c.sub_product_code == subcode
        ).order_by(products.c.version.desc()).limit(1)).mappings().one_or_none()
        if existing is None:
            product_id = bind.execute(products.insert().values(**_product_values(item, 1, today))).inserted_primary_key[0]
        else:
            product_id = existing["id"]
            fill = _merge_missing(dict(existing), _product_values(item, existing["version"], today))
            if fill:
                bind.execute(products.update().where(products.c.id == product_id).values(**fill))

        charge_present = set(bind.execute(sa.select(product_charge.c.charge_version_id).where(
            product_charge.c.product_version_id == product_id
        )).scalars())
        allowed_codes = list(CHARGE_CODES)
        if code not in PROPERTY_CODES:
            allowed_codes = [x for x in allowed_codes if x not in {
                "MOD_REGISTRATION_ACTUALS", "ENCUMBRANCE_CERTIFICATE", "STAMP_DUTY_REGISTRATION"
            }]
        for charge_code in allowed_codes:
            charge_id = charge_ids.get(charge_code)
            if charge_id is not None and charge_id not in charge_present:
                bind.execute(product_charge.insert().values(
                    product_version_id=product_id, charge_version_id=charge_id,
                    is_applicable=True, created_at=now,
                ))
                charge_present.add(charge_id)

        document_present = set(bind.execute(sa.select(product_document.c.document_version_id).where(
            product_document.c.product_version_id == product_id
        )).scalars())
        for document_type in PRODUCT_DOCS.get(code, []):
            document_id = document_ids.get(document_type)
            if document_id is not None and document_id not in document_present:
                bind.execute(product_document.insert().values(
                    product_version_id=product_id, document_version_id=document_id,
                    needs_review=code in {"CAR_LOAN", "BNPL"}, created_at=now,
                ))
                document_present.add(document_id)


def downgrade():
    # Seed rows and repaired values are retained for audit and backward compatibility.
    pass
