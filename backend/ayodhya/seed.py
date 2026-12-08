"""Populate a local database with synthetic employee, customer and LOS records."""

import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .api import database, password_hash, table


def find_or_add(connection, target, keys, **values):
    """Reuse rows by natural key and leave existing data intact."""
    query = select(target).filter_by(**{name: values[name] for name in keys})
    row = connection.execute(query).mappings().one_or_none()
    if row is None:
        result = connection.execute(target.insert().values(**values))
        identity = dict(zip((column.name for column in target.primary_key), result.inserted_primary_key))
        row = connection.execute(select(target).filter_by(**identity)).mappings().one()
    return row


def seed():
    password = os.environ["DEMO_EMPLOYEE_PASSWORD"]
    if len(password) < 12:
        raise ValueError("Choose a development password with at least 12 characters")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    employees = {}
    with database("identity").begin() as db:
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        for code, role, branches, email, mobile in (
            ("SM001", "SM", (1,), "sm@example.test", "+910000000001"),
            ("BM001", "BM", (1, 2), "bm@example.test", "+910000000002"),
            ("CREDIT001", "CREDIT", (1, 2), "credit@example.test", "+910000000006"),
            ("SANCTION001", "SANCTION", (1, 2), "sanction@example.test", "+910000000008"),
            ("PRESAN001", "PRESANCTION", (1, 2), "presanction@example.test", "+910000000007"),
            ("PREOPS001", "PREOPS", (1, 2), "preops@example.test", "+910000000003"),
            ("POSTOPS001", "POSTOPS", (1, 2), "postops@example.test", "+910000000009"),
            ("DISBURSEMENT001", "DISBURSEMENT", (1, 2), "disbursement@example.test", "+910000000010"),
            ("QC001", "QC", (1, 2), "qc@example.test", "+910000000011"),
            ("SM002", "SM", (2,), "sm2@example.test", "+910000000004"),
            ("SUPER01", "SUPER_ADMIN", (1, 2), "super@example.test", "+910000000005"),
        ):
            role_row = find_or_add(db, roles, ("code",), code=role)
            employee = find_or_add(
                db, users, ("employee_code",), employee_code=code, email=email, mobile=mobile,
                password_hash=password_hash(password), status="active",
            )
            if os.environ.get("RESET_DEMO_PASSWORDS") == "1":
                db.execute(users.update().where(users.c.id == employee["id"]).values(
                    password_hash=password_hash(password), status="active"
                ))
            employees[code] = (employee["id"], role_row["id"])
            for branch in branches:
                find_or_add(db, assignments, ("user_id", "branch_id", "role_id"),
                            user_id=employee["id"], branch_id=branch, role_id=role_row["id"])
    with database("customer").begin() as db:
        customers = table("customer", "customers")
        customer_ids = [
            find_or_add(db, customers, ("customer_code",), customer_code=f"DEMO{index:03}",
                        full_name=name, mobile=f"+9190000000{index:02}",
                        email=f"demo{index}@example.test", customer_type="INDIVIDUAL", created_at=now)["id"]
            for index, name in enumerate(("Demo Customer", "Demo Retail Applicant", "Demo Business Applicant"), 1)
        ]
    with database("los").begin() as db:
        products, cases, requirements, summary = (table("los", name) for name in (
            "product_versions", "application_details", "loan_requirement", "los_summary"
        ))
        product_catalog = {
            "LAP": ["STANDARD", "BALANCE_TRANSFER"],
            "MICRO_LAP": ["STANDARD"],
            "BUSINESS_LOAN": ["STANDARD"],
            "PERSONAL_LOAN": ["STANDARD"],
            "SECURED_OD": ["BULLET_SCHEME"],
        }
        common_fields = [
            {"key": "employment_type", "label": "Employment type", "type": "select", "options": ["Salaried", "Self-employed", "Business owner"]},
            {"key": "monthly_income", "label": "Monthly income (₹)", "type": "number"},
            {"key": "loan_purpose", "label": "Loan purpose", "type": "text"},
        ]
        product_fields = {
            "LAP": [{"key": "property_type", "label": "Property type", "type": "text"}, {"key": "property_value", "label": "Estimated property value (₹)", "type": "number"}],
            "MICRO_LAP": [{"key": "business_name", "label": "Business name", "type": "text"}, {"key": "property_type", "label": "Property type", "type": "text"}],
            "BUSINESS_LOAN": [{"key": "business_name", "label": "Business name", "type": "text"}, {"key": "gstin", "label": "GSTIN (if applicable)", "type": "text"}],
            "PERSONAL_LOAN": [{"key": "employer_name", "label": "Employer name", "type": "text"}, {"key": "salary_account_bank", "label": "Salary account bank", "type": "text"}],
            "SECURED_OD": [{"key": "property_type", "label": "Security property type", "type": "text"}, {"key": "bullet_period_months", "label": "Bullet period (months)", "type": "number"}],
        }
        version_ids = {}
        for product_code, sub_products in product_catalog.items():
            for sub_product in sub_products:
                configuration = {
                    **({"min_amount": 10000, "max_amount": 10000000, "max_tenure_months": 180}
                       if product_code == "LAP" else {}),
                    "policy_limits_pending": product_code != "LAP",
                    "fields": common_fields + product_fields.get(product_code, []),
                }
                version_ids[(product_code, sub_product)] = find_or_add(
                    db, products, ("product_code", "sub_product_code", "version"),
                    product_code=product_code, sub_product_code=sub_product, version=1,
                    published_at=now, configuration=configuration,
                )["id"]
                db.execute(products.update().where(products.c.id == version_ids[(product_code, sub_product)]).values(
                    configuration=configuration
                ))
        for index, (branch, creator, source, stage) in enumerate((
            (1, "SM001", "SM001", "Sales"),
            (1, "BM001", "SM001", "Pre-Ops"),
            (1, "SM001", "SM001", "Pre-Ops"),
            (2, "SM002", "SM002", "Sales"),
            (2, "BM001", "SM002", "Pre-Ops"),
        )):
            user_id, role_id = employees[creator]
            created = now - timedelta(days=index)
            record = find_or_add(db, cases, ("application_number",),
                                 application_number=f"APP-DEMO-{index + 1:03}",
                                 customer_id=customer_ids[index % len(customer_ids)], user_id=user_id,
                                 sourced_by_user_id=employees[source][0], branch_id=branch,
                                 role_id=role_id, created_at=created)
            find_or_add(db, requirements, ("application_id",), application_id=record["id"],
                        product_version_id=version_ids[("LAP", ("STANDARD", "BALANCE_TRANSFER")[index % 2])],
                        requested_amount=200000 + index * 75000, tenure_months=24, product_fields={})
            sales = stage == "Sales"
            find_or_add(db, summary, ("application_id",), application_id=record["id"], stage=stage,
                        sub_stage="Application Entry" if sales else "Document Scrutiny",
                        status="Draft" if sales else "Submitted",
                        assignee_user_id=user_id if sales else employees["PREOPS001"][0],
                        stage_entered_at=created)
    print("Development sample data ready.")


if __name__ == "__main__":
    seed()
