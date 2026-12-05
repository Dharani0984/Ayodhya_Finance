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
                        full_name=name, created_at=now)["id"]
            for index, name in enumerate(("Demo Customer", "Demo Retail Applicant", "Demo Business Applicant"), 1)
        ]
    with database("los").begin() as db:
        products, cases, requirements, summary = (table("los", name) for name in (
            "product_versions", "application_details", "loan_requirement", "los_summary"
        ))
        version_ids = [
            find_or_add(db, products, ("product_code", "sub_product_code", "version"),
                        product_code="LAP", sub_product_code=sub, version=1, published_at=now,
                        configuration={"min_amount": 10000, "max_amount": 10000000, "max_tenure_months": 180})["id"]
            for sub in ("STANDARD", "BALANCE_TRANSFER")
        ]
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
                        product_version_id=version_ids[index % len(version_ids)],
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
