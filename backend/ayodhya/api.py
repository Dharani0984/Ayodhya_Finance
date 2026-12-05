import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import MetaData, Table, create_engine, select

app = FastAPI(title="Ayodhya Finance LOS")


@lru_cache
def database(service):
    return create_engine(os.environ[f"{service.upper()}_DATABASE_URL"], pool_pre_ping=True)


@lru_cache
def table(service, name):
    return Table(name, MetaData(), autoload_with=database(service))


def secret():
    value = os.environ.get("SESSION_SECRET", "")
    if len(value.encode()) < 32:
        raise RuntimeError("SESSION_SECRET must have at least 32 bytes")
    return value


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"{salt}:{digest.hex()}"


class Login(BaseModel):
    identifier: str
    password: str


class CaseInput(BaseModel):
    customer_id: int = Field(gt=0)
    product_version_id: int = Field(gt=0)
    sourced_by_user_id: int | None = Field(default=None, gt=0)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    tenure_months: int = Field(gt=0)
    latitude: Decimal | None = Field(default=None, ge=-90, le=90, decimal_places=6)
    longitude: Decimal | None = Field(default=None, ge=-180, le=180, decimal_places=6)


def identify(user_id, branch_id=None):
    users, roles, assignments = (table("identity", n) for n in ("users", "roles", "user_branch_roles"))
    source = assignments.join(roles, assignments.c.role_id == roles.c.id).join(
        users, assignments.c.user_id == users.c.id
    )
    query = select(assignments, roles.c.code).select_from(source).where(
        users.c.id == user_id, users.c.status == "active"
    )
    if branch_id is not None:
        query = query.where(assignments.c.branch_id == branch_id)
    with database("identity").connect() as connection:
        return connection.execute(query).mappings().all()


@app.post("/api/login")
def login(data: Login, response: Response):
    users = table("identity", "users")
    key = data.identifier.strip()
    with database("identity").connect() as connection:
        user = connection.execute(select(users).where(
            (users.c.employee_code == key.upper()) | (users.c.email == key.lower()) | (users.c.mobile == key)
        )).mappings().one_or_none()
    stored = user["password_hash"] if user else password_hash("invalid", "00" * 16)
    valid = hmac.compare_digest(stored, password_hash(data.password, stored.split(":")[0]))
    if not user or not valid or user["status"] != "active":
        raise HTTPException(401, "Invalid credentials")
    expires = datetime.now(timezone.utc) + timedelta(hours=2)
    token = jwt.encode({"sub": str(user["id"]), "exp": expires}, secret(), algorithm="HS256")
    response.set_cookie("ay_session", token, httponly=True, samesite="strict", max_age=7200,
                        secure=os.environ.get("SESSION_COOKIE_SECURE") == "1")
    return {"employee_code": user["employee_code"], "branches": sorted({
        row["branch_id"] for row in identify(user["id"])
    })}


def actor(ay_session: Annotated[str | None, Cookie()] = None):
    if not ay_session:
        raise HTTPException(401, "Sign in required")
    try:
        return int(jwt.decode(ay_session, secret(), algorithms=["HS256"], options={
            "require": ["exp", "sub"]
        })["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Session invalid")


Actor = Annotated[int, Depends(actor)]


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("ay_session")
    return {"signed_out": True}



def branch_access(user, branch, allowed=None):
    for assignment in identify(user, branch):
        if allowed is None or assignment["code"] in allowed:
            return assignment
    raise HTTPException(403, "Branch or action access denied")


def case_query():
    cases, requirements, summary = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary"
    ))
    products = table("los", "product_versions")
    source = cases.join(requirements, cases.c.id == requirements.c.application_id).join(
        summary, cases.c.id == summary.c.application_id
    ).join(products, requirements.c.product_version_id == products.c.id)
    return select(cases, requirements.c.requested_amount, requirements.c.tenure_months,
                  products.c.product_code, products.c.sub_product_code, summary.c.stage,
                  summary.c.status, summary.c.sub_stage).select_from(source), cases


@app.get("/api/branches/{branch}/cases")
def list_cases(branch: int, user: Actor):
    branch_access(user, branch)
    query, cases = case_query()
    with database("los").connect() as connection:
        return connection.execute(query.where(cases.c.branch_id == branch).order_by(cases.c.id.desc())).mappings().all()


@app.get("/api/branches/{branch}/cases/{number}")
def case_detail(branch: int, number: str, user: Actor):
    branch_access(user, branch)
    query, cases = case_query()
    with database("los").connect() as connection:
        row = connection.execute(query.where(
            cases.c.branch_id == branch, cases.c.application_number == number
        )).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Application not found")
    return row


@app.get("/api/branches/{branch}/entry-options")
def entry_options(branch: int, user: Actor):
    branch_access(user, branch, {"SM", "BM"})
    customers = table("customer", "customers")
    products = table("los", "product_versions")
    with database("customer").connect() as connection:
        options = connection.execute(select(customers)).mappings().all()
    with database("los").connect() as connection:
        versions = connection.execute(select(products).where(products.c.published_at.is_not(None))).mappings().all()
    return {"customers": options, "products": versions}


@app.post("/api/branches/{branch}/cases", status_code=201)
def create_case(branch: int, data: CaseInput, user: Actor):
    assignment = branch_access(user, branch, {"SM", "BM"})
    source = data.sourced_by_user_id or user
    if source != user:
        if assignment["code"] != "BM":
            raise HTTPException(403, "Only a BM can enter a case for another officer")
        branch_access(source, branch, {"SM"})
    if (data.latitude is None) != (data.longitude is None):
        raise HTTPException(422, "Provide both coordinates")
    customers = table("customer", "customers")
    with database("customer").connect() as connection:
        if not connection.execute(select(customers.c.id).where(customers.c.id == data.customer_id)).scalar():
            raise HTTPException(422, "Customer does not exist")
    cases, requirements, summary, products = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary", "product_versions"
    ))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    number = "APP-" + secrets.token_hex(8).upper()
    with database("los").begin() as connection:
        product = connection.execute(select(products).where(
            products.c.id == data.product_version_id, products.c.published_at.is_not(None)
        )).mappings().one_or_none()
        if product is None:
            raise HTTPException(422, "Product version is unavailable")
        limits = product["configuration"]
        if not Decimal(str(limits.get("min_amount", 0))) <= data.amount <= Decimal(str(limits.get("max_amount", data.amount))):
            raise HTTPException(422, "Amount is outside product limits")
        if data.tenure_months > limits.get("max_tenure_months", data.tenure_months):
            raise HTTPException(422, "Tenure is outside product limits")
        inserted = connection.execute(cases.insert().values(
            application_number=number, customer_id=data.customer_id, user_id=user,
            sourced_by_user_id=source, branch_id=branch, role_id=assignment["role_id"],
            latitude=data.latitude, longitude=data.longitude,
            location_captured_at=now if data.latitude is not None else None, created_at=now,
        ))
        key = inserted.inserted_primary_key[0]
        connection.execute(requirements.insert().values(
            application_id=key, product_version_id=data.product_version_id, requested_amount=data.amount,
            tenure_months=data.tenure_months, product_fields={},
        ))
        connection.execute(summary.insert().values(
            application_id=key, stage="Sales", sub_stage="Application Entry",
            status="Draft", assignee_user_id=user, stage_entered_at=now,
        ))
    return {"application_number": number}


@app.post("/api/branches/{branch}/cases/{number}/submit")
def submit_case(branch: int, number: str, user: Actor):
    branch_access(user, branch, {"SM", "BM"})
    record = case_detail(branch, number, user)
    if record["user_id"] != user and not any(row["code"] == "BM" for row in identify(user, branch)):
        raise HTTPException(403, "Case belongs to another officer")
    summary = table("los", "los_summary")
    with database("los").begin() as connection:
        updated = connection.execute(summary.update().where(
            summary.c.application_id == record["id"], summary.c.stage == "Sales", summary.c.status == "Draft"
        ).values(stage="Pre-Ops", sub_stage="Document Scrutiny", status="Submitted",
                 stage_entered_at=datetime.now(timezone.utc).replace(tzinfo=None), assignee_user_id=None))
        if updated.rowcount != 1:
            raise HTTPException(409, "Case has already moved")
    return {"stage": "Pre-Ops"}
