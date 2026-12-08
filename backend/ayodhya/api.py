import hashlib
import hmac
import json
import os
import secrets
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from dotenv import load_dotenv
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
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
    customer_id: int | None = Field(default=None, gt=0)
    borrower_name: str | None = Field(default=None, min_length=2, max_length=200)
    borrower_mobile: str | None = Field(default=None, max_length=24)
    borrower_email: str | None = Field(default=None, max_length=254)
    customer_type: str = Field(default="INDIVIDUAL", pattern="^(INDIVIDUAL|BUSINESS)$")
    product_version_id: int = Field(gt=0)
    sourced_by_user_id: int | None = Field(default=None, gt=0)
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    tenure_months: int = Field(gt=0)
    purpose: str | None = Field(default=None, max_length=255)
    product_fields: dict[str, object] = Field(default_factory=dict)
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
        "stage_roles": [[row["branch_id"], row["code"]] for row in access],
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


@app.get("/api/project-checklist")
def project_checklist(user: Actor):
    items = table("los", "project_checklist")
    with database("los").connect() as connection:
        rows = connection.execute(select(items).order_by(items.c.area, items.c.sort_order)).mappings().all()
    return {
        "items": [dict(row) for row in rows],
        "can_edit": any(row["code"] == "SUPER_ADMIN" for row in identify(user)),
    }


class ChecklistUpdate(BaseModel):
    status: str = Field(pattern="^(PENDING|IN_PROGRESS|COMPLETED|BLOCKED)$")
    notes: str | None = Field(default=None, max_length=2000)
    owner: str | None = Field(default=None, max_length=120)


@app.patch("/api/project-checklist/{checklist_key}")
def update_project_checklist(checklist_key: str, data: ChecklistUpdate, user: Actor):
    if not any(row["code"] == "SUPER_ADMIN" for row in identify(user)):
        raise HTTPException(403, "Super Admin access required")
    items = table("los", "project_checklist")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        result = connection.execute(items.update().where(items.c.checklist_key == checklist_key).values(
            status=data.status, notes=data.notes, owner=data.owner, updated_by=user, updated_at=now,
        ))
        if not result.rowcount:
            raise HTTPException(404, "Checklist item not found")
        row = connection.execute(select(items).where(items.c.checklist_key == checklist_key)).mappings().one()
    return dict(row)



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
                  requirements.c.purpose, requirements.c.product_fields,
                  products.c.product_code, products.c.sub_product_code, products.c.configuration,
                  summary.c.stage,
                  summary.c.status, summary.c.sub_stage, summary.c.stage_entered_at).select_from(source), cases


def include_customer_names(rows):
    if not rows:
        return rows
    customers = table("customer", "customers")
    customer_ids = {row["customer_id"] for row in rows}
    with database("customer").connect() as connection:
        customer_rows = connection.execute(select(
            customers.c.id, customers.c.full_name, customers.c.mobile, customers.c.email, customers.c.customer_type
        ).where(customers.c.id.in_(customer_ids))).mappings().all()
    profiles = {row["id"]: row for row in customer_rows}
    return [dict(row) | {
        "customer_name": profiles.get(row["customer_id"], {}).get("full_name", "—"),
        "customer_mobile": profiles.get(row["customer_id"], {}).get("mobile"),
        "customer_email": profiles.get(row["customer_id"], {}).get("email"),
        "customer_type": profiles.get(row["customer_id"], {}).get("customer_type", "INDIVIDUAL"),
    } for row in rows]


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
    products = table("los", "product_versions")
    with database("los").connect() as connection:
        versions = connection.execute(select(products).where(products.c.published_at.is_not(None))).mappings().all()
    return {"products": versions}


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
    if data.customer_id is None and not data.borrower_name:
        raise HTTPException(422, "Enter a borrower name or select an existing customer")
    customers = table("customer", "customers")
    customer_id = data.customer_id
    created_customer = False
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if customer_id is not None:
        with database("customer").connect() as connection:
            if not connection.execute(select(customers.c.id).where(customers.c.id == customer_id)).scalar():
                raise HTTPException(422, "Customer does not exist")
    else:
        name = data.borrower_name.strip()
        if len(name) < 2:
            raise HTTPException(422, "Enter the borrower's full name")
        with database("customer").begin() as connection:
            existing = None
            if data.borrower_mobile:
                existing = connection.execute(select(customers).where(
                    customers.c.mobile == data.borrower_mobile.strip()
                )).mappings().one_or_none()
            if existing:
                customer_id = existing["id"]
            else:
                inserted_customer = connection.execute(customers.insert().values(
                    customer_code="CUS-" + secrets.token_hex(6).upper(), full_name=name,
                    mobile=data.borrower_mobile.strip() if data.borrower_mobile else None,
                    email=data.borrower_email.strip().lower() if data.borrower_email else None,
                    customer_type=data.customer_type, created_at=now,
                ))
                customer_id = inserted_customer.inserted_primary_key[0]
                created_customer = True
    cases, requirements, summary, products = (table("los", name) for name in (
        "application_details", "loan_requirement", "los_summary", "product_versions"
    ))
    number = "APP-" + secrets.token_hex(8).upper()
    try:
        with database("los").begin() as connection:
            product = connection.execute(select(products).where(
                products.c.id == data.product_version_id, products.c.published_at.is_not(None)
            )).mappings().one_or_none()
            if product is None:
                raise HTTPException(422, "Product version is unavailable")
            limits = product["configuration"] or {}
            if not Decimal(str(limits.get("min_amount", 0))) <= data.amount <= Decimal(str(limits.get("max_amount", data.amount))):
                raise HTTPException(422, "Amount is outside product limits")
            if data.tenure_months > limits.get("max_tenure_months", data.tenure_months):
                raise HTTPException(422, "Tenure is outside product limits")
            allowed_fields = {item["key"] for item in limits.get("fields", []) if isinstance(item, dict) and item.get("key")}
            unknown_fields = set(data.product_fields) - allowed_fields
            if unknown_fields:
                raise HTTPException(422, "Unknown product fields: " + ", ".join(sorted(unknown_fields)))
            inserted = connection.execute(cases.insert().values(
                application_number=number, customer_id=customer_id, user_id=user,
                sourced_by_user_id=source, branch_id=branch, role_id=assignment["role_id"],
                latitude=data.latitude, longitude=data.longitude,
                location_captured_at=now if data.latitude is not None else None, created_at=now,
            ))
            key = inserted.inserted_primary_key[0]
            connection.execute(requirements.insert().values(
                application_id=key, product_version_id=data.product_version_id, requested_amount=data.amount,
                tenure_months=data.tenure_months, purpose=data.purpose,
                product_fields=data.product_fields,
            ))
            connection.execute(summary.insert().values(
                application_id=key, stage="Sales", sub_stage="Application Entry",
                status="Draft", assignee_user_id=user, stage_entered_at=now,
            ))
    except Exception:
        if created_customer:
            with database("customer").begin() as connection:
                connection.execute(customers.delete().where(customers.c.id == customer_id))
        raise
    return {"application_number": number}


SECTION_ROLES = {
    "borrower": {"SM", "BM"}, "loan_details": {"SM", "BM"},
    "product_details": {"SM", "BM", "CREDIT"}, "guarantor": {"SM", "BM", "PREOPS"},
    "psr_business": {"SM", "BM", "PREOPS"}, "psr_residence": {"SM", "BM", "PREOPS"},
    "psr_address": {"SM", "BM", "PREOPS"}, "bank_summary": {"CREDIT", "PRESANCTION"},
    "bureau": {"CREDIT", "PRESANCTION"}, "deviation": {"CREDIT", "PRESANCTION"},
    "agreement": {"POSTOPS"}, "disbursement": {"DISBURSEMENT"}, "qc": {"QC"},
}


def require_section_role(user, branch, section_code):
    allowed = SECTION_ROLES.get(section_code)
    if allowed is None:
        raise HTTPException(404, "Unknown application section")
    branch_access(user, branch, allowed)


class ApplicationSectionInput(BaseModel):
    payload: dict[str, object]
    completion_status: str = Field(default="DRAFT", pattern="^(DRAFT|COMPLETE)$")


@app.get("/api/branches/{branch}/cases/{number}/sections")
def list_application_sections(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        return connection.execute(select(sections).where(
            sections.c.application_id == record["id"]
        ).order_by(sections.c.section_code)).mappings().all()


@app.put("/api/branches/{branch}/cases/{number}/sections/{section_code}")
def save_application_section(branch: int, number: str, section_code: str,
                             data: ApplicationSectionInput, user: Actor):
    record = case_detail(branch, number, user)
    require_section_role(user, branch, section_code)
    if section_code in {"borrower", "loan_details"} and (record["stage"] != "Sales" or record["status"] != "Draft"):
        raise HTTPException(409, "Borrower and loan request edits are available only while the Sales application is a draft")
    if len(json.dumps(data.payload, ensure_ascii=False)) > 200_000:
        raise HTTPException(413, "Application section data exceeds 200 KB")
    if section_code == "product_details":
        configured_fields = {item["key"] for item in (record.get("configuration") or {}).get("fields", [])
                             if isinstance(item, dict) and item.get("key")}
        unknown = set(data.payload) - configured_fields
        if unknown:
            raise HTTPException(422, "Unknown configured product fields: " + ", ".join(sorted(unknown)))
    sections = table("los", "application_sections")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        current = connection.execute(select(sections).where(
            sections.c.application_id == record["id"], sections.c.section_code == section_code
        )).mappings().one_or_none()
        values = {"payload": data.payload, "completion_status": data.completion_status,
                  "updated_by": user, "updated_at": now}
        if current:
            connection.execute(sections.update().where(sections.c.id == current["id"]).values(**values))
        else:
            connection.execute(sections.insert().values(
                application_id=record["id"], section_code=section_code, **values
            ))
        saved = connection.execute(select(sections).where(
            sections.c.application_id == record["id"], sections.c.section_code == section_code
        )).mappings().one()
    if section_code == "borrower":
        customers = table("customer", "customers")
        profile = data.payload
        name = str(profile.get("full_name", record["customer_name"])).strip()
        mobile = str(profile.get("mobile", record.get("customer_mobile") or "")).strip() or None
        email = str(profile.get("email", record.get("customer_email") or "")).strip().lower() or None
        if len(name) < 2:
            raise HTTPException(422, "Borrower full name is required")
        customer_type = str(profile.get("customer_type", record.get("customer_type") or "INDIVIDUAL"))
        if customer_type not in {"INDIVIDUAL", "BUSINESS"}:
            raise HTTPException(422, "Customer type must be INDIVIDUAL or BUSINESS")
        with database("customer").begin() as connection:
            connection.execute(customers.update().where(customers.c.id == record["customer_id"]).values(
                full_name=name, mobile=mobile, email=email,
                customer_type=customer_type,
            ))
    elif section_code == "product_details":
        requirements = table("los", "loan_requirement")
        with database("los").begin() as connection:
            existing = connection.execute(select(requirements.c.product_fields).where(
                requirements.c.application_id == record["id"]
            )).scalar_one() or {}
            connection.execute(requirements.update().where(
                requirements.c.application_id == record["id"]
            ).values(product_fields={**existing, **data.payload}))
    elif section_code == "loan_details":
        requirements = table("los", "loan_requirement")
        amount = Decimal(str(data.payload.get("requested_amount", record["requested_amount"])))
        tenure = int(data.payload.get("tenure_months", record["tenure_months"]))
        configuration = record.get("configuration") or {}
        if amount <= 0 or amount < Decimal(str(configuration.get("min_amount", 0))) or amount > Decimal(str(configuration.get("max_amount", amount))):
            raise HTTPException(422, "Requested amount is outside configured product limits")
        if tenure <= 0 or tenure > int(configuration.get("max_tenure_months", tenure)):
            raise HTTPException(422, "Tenure is outside configured product limits")
        with database("los").begin() as connection:
            connection.execute(requirements.update().where(
                requirements.c.application_id == record["id"]
            ).values(requested_amount=amount, tenure_months=tenure,
                     purpose=str(data.payload.get("purpose", "")).strip() or None))
    return saved


MAX_DOCUMENT_BYTES = 15 * 1024 * 1024
ALLOWED_DOCUMENT_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
DOCUMENT_SUBSTAGES = {
    "Sales": {"Lead Registration", "Application Entry", "PSR Upload", "Sales Submission"},
    "Pre-Ops": {"KYC Verification", "Document Scrutiny", "Query Clearance"},
    "Credit": {"Credit Allocation", "Credit Appraisal", "Deviation Review", "Credit Recommendation"},
    "Pre-Sanction": {"Conditions Review", "Pre-Sanction Credit"},
    "Sanction": {"Sanction Decision", "Generate Sanction Order"},
    "Post-Ops": {"Agreement and KFS Verification", "eSign", "Pre-disbursement Clearance"},
    "Disbursement": {"Disbursement Request", "Disbursement Approval", "Disbursement"},
    "QC": {"Quality Check", "Completed", "Rework"},
    "PSR": {"PSR Business", "PSR Residence", "PSR Address"},
    "Guarantor": {"Guarantor"},
}


def document_storage_root():
    return Path(os.environ.get("DOCUMENT_STORAGE_PATH", Path(__file__).resolve().parents[1] / "storage")).expanduser().resolve()


@app.get("/api/branches/{branch}/cases/{number}/documents")
def list_application_documents(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        return connection.execute(select(documents).where(
            documents.c.application_id == record["id"]
        ).order_by(documents.c.uploaded_at.desc())).mappings().all()


@app.post("/api/branches/{branch}/cases/{number}/documents", status_code=201)
async def upload_application_document(branch: int, number: str, user: Actor,
                                      category: str = Form(...), stage: str = Form(...),
                                      sub_stage: str = Form(...),
                                      file: UploadFile = File(...)):
    record = case_detail(branch, number, user)
    if stage not in {"Sales", "Pre-Ops", "Credit", "Pre-Sanction", "Sanction", "Post-Ops", "Disbursement", "QC", "PSR", "Guarantor"}:
        raise HTTPException(422, "Unknown document stage")
    if sub_stage not in DOCUMENT_SUBSTAGES[stage]:
        raise HTTPException(422, "Sub-stage does not belong to the selected stage")
    require_section_role(user, branch, "psr_business" if stage == "PSR" else "guarantor" if stage == "Guarantor" else {
        "Sales": "borrower", "Pre-Ops": "guarantor", "Credit": "deviation", "Pre-Sanction": "deviation",
        "Sanction": "deviation", "Post-Ops": "agreement", "Disbursement": "disbursement", "QC": "qc"
    }.get(stage, "borrower"))
    category = category.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,64}", category):
        raise HTTPException(422, "Document category format is invalid")
    mime_type = (file.content_type or "").lower()
    if mime_type not in ALLOWED_DOCUMENT_TYPES:
        raise HTTPException(415, "Only PDF, JPG, PNG and WEBP files are accepted")
    safe_name = Path(file.filename or "upload").name[:255]
    extension = Path(safe_name).suffix.lower()
    storage_key = f"{record['id']}/{uuid.uuid4().hex}{extension}"
    root = document_storage_root()
    target = (root / storage_key).resolve()
    if root not in target.parents:
        raise HTTPException(400, "Invalid storage path")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    try:
        with target.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_DOCUMENT_BYTES:
                    raise HTTPException(413, "Maximum file size is 15 MB")
                digest.update(chunk)
                output.write(chunk)
        if size == 0:
            raise HTTPException(422, "The uploaded file is empty")
        with target.open("rb") as uploaded:
            signature = uploaded.read(16)
        valid_signature = (
            (mime_type == "application/pdf" and signature.startswith(b"%PDF-")) or
            (mime_type == "image/jpeg" and signature.startswith(b"\xff\xd8\xff")) or
            (mime_type == "image/png" and signature.startswith(b"\x89PNG\r\n\x1a\n")) or
            (mime_type == "image/webp" and signature.startswith(b"RIFF") and signature[8:12] == b"WEBP")
        )
        if not valid_signature:
            raise HTTPException(415, "File content does not match the selected document type")
        documents = table("los", "application_documents")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            inserted = connection.execute(documents.insert().values(
                application_id=record["id"], stage=stage, sub_stage=sub_stage, category=category, file_name=safe_name,
                storage_key=storage_key, mime_type=mime_type, size_bytes=size, sha256=digest.hexdigest(),
                review_status="PENDING", uploaded_by=user, uploaded_at=now,
            ))
            doc_id = inserted.inserted_primary_key[0]
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    with database("los").connect() as connection:
        return connection.execute(select(documents).where(documents.c.id == doc_id)).mappings().one()


@app.get("/api/branches/{branch}/cases/{number}/documents/{document_id}/download")
def download_application_document(branch: int, number: str, document_id: int, user: Actor):
    record = case_detail(branch, number, user)
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        doc = connection.execute(select(documents).where(
            documents.c.id == document_id, documents.c.application_id == record["id"]
        )).mappings().one_or_none()
    if doc is None:
        raise HTTPException(404, "Document not found")
    root = document_storage_root()
    path = (root / doc["storage_key"]).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, "Stored document is missing")
    return FileResponse(path, media_type=doc["mime_type"], filename=doc["file_name"],
                        content_disposition_type="inline", headers={"X-Content-Type-Options": "nosniff"})


class DocumentReviewInput(BaseModel):
    review_status: str = Field(pattern="^(VERIFIED|REJECTED)$")
    remarks: str | None = Field(default=None, max_length=500)


@app.patch("/api/branches/{branch}/cases/{number}/documents/{document_id}")
def review_application_document(branch: int, number: str, document_id: int,
                               data: DocumentReviewInput, user: Actor):
    record = case_detail(branch, number, user)
    documents = table("los", "application_documents")
    with database("los").begin() as connection:
        doc = connection.execute(select(documents).where(
            documents.c.id == document_id, documents.c.application_id == record["id"]
        )).mappings().one_or_none()
        if doc is None:
            raise HTTPException(404, "Document not found")
        role_section = {"Pre-Ops": "guarantor", "Credit": "deviation", "Pre-Sanction": "deviation",
                        "Sanction": "deviation", "Post-Ops": "agreement", "Disbursement": "disbursement", "QC": "qc"}.get(doc["stage"], "guarantor")
        require_section_role(user, branch, role_section)
        connection.execute(documents.update().where(documents.c.id == document_id).values(
            review_status=data.review_status, reviewed_by=user,
            reviewed_at=datetime.now(timezone.utc).replace(tzinfo=None), review_remarks=data.remarks,
        ))
    return {"review_status": data.review_status}


class ApplicationQueryInput(BaseModel):
    subject: str = Field(min_length=2, max_length=160)
    query_text: str = Field(min_length=2, max_length=2000)
    assigned_role: str = Field(pattern="^(SM|BM|PREOPS|CREDIT|PRESANCTION|SANCTION|POSTOPS|DISBURSEMENT|QC)$")


@app.get("/api/branches/{branch}/cases/{number}/queries")
def list_application_queries(branch: int, number: str, user: Actor):
    record = case_detail(branch, number, user)
    queries = table("los", "application_queries")
    with database("los").connect() as connection:
        return connection.execute(select(queries).where(
            queries.c.application_id == record["id"]
        ).order_by(queries.c.id.desc())).mappings().all()


@app.post("/api/branches/{branch}/cases/{number}/queries", status_code=201)
def raise_application_query(branch: int, number: str, data: ApplicationQueryInput, user: Actor):
    record = case_detail(branch, number, user)
    branch_access(user, branch)
    assignments, role_table = table("identity", "user_branch_roles"), table("identity", "roles")
    with database("identity").connect() as connection:
        available = connection.scalar(select(role_table.c.code).select_from(
            assignments.join(role_table, assignments.c.role_id == role_table.c.id)
        ).where(assignments.c.branch_id == branch, role_table.c.code == data.assigned_role))
    if not available:
        raise HTTPException(422, "Assigned role is unavailable")
    queries = table("los", "application_queries")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        result = connection.execute(queries.insert().values(
            application_id=record["id"], subject=data.subject.strip(), query_text=data.query_text.strip(),
            raised_by=user, assigned_role=data.assigned_role, status="OPEN", created_at=now, updated_at=now,
        ))
        return connection.execute(select(queries).where(queries.c.id == result.inserted_primary_key[0])).mappings().one()


class ApplicationQueryResponse(BaseModel):
    response_text: str = Field(min_length=2, max_length=2000)
    close_query: bool = True


@app.post("/api/branches/{branch}/cases/{number}/queries/{query_id}/respond")
def respond_application_query(branch: int, number: str, query_id: int,
                              data: ApplicationQueryResponse, user: Actor):
    record = case_detail(branch, number, user)
    queries = table("los", "application_queries")
    with database("los").begin() as connection:
        query = connection.execute(select(queries).where(
            queries.c.id == query_id, queries.c.application_id == record["id"]
        )).mappings().one_or_none()
        if query is None:
            raise HTTPException(404, "Query not found")
        branch_access(user, branch, {query["assigned_role"], "BM", "SUPER_ADMIN"})
        connection.execute(queries.update().where(queries.c.id == query_id).values(
            response_text=data.response_text.strip(), responded_by=user,
            status="CLOSED" if data.close_query else "OPEN",
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        ))
    return {"status": "CLOSED" if data.close_query else "OPEN"}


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


class WorkflowActionInput(BaseModel):
    remarks: str = Field(min_length=2, max_length=500)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    reference: str | None = Field(default=None, max_length=100)
    confirmed: bool = False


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
            existing = connection.execute(select(requirement.c.product_fields).where(
                requirement.c.application_id == record["id"]
            )).scalar_one() or {}
            connection.execute(requirement.update().where(
                requirement.c.application_id == record["id"]
            ).values(product_fields={**existing,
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


@app.post("/api/branches/{branch}/cases/{number}/workflow-action")
def application_workflow_action(branch: int, number: str, data: WorkflowActionInput,
                                action: str, user: Actor):
    record = case_detail(branch, number, user)
    roles = {"postops_complete": "POSTOPS", "disburse": "DISBURSEMENT",
             "qc_complete": "QC", "qc_rework": "QC"}
    role = roles.get(action)
    if role is None:
        raise HTTPException(422, "Unknown workflow action")
    branch_access(user, branch, {role})
    remarks = data.remarks.strip()
    if len(remarks) < 2:
        raise HTTPException(422, "Enter action remarks")

    sections, documents, requirement = (table("los", name) for name in (
        "application_sections", "application_documents", "loan_requirement"
    ))
    with database("los").connect() as connection:
        saved_sections = {row["section_code"]: row for row in connection.execute(
            select(sections).where(sections.c.application_id == record["id"])
        ).mappings().all()}
        verified_documents = connection.execute(select(documents.c.category).where(
            documents.c.application_id == record["id"],
            documents.c.review_status == "VERIFIED",
        )).scalars().all()
        loan = connection.execute(select(requirement).where(
            requirement.c.application_id == record["id"]
        )).mappings().one()
    product_fields = loan["product_fields"] or {}
    sanctioned_amount = Decimal(str(product_fields.get("sanctioned_amount", record["requested_amount"])))

    if action == "postops_complete":
        if record["stage"] != "Post-Ops" or record["status"] != "Approved":
            raise HTTPException(409, "Application is not ready for Post-Ops clearance")
        agreement = saved_sections.get("agreement")
        if not agreement or agreement["completion_status"] != "COMPLETE":
            raise HTTPException(409, "Complete the agreement and KFS checklist first")
        if not {"agreement", "kfs"}.issubset(set(verified_documents)):
            raise HTTPException(409, "Upload and verify the agreement and KFS documents")
        if not data.confirmed:
            raise HTTPException(409, "Confirm that customer eSign or the approved manual signing evidence is verified")
        move_case(record, user, "Post-Ops", "Approved", "Disbursement", "Disbursement Request",
                  "Ready for Disbursement", remarks)
        return {"stage": "Disbursement", "status": "Ready for Disbursement"}

    if action == "disburse":
        if record["stage"] != "Disbursement" or record["status"] != "Ready for Disbursement":
            raise HTTPException(409, "Application is not ready for disbursement")
        if data.amount is None or not data.reference or not data.reference.strip():
            raise HTTPException(422, "Enter the disbursed amount and transaction reference")
        if data.amount > sanctioned_amount:
            raise HTTPException(422, "Disbursed amount cannot exceed the sanctioned amount")
        disbursement = saved_sections.get("disbursement", {})
        payload = dict(disbursement.get("payload", {}))
        payload.update({"amount": str(data.amount), "reference": data.reference.strip(), "remarks": remarks,
                        "recorded_by": user, "recorded_at": datetime.now(timezone.utc).isoformat()})
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = saved_sections.get("disbursement")
            values = {"payload": payload, "completion_status": "COMPLETE", "updated_by": user, "updated_at": now}
            if current:
                connection.execute(sections.update().where(sections.c.id == current["id"]).values(**values))
            else:
                connection.execute(sections.insert().values(application_id=record["id"],
                    section_code="disbursement", **values))
        move_case(record, user, "Disbursement", "Ready for Disbursement", "QC", "Quality Check",
                  "Disbursed", remarks)
        return {"stage": "QC", "status": "Disbursed"}

    if action == "qc_complete":
        if record["stage"] != "QC" or record["status"] != "Disbursed":
            raise HTTPException(409, "Only a disbursed application can pass QC")
        if not {"agreement", "kfs"}.issubset(set(verified_documents)):
            raise HTTPException(409, "Agreement and KFS documents must be verified before QC")
        qc = saved_sections.get("qc")
        if not qc or qc["completion_status"] != "COMPLETE":
            raise HTTPException(409, "Complete the QC checklist before passing the application")
        move_case(record, user, "QC", "Disbursed", "QC", "Completed", "Completed", remarks)
        return {"stage": "QC", "status": "Completed"}

    if record["stage"] != "QC" or record["status"] != "Disbursed":
        raise HTTPException(409, "Only a disbursed application can be returned from QC")
    move_case(record, user, "QC", "Disbursed", "Post-Ops", "Pre-disbursement Clearance",
              "Rework Required", remarks)
    return {"stage": "Post-Ops", "status": "Rework Required"}
