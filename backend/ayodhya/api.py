import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from dotenv import load_dotenv
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import MetaData, Table, create_engine, select
from sqlalchemy.exc import IntegrityError

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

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
    access = identify(user["id"])
    return {
        "employee_code": user["employee_code"],
        "review_roles": [[row["branch_id"], row["code"]] for row in access if row["code"] in {"CREDIT", "PRESANCTION", "SANCTION"}],
        "branches": sorted({row["branch_id"] for row in access}),
        "access_admin": any(row["code"] == "SUPER_ADMIN" for row in access),
        "entry_branches": sorted({row["branch_id"] for row in access if row["code"] in {"SM", "BM"}}),
        "preops_branches": sorted({row["branch_id"] for row in access if row["code"] == "PREOPS"}),
    }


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


def require_access_admin(user, branch):
    branch_access(user, branch, {"SUPER_ADMIN"})


@app.get("/api/branches/{branch}/employee-access")
def employee_access(branch: int, user: Actor):
    require_access_admin(user, branch)
    users, roles, assignments, audit = (table("identity", name) for name in (
        "users", "roles", "user_branch_roles", "access_audit"
    ))
    with database("identity").connect() as connection:
        employees = connection.execute(
            select(users.c.id, users.c.employee_code, users.c.status).order_by(users.c.employee_code)
        ).mappings().all()
        role_options = connection.execute(select(roles.c.id, roles.c.code).order_by(roles.c.code)).mappings().all()
        mappings = connection.execute(select(assignments).where(
            assignments.c.branch_id == branch
        )).mappings().all()
        changes = connection.execute(select(audit).where(
            audit.c.branch_id == branch
        ).order_by(audit.c.id.desc()).limit(50)).mappings().all()
    return {"employees": employees, "roles": role_options, "assignments": mappings, "audit": changes}


class RoleAssignment(BaseModel):
    employee_id: int = Field(gt=0)
    role_id: int = Field(gt=0)
    grant: bool


@app.post("/api/branches/{branch}/employee-access")
def change_employee_access(branch: int, data: RoleAssignment, user: Actor):
    require_access_admin(user, branch)
    users, roles, assignments, audit = (table("identity", name) for name in (
        "users", "roles", "user_branch_roles", "access_audit"
    ))
    values = {"user_id": data.employee_id, "branch_id": branch, "role_id": data.role_id}
    try:
        with database("identity").begin() as connection:
            role = connection.scalar(select(roles.c.code).where(roles.c.id == data.role_id))
            if not role or not connection.scalar(select(users.c.id).where(users.c.id == data.employee_id)):
                raise HTTPException(404, "Employee or role unavailable")
            if role == "SUPER_ADMIN" or data.employee_id == user:
                raise HTTPException(403, "This assignment is managed separately")
            lookup = select(assignments).filter_by(**values)
            if data.grant:
                if connection.execute(lookup).first():
                    return {"changed": False}
                connection.execute(assignments.insert().values(**values))
            else:
                removed = connection.execute(assignments.delete().where(
                    assignments.c.user_id == data.employee_id,
                    assignments.c.role_id == data.role_id,
                    assignments.c.branch_id == branch,
                ))
                if removed.rowcount == 0:
                    return {"changed": False}
            connection.execute(audit.insert().values(
                actor_id=user, employee_id=data.employee_id, branch_id=branch, role_id=data.role_id,
                action="Granted" if data.grant else "Revoked",
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            ))
    except IntegrityError as failure:
        raise HTTPException(409, "Access changed concurrently. Reload and try again.") from failure
    return {"changed": True}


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
                  summary.c.status, summary.c.sub_stage, summary.c.stage_entered_at).select_from(source), cases


def include_customer_names(rows):
    if not rows:
        return rows
    customers = table("customer", "customers")
    customer_ids = {row["customer_id"] for row in rows}
    with database("customer").connect() as connection:
        names = dict(connection.execute(
            select(customers.c.id, customers.c.full_name).where(customers.c.id.in_(customer_ids))
        ).all())
    return [dict(row) | {"customer_name": names.get(row["customer_id"], "—")} for row in rows]


@app.get("/api/branches/{branch}/cases")
def list_cases(branch: int, user: Actor):
    branch_access(user, branch)
    query, cases = case_query()
    with database("los").connect() as connection:
        rows = connection.execute(query.where(cases.c.branch_id == branch).order_by(cases.c.id.desc())).mappings().all()
    return include_customer_names(rows)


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
    return include_customer_names([row])[0]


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
    move_case(record, user, "Sales", "Draft", "Pre-Ops", "Document Scrutiny", "Submitted", "")
    return {"stage": "Pre-Ops"}


def move_case(record, user, from_stage, from_status, to_stage, sub_stage, status, remarks):
    summary, history = (table("los", name) for name in ("los_summary", "stage_history"))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    entered = record["stage_entered_at"]
    with database("los").begin() as connection:
        result = connection.execute(summary.update().where(
            summary.c.application_id == record["id"], summary.c.stage == from_stage,
            summary.c.status == from_status, summary.c.stage_entered_at == entered,
        ).values(stage=to_stage, sub_stage=sub_stage, status=status,
                 stage_entered_at=now, assignee_user_id=None))
        if result.rowcount != 1:
            raise HTTPException(409, "Case has already moved")
        connection.execute(history.insert().values(
            application_id=record["id"], actor_id=user, from_stage=from_stage, to_stage=to_stage,
            remarks=remarks, elapsed_seconds=max(0, int((now - entered).total_seconds())),
            created_at=now,
        ))


class ReviewInput(BaseModel):
    remarks: str = Field(max_length=500)


@app.post("/api/branches/{branch}/cases/{number}/preops-complete")
def complete_preops(branch: int, number: str, data: ReviewInput, user: Actor):
    branch_access(user, branch, {"PREOPS"})
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter review remarks")
    record = case_detail(branch, number, user)
    move_case(record, user, "Pre-Ops", "Submitted", "Credit", "Credit Appraisal", "Pending Review", remarks)
    return {"stage": "Credit"}


@app.get("/api/branches/{branch}/cases/{number}/history")
def case_history(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    history = table("los", "stage_history")
    with database("los").connect() as connection:
        return connection.execute(select(history).where(
            history.c.application_id == record["id"]
        ).order_by(history.c.id.desc())).mappings().all()

REVIEW_STEPS = {
    "credit-recommendation": ("CREDIT", "Credit", "Pending Review", "Pre-Sanction", "Conditions Review", "Recommended"),
    "conditions-review": ("PRESANCTION", "Pre-Sanction", "Recommended", "Sanction", "Sanction Decision", "Awaiting Decision"),
}


@app.post("/api/branches/{branch}/cases/{number}/reviews/{step}")
def record_review(branch: int, number: str, step: str, data: ReviewInput, user: Actor):
    transition = REVIEW_STEPS.get(step)
    if transition is None:
        raise HTTPException(404, "Unknown review")
    role, stage, status, destination, substage, next_status = transition
    branch_access(user, branch, {role})
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter review remarks")
    record = case_detail(branch, number, user)
    move_case(record, user, stage, status, destination, substage, next_status, remarks)
    return {"stage": destination}


class SanctionInput(BaseModel):
    decision: str = Field(pattern="^(APPROVE|DECLINE)$")
    remarks: str = Field(min_length=1, max_length=500)
    sanctioned_amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    annual_interest_rate: Decimal | None = Field(default=None, gt=0, le=100, max_digits=7, decimal_places=4)
    tenure_months: int | None = Field(default=None, gt=0, le=600)


@app.post("/api/branches/{branch}/cases/{number}/sanction-decision")
def sanction_decision(branch: int, number: str, data: SanctionInput, user: Actor):
    branch_access(user, branch, {"SANCTION"})
    record = case_detail(branch, number, user)
    if record["stage"] != "Sanction" or record["status"] != "Awaiting Decision":
        raise HTTPException(409, "Application is not awaiting a sanction decision")
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter decision remarks")
    requirement = table("los", "loan_requirement")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if data.decision == "APPROVE":
        if None in (data.sanctioned_amount, data.annual_interest_rate, data.tenure_months):
            raise HTTPException(422, "Enter sanctioned amount, annual interest rate and tenure")
        if data.sanctioned_amount > record["requested_amount"]:
            raise HTTPException(422, "Sanctioned amount cannot exceed the requested amount")
        with database("los").begin() as connection:
            connection.execute(requirement.update().where(
                requirement.c.application_id == record["id"]
            ).values(product_fields={
                "sanctioned_amount": str(data.sanctioned_amount),
                "annual_interest_rate": str(data.annual_interest_rate),
                "sanctioned_tenure_months": data.tenure_months,
            }))
        move_case(record, user, "Sanction", "Awaiting Decision", "Post-Ops",
                  "Agreement and KFS", "Approved", remarks)
    else:
        move_case(record, user, "Sanction", "Awaiting Decision", "Sanction",
                  "Decision declined", "Declined", remarks)
    return {"decision": data.decision}
