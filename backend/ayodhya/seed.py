"""Seed synthetic records in a local development environment."""

import os
from datetime import datetime, timezone

from .api import database, password_hash, table


def seed():
    password = os.environ["DEMO_EMPLOYEE_PASSWORD"]
    if len(password) < 12:
        raise ValueError("Choose a development password with at least 12 characters")
    with database("identity").begin() as db:
        db.execute(table("identity", "roles").insert().values(id=1, code="SM"))
        db.execute(table("identity", "users").insert().values(
            id=1, employee_code="SM001", email="sm@example.test", mobile="+910000000001",
            password_hash=password_hash(password), status="active",
        ))
        db.execute(table("identity", "user_branch_roles").insert().values(user_id=1, branch_id=1, role_id=1))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("customer").begin() as db:
        db.execute(table("customer", "customers").insert().values(
            id=1, customer_code="DEMO001", full_name="Demo Customer", created_at=now,
        ))
    with database("los").begin() as db:
        db.execute(table("los", "product_versions").insert().values(
            id=1, product_code="LAP", sub_product_code="STANDARD", version=1,
            published_at=now, configuration={"min_amount": 10000, "max_amount": 10000000, "max_tenure_months": 180},
        ))


if __name__ == "__main__":
    seed()
