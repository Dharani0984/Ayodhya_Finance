import hashlib
import hmac
import json
import os
import secrets
import re
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import Path
from dotenv import load_dotenv
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Cookie, Depends, FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import MetaData, Table, create_engine, func, select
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
        users.c.id == user_id, users.c.status == "active", roles.c.status == "active"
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
    if user and user.get("exit_date") and user["exit_date"] <= datetime.now(ZoneInfo("Asia/Kolkata")).date():
        with database("identity").begin() as connection:
            connection.execute(users.update().where(users.c.id == user["id"]).values(status="inactive"))
        raise HTTPException(401, "Employee exit date has passed; login is deactivated")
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
        "full_name": user.get("full_name") if hasattr(user, "get") else user["full_name"],
        "policy_admin": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER", "POLICY_APPROVER"} for row in access),
        "can_edit_policy": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"} for row in access),
        "can_approve_policy": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"} for row in access),
        "stage_roles": [[row["branch_id"], row["code"]] for row in access],
        "review_roles": [[row["branch_id"], row["code"]] for row in access if row["code"] in {"CREDIT", "PRESANCTION", "SANCTION"}],
        "branches": sorted({row["branch_id"] for row in access}),
        "access_admin": any(row["code"] in {"SUPER_ADMIN", "ADMIN"} for row in access),
        "entry_branches": sorted({row["branch_id"] for row in access if row["code"] in {"SM", "BM"}}),
        "preops_branches": sorted({row["branch_id"] for row in access if row["code"] == "PREOPS"}),
    }


def actor(ay_session: Annotated[str | None, Cookie()] = None):
    if not ay_session:
        raise HTTPException(401, "Sign in required")
    try:
        user_id = int(jwt.decode(ay_session, secret(), algorithms=["HS256"], options={
            "require": ["exp", "sub"]
        })["sub"])
        users = table("identity", "users")
        with database("identity").begin() as connection:
            user = connection.execute(select(users.c.status, users.c.exit_date).where(users.c.id == user_id)).mappings().one_or_none()
            if not user or user["status"] != "active":
                raise HTTPException(401, "Employee account is inactive")
            if user["exit_date"] and user["exit_date"] <= datetime.now(ZoneInfo("Asia/Kolkata")).date():
                connection.execute(users.update().where(users.c.id == user_id).values(status="inactive"))
                raise HTTPException(401, "Employee exit date has passed; login is deactivated")
        return user_id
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
    branches = table("identity", "branches")
    with database("identity").connect() as connection:
        branch_row = connection.execute(select(branches).where(branches.c.id == branch)).mappings().one_or_none()
    local_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    if (branch_row is None or branch_row["status"] != "active" or branch_row["deleted_at"] is not None
        or (branch_row["effective_from"] and branch_row["effective_from"] > local_today)
        or (branch_row["effective_to"] and branch_row["effective_to"] < local_today)):
        raise HTTPException(403, "Branch is inactive or outside its effective dates")
    for assignment in identify(user, branch):
        if allowed is None or assignment["code"] in allowed:
            return assignment
    raise HTTPException(403, "Branch or action access denied")


def require_access_admin(user, branch):
    branch_access(user, branch, {"SUPER_ADMIN"})


def require_super_admin(user):
    if not any(row["code"] == "SUPER_ADMIN" for row in identify(user)):
        raise HTTPException(403, "Super Admin access required")


def require_master_role(user, allowed):
    if not {row["code"] for row in identify(user)}.intersection(allowed):
        raise HTTPException(403, "Product master access denied")


WORKFLOW_STAGE_SUBSTAGES = {
    "Sales": {"Lead Registration", "Application Entry", "PSR Upload", "Sales Submission"},
    "Pre-Ops": {"KYC Verification", "Document Scrutiny", "Query Clearance"},
    "Credit": {"Credit Allocation", "Credit Appraisal", "Deviation Review", "Credit Recommendation"},
    "Pre-Sanction": {"Conditions Review", "Pre-Sanction Credit"},
    "Sanction": {"Sanction Decision", "Generate Sanction Order"},
    "Post-Ops": {"Agreement and KFS Verification", "eSign", "Pre-disbursement Clearance"},
    "Disbursement": {"Disbursement Request", "Disbursement Approval", "Disbursement"},
    "QC": {"Quality Check", "Completed", "Rework"},
}
WORKFLOW_MENU_SCREENS = {
    "Borrower", "Guarantor", "PSR", "Bureau", "Bank summary", "Deviation", "Query",
    "Stage", "Financial", "Agreement", "Disbursement", "QC", "Rejected Docs", "TAT", "Custom",
}
WORKFLOW_MENU_CATALOG = [
    {"code": "borrower", "label": "Borrower", "screen_key": "Borrower"},
    {"code": "guarantor", "label": "Guarantor", "screen_key": "Guarantor"},
    {"code": "psr", "label": "PSR", "screen_key": "PSR", "submenus": [
        {"code": "business", "label": "Business"}, {"code": "residence", "label": "Residence"},
        {"code": "address", "label": "Address"}, {"code": "images", "label": "Images"}, {"code": "log", "label": "Log"},
    ]},
    {"code": "bureau", "label": "Bureau", "screen_key": "Bureau"},
    {"code": "bank_summary", "label": "Bank summary", "screen_key": "Bank summary"},
    {"code": "deviation", "label": "Deviation", "screen_key": "Deviation"},
    {"code": "query", "label": "Query", "screen_key": "Query"},
    {"code": "stage", "label": "Stage", "screen_key": "Stage"},
    {"code": "financial", "label": "Financial", "screen_key": "Financial"},
    {"code": "agreement", "label": "Agreement", "screen_key": "Agreement"},
    {"code": "disbursement", "label": "Disbursement", "screen_key": "Disbursement"},
    {"code": "qc", "label": "QC", "screen_key": "QC"},
    {"code": "rejected_docs", "label": "Rejected Docs", "screen_key": "Rejected Docs"},
    {"code": "tat", "label": "TAT", "screen_key": "TAT"},
]


class WorkflowMasterUpdate(BaseModel):
    configuration: dict[str, object]


def validate_workflow_master(configuration):
    stages = configuration.get("stages") if isinstance(configuration, dict) else None
    if not isinstance(stages, list) or len(stages) != len(WORKFLOW_STAGE_SUBSTAGES):
        raise HTTPException(422, "Workflow master must include all eight supported stages")
    custom_menus = configuration.get("custom_menus", [])
    if not isinstance(custom_menus, list) or len(custom_menus) > 40:
        raise HTTPException(422, "Custom menu catalog must contain at most 40 entries")
    custom_codes = set()
    for custom in custom_menus:
        if not isinstance(custom, dict):
            raise HTTPException(422, "Each custom menu must be an object")
        code = custom.get("code")
        if not isinstance(code, str) or not re.fullmatch(r"custom_[a-z0-9_]{1,25}", code) or code in custom_codes:
            raise HTTPException(422, "Custom menu codes must be unique custom_ identifiers")
        custom_codes.add(code)
        if not isinstance(custom.get("label"), str) or not custom["label"].strip() or len(custom["label"]) > 80:
            raise HTTPException(422, f"Custom menu {code} needs a display label up to 80 characters")
    stage_codes = set()
    for stage in stages:
        if not isinstance(stage, dict):
            raise HTTPException(422, "Each workflow stage must be an object")
        code = stage.get("code")
        label = stage.get("label")
        if not isinstance(code, str) or code not in WORKFLOW_STAGE_SUBSTAGES or code in stage_codes:
            raise HTTPException(422, "Workflow stage codes must be unique supported stage codes")
        stage_codes.add(code)
        if not isinstance(label, str) or not label.strip() or len(label) > 80:
            raise HTTPException(422, f"Stage {code} needs a display label up to 80 characters")
        if (not isinstance(stage.get("sort_order"), int) or stage["sort_order"] < 1
                or stage.get("active") is not True):
            raise HTTPException(422, f"Supported stage {code} must remain active and have a valid order")
        sub_stages = stage.get("sub_stages")
        if (not isinstance(sub_stages, list) or not 1 <= len(sub_stages) <= 30
                or any(not isinstance(item, str) or not item.strip() or len(item) > 64 for item in sub_stages)
                or len({item.strip().casefold() for item in sub_stages}) != len(sub_stages)):
            raise HTTPException(422, f"Stage {code} needs 1–30 unique sub-stage names up to 64 characters")
        entry_substage = stage.get("entry_substage")
        if not isinstance(entry_substage, str) or entry_substage not in sub_stages:
            raise HTTPException(422, f"Stage {code} entry sub-stage must be in its sub-stage list")
        outcomes = stage.get("outcome_substages", {})
        expected_outcomes = {"Sanction": {"declined"}, "Post-Ops": {"rework"}, "QC": {"completed"}}.get(code, set())
        if (not isinstance(outcomes, dict) or set(outcomes) != expected_outcomes
                or any(not isinstance(value, str) or value not in sub_stages for value in outcomes.values())):
            raise HTTPException(422, f"Stage {code} needs valid configured sub-stages for its workflow outcomes")
        menus = stage.get("menus")
        if not isinstance(menus, list) or len(menus) > 30:
            raise HTTPException(422, f"Stage {code} must have a valid menu list")
        menu_codes = set()
        menu_screens = set()
        active_screens = set()
        for menu in menus:
            if not isinstance(menu, dict):
                raise HTTPException(422, f"Each menu in {code} must be an object")
            menu_code, screen = menu.get("code"), menu.get("screen_key")
            if not isinstance(menu_code, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", menu_code) or menu_code in menu_codes:
                raise HTTPException(422, f"Menu codes in {code} must be unique lowercase identifiers")
            menu_codes.add(menu_code)
            if not isinstance(screen, str) or screen not in WORKFLOW_MENU_SCREENS:
                raise HTTPException(422, f"Menu {menu_code} uses an unsupported screen")
            if screen == "Custom" and menu_code not in custom_codes:
                raise HTTPException(422, f"Custom menu {menu_code} must exist in the master catalog")
            screen_identity = menu_code if screen == "Custom" else screen
            if screen_identity in menu_screens:
                raise HTTPException(422, f"Stage {code} cannot assign the same screen more than once")
            menu_screens.add(screen_identity)
            if not isinstance(menu.get("label"), str) or not menu["label"].strip() or len(menu["label"]) > 80:
                raise HTTPException(422, f"Menu {menu_code} needs a display label up to 80 characters")
            if not isinstance(menu.get("sort_order"), int) or menu["sort_order"] < 1 or not isinstance(menu.get("active"), bool):
                raise HTTPException(422, f"Menu {menu_code} needs a valid order and active flag")
            if menu["active"]:
                active_screens.add(screen)
            submenus = menu.get("submenus", [])
            if not isinstance(submenus, list) or len(submenus) > 30:
                raise HTTPException(422, f"Menu {menu_code} must have a valid sub-menu list")
            submenu_codes = set()
            active_submenu_codes = set()
            for submenu in submenus:
                if not isinstance(submenu, dict):
                    raise HTTPException(422, f"Sub-menus in {menu_code} must be objects")
                subcode = submenu.get("code")
                if not isinstance(subcode, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", subcode) or subcode in submenu_codes:
                    raise HTTPException(422, f"Sub-menu codes in {menu_code} must be unique lowercase identifiers")
                if screen == "Custom" and not re.fullmatch(r"[a-z][a-z0-9_]{1,14}", subcode):
                    raise HTTPException(422, f"Custom sub-menu code {subcode} is too long")
                submenu_codes.add(subcode)
                if not isinstance(submenu.get("active"), bool):
                    raise HTTPException(422, f"Sub-menu {subcode} needs a valid active flag")
                if submenu["active"]: active_submenu_codes.add(subcode)
                if not isinstance(submenu.get("label"), str) or not submenu["label"].strip() or len(submenu["label"]) > 80:
                    raise HTTPException(422, f"Sub-menu {subcode} needs a display label up to 80 characters")
                if not isinstance(submenu.get("sort_order"), int) or submenu["sort_order"] < 1 or not isinstance(submenu.get("active"), bool):
                    raise HTTPException(422, f"Sub-menu {subcode} needs a valid order and active flag")
                if screen == "Custom":
                    fields = submenu.get("fields", [])
                    if not isinstance(fields, list) or len(fields) > 40:
                        raise HTTPException(422, f"Sub-menu {subcode} can define at most 40 fields")
                    field_codes = set()
                    for field in fields:
                        if not isinstance(field, dict):
                            raise HTTPException(422, f"Fields in {subcode} must be objects")
                        key = field.get("key")
                        if not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", key) or key in field_codes:
                            raise HTTPException(422, f"Fields in {subcode} need unique lowercase identifiers")
                        field_codes.add(key)
                        if not isinstance(field.get("label"), str) or not field["label"].strip() or len(field["label"]) > 100:
                            raise HTTPException(422, f"Field {key} needs a label up to 100 characters")
                        if field.get("type", "text") not in {"text", "number", "date", "textarea"}:
                            raise HTTPException(422, f"Field {key} has an unsupported type")
                        if not isinstance(field.get("required", False), bool):
                            raise HTTPException(422, f"Field {key} required must be true or false")
            if screen == "PSR" and not {"business", "residence", "address"}.issubset(active_submenu_codes):
                raise HTTPException(422, "PSR must keep Business, Residence and Address sections assigned")
        if "Stage" not in active_screens:
            raise HTTPException(422, f"Stage navigation must remain assigned to {code}")
    if stage_codes != set(WORKFLOW_STAGE_SUBSTAGES):
        raise HTTPException(422, "All supported workflow stages are required")


def workflow_stage_config(code):
    """Read the live stage setup so the Super Admin master controls transition labels."""
    master = table("los", "workflow_master")
    with database("los").connect() as connection:
        configuration = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none()
    if not configuration:
        raise HTTPException(503, "Workflow master has not been initialized; apply LOS database migrations")
    return next((stage for stage in configuration.get("stages", []) if stage.get("code") == code), None)


def workflow_substage(code, outcome=None):
    stage = workflow_stage_config(code)
    if stage is None:
        raise HTTPException(503, f"Workflow stage {code} is missing from the workflow master")
    return stage.get("outcome_substages", {}).get(outcome) if outcome else stage["entry_substage"]


def custom_application_field(record, section_code):
    """Find an active custom menu sub-menu assigned to the application's current stage."""
    stage = workflow_stage_config(record["stage"])
    if stage is None:
        return None
    for menu in stage.get("menus", []):
        if menu.get("screen_key") != "Custom" or not menu.get("active"):
            continue
        for submenu in menu.get("submenus", []):
            expected = f"custom_{menu['code'][7:]}_{submenu['code']}"
            if expected == section_code and submenu.get("active"):
                return menu, submenu
    return None


@app.get("/api/workflow-master")
def get_workflow_master(user: Actor):
    master = table("los", "workflow_master")
    with database("los").connect() as connection:
        row = connection.execute(select(master).where(master.c.id == 1)).mappings().one_or_none()
    if row is None:
        raise HTTPException(503, "Workflow master has not been initialized; apply LOS database migrations")
    custom_catalog = [{"code": item["code"], "label": item["label"], "screen_key": "Custom", "custom": True}
                      for item in (row["configuration"].get("custom_menus", []) or [])]
    return {"configuration": row["configuration"], "menu_catalog": WORKFLOW_MENU_CATALOG + custom_catalog, "revision": row["revision"],
            "can_edit": any(item["code"] == "SUPER_ADMIN" for item in identify(user))}


@app.put("/api/workflow-master")
def save_workflow_master(data: WorkflowMasterUpdate, user: Actor):
    require_super_admin(user)
    validate_workflow_master(data.configuration)
    master = table("los", "workflow_master")
    with database("los").begin() as connection:
        row = connection.execute(select(master).where(master.c.id == 1)).mappings().one_or_none()
        if row is None:
            raise HTTPException(503, "Workflow master has not been initialized; apply LOS database migrations")
        summary = table("los", "los_summary")
        live_cases = connection.execute(select(summary.c.stage, summary.c.sub_stage).distinct()).all()
        requested_stages = {stage["code"]: stage for stage in data.configuration["stages"]}
        stranded = sorted({
            f"{stage}: {substage}" for stage, substage in live_cases
            if stage in requested_stages and substage not in requested_stages[stage]["sub_stages"]
        })
        if stranded:
            raise HTTPException(409, "Keep sub-stages currently used by applications, or move those applications first: "
                                + ", ".join(stranded[:8]))
        revision = row["revision"] + 1
        connection.execute(master.update().where(master.c.id == 1).values(
            configuration=data.configuration, revision=revision, updated_by=user,
            updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
        ))
    custom_catalog = [{"code": item["code"], "label": item["label"], "screen_key": "Custom", "custom": True}
                      for item in (data.configuration.get("custom_menus", []) or [])]
    return {"configuration": data.configuration, "menu_catalog": WORKFLOW_MENU_CATALOG + custom_catalog, "revision": revision}


class ProductVersionInput(BaseModel):
    product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
    sub_product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
    configuration: dict[str, object]


class ProductConfigurationUpdate(BaseModel):
    configuration: dict[str, object]


def validate_product_configuration(configuration, publish=False):
    fields = configuration.get("fields", [])
    if not isinstance(fields, list):
        raise HTTPException(422, "Product fields must be a list")
    allowed_types = {"text", "textarea", "number", "select", "date", "tel", "email"}
    seen = set()
    for item in fields:
        if not isinstance(item, dict) or not isinstance(item.get("key"), str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", item["key"]):
            raise HTTPException(422, "Each product field needs a valid unique key")
        field_type = item.get("type", "text")
        if item["key"] in seen or not str(item.get("label", "")).strip() or not isinstance(field_type, str) or field_type not in allowed_types:
            raise HTTPException(422, "Product fields need unique keys, labels and supported types")
        seen.add(item["key"])
        if item.get("type") == "select" and (not isinstance(item.get("options"), list) or not item["options"]):
            raise HTTPException(422, f"Select field {item['key']} needs at least one option")
    documents = configuration.get("required_documents", [])
    sections = configuration.get("required_sections", [])
    if not isinstance(documents, list) or any(not re.fullmatch(r"[a-z0-9_-]{2,64}", str(x)) for x in documents):
        raise HTTPException(422, "Required document categories are invalid")
    valid_sections = set(SECTION_ROLES)
    if not isinstance(sections, list) or any(not isinstance(x, str) or x not in valid_sections for x in sections):
        raise HTTPException(422, "Required application sections are invalid")
    if publish:
        try:
            minimum = Decimal(str(configuration["min_amount"]))
            maximum = Decimal(str(configuration["max_amount"]))
            maximum_tenure = int(configuration["max_tenure_months"])
        except (KeyError, InvalidOperation, TypeError, ValueError):
            raise HTTPException(422, "Set minimum amount, maximum amount and maximum tenure before publishing")
        if not minimum.is_finite() or not maximum.is_finite() or minimum <= 0 or maximum < minimum or maximum_tenure < 1:
            raise HTTPException(422, "Published policy limits must be valid and internally consistent")
        if configuration.get("policy_limits_pending") is not False:
            raise HTTPException(422, "Confirm that the product policy limits are business-approved")
        if configuration.get("workflow_requirements_pending_business_approval") is not False:
            raise HTTPException(422, "Confirm that required sections and document rules are business-approved")


@app.get("/api/product-versions")
def list_product_versions(user: Actor):
    products = table("los", "product_versions")
    is_admin = any(row["code"] == "SUPER_ADMIN" for row in identify(user))
    query = select(products).order_by(products.c.product_code, products.c.sub_product_code, products.c.version.desc())
    if not is_admin:
        query = query.where(products.c.published_at.is_not(None), products.c.is_active.is_(True),
                            products.c.approval_status == "APPROVED")
    with database("los").connect() as connection:
        return {"items": [dict(row) for row in connection.execute(query).mappings().all()], "can_edit": is_admin}


@app.post("/api/product-versions", status_code=201)
def create_product_version(data: ProductVersionInput, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_MAKER"})
    validate_product_configuration(data.configuration)
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        latest = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == data.product_code,
            products.c.sub_product_code == data.sub_product_code,
        )) or 0
        result = connection.execute(products.insert().values(
            product_code=data.product_code, sub_product_code=data.sub_product_code,
            version=latest + 1, configuration=data.configuration, published_at=None,
            approval_status="DRAFT_PENDING_APPROVAL", created_by=user,
        ))
        return dict(connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one())


@app.post("/api/product-versions/{version_id}/draft", status_code=201)
def clone_product_version(version_id: int, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_MAKER"})
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        source = connection.execute(select(products).where(products.c.id == version_id)).mappings().one_or_none()
        if source is None:
            raise HTTPException(404, "Product version not found")
        latest = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == source["product_code"],
            products.c.sub_product_code == source["sub_product_code"],
        )) or source["version"]
        result = connection.execute(products.insert().values(
            product_code=source["product_code"], sub_product_code=source["sub_product_code"],
            version=latest + 1, configuration=dict(source["configuration"]), published_at=None,
            product_name=source["product_name"], category=source["category"], rate_min_pa=source["rate_min_pa"],
            rate_max_pa=source["rate_max_pa"], interest_min_per_100_month=source["interest_min_per_100_month"],
            interest_max_per_100_month=source["interest_max_per_100_month"], amount_min=source["amount_min"],
            amount_max=source["amount_max"], tenure_min=source["tenure_min"], tenure_max=source["tenure_max"],
            tenure_unit=source["tenure_unit"], tenure_min_unit=source["tenure_min_unit"],
            tenure_max_unit=source["tenure_max_unit"], tenure_type=source["tenure_type"],
            repayment_type=source["repayment_type"], approval_status="DRAFT_PENDING_APPROVAL",
            effective_from=source["effective_from"], effective_to=source["effective_to"],
            created_by=user, is_active=True,
        ))
        return dict(connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one())


@app.put("/api/product-versions/{version_id}")
def update_product_version(version_id: int, data: ProductConfigurationUpdate, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_MAKER"})
    validate_product_configuration(data.configuration)
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        source = connection.execute(select(products).where(
            products.c.id == version_id, products.c.published_at.is_(None)
        )).mappings().one_or_none()
        if source is None:
            raise HTTPException(409, "Only an unpublished product draft can be edited")
        version = connection.scalar(select(func.max(products.c.version)).where(
            products.c.product_code == source["product_code"],
            products.c.sub_product_code == source["sub_product_code"],
        )) or source["version"]
        values = {key: source[key] for key in (
            "product_code", "sub_product_code", "product_name", "category", "rate_min_pa", "rate_max_pa",
            "interest_min_per_100_month", "interest_max_per_100_month", "amount_min", "amount_max",
            "tenure_min", "tenure_max", "tenure_unit", "tenure_min_unit", "tenure_max_unit",
            "tenure_type", "repayment_type", "effective_from", "effective_to", "is_active",
        )}
        values.update(version=version + 1, configuration=data.configuration, published_at=None,
            approval_status="DRAFT_PENDING_APPROVAL", created_by=user, approved_by=None, approved_at=None,
            decision_reason="Legacy product form edit",)
        result = connection.execute(products.insert().values(**values))
        connection.execute(products.update().where(products.c.id == version_id,
            products.c.approval_status == "DRAFT_PENDING_APPROVAL").values(approval_status="SUPERSEDED"))
        return dict(connection.execute(select(products).where(products.c.id == result.inserted_primary_key[0])).mappings().one())


@app.post("/api/product-versions/{version_id}/publish")
def publish_product_version(version_id: int, user: Actor):
    require_master_role(user, {"SUPER_ADMIN", "POLICY_APPROVER"})
    products = table("los", "product_versions")
    with database("los").begin() as connection:
        product = connection.execute(select(products).where(
            products.c.id == version_id, products.c.published_at.is_(None)
        )).mappings().one_or_none()
        if product is None:
            raise HTTPException(404, "Unpublished product draft not found")
        if product["created_by"] is not None and product["created_by"] == user:
            raise HTTPException(409, "Maker and checker must be different employees")
        validate_product_configuration(product["configuration"], publish=True)
        if any(product[key] is None for key in ("category", "rate_min_pa", "rate_max_pa", "amount_min", "amount_max", "repayment_type")):
            raise HTTPException(422, "Complete the product master before approval")
        charge_map, charges = table("los", "product_charge_mappings"), table("los", "charge_versions")
        document_map, documents = table("los", "product_document_mappings"), table("los", "document_checklist_versions")
        charge_statuses = connection.execute(select(charges.c.status).select_from(
            charge_map.join(charges, charges.c.id == charge_map.c.charge_version_id)
        ).where(charge_map.c.product_version_id == version_id, charge_map.c.is_applicable.is_(True))).scalars().all()
        document_statuses = connection.execute(select(documents.c.status).select_from(
            document_map.join(documents, documents.c.id == document_map.c.document_version_id)
        ).where(document_map.c.product_version_id == version_id)).scalars().all()
        if not charge_statuses or any(status != "APPROVED" for status in charge_statuses):
            raise HTTPException(409, "Map at least one approved charge; every applicable charge must be approved")
        if not document_statuses or any(status != "APPROVED" for status in document_statuses):
            raise HTTPException(409, "Map at least one approved document checklist item; mapped documents must be approved")
        stamp = datetime.now(timezone.utc).replace(tzinfo=None)
        configuration = dict(product["configuration"] or {})
        configuration["policy_limits_pending"] = False
        configuration["workflow_requirements_pending_business_approval"] = False
        connection.execute(products.update().where(products.c.id == version_id).values(
            published_at=stamp, approval_status="APPROVED", approved_by=user, approved_at=stamp,
            configuration=configuration
        ))
        return dict(connection.execute(select(products).where(products.c.id == version_id)).mappings().one())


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


def require_no_open_queries(application_id, stage_name):
    queries = table("los", "application_queries")
    with database("los").connect() as connection:
        count = connection.scalar(select(func.count()).select_from(queries).where(
            queries.c.application_id == application_id, queries.c.status == "OPEN"
        ))
    if count:
        raise HTTPException(409, f"Resolve {count} open application quer{'y' if count == 1 else 'ies'} before {stage_name}")


def require_verified_documents(application_id, required_categories, message):
    if not required_categories:
        return
    documents = table("los", "application_documents")
    with database("los").connect() as connection:
        verified = set(connection.execute(select(documents.c.category).where(
            documents.c.application_id == application_id, documents.c.review_status == "VERIFIED"
        )).scalars().all())
    missing = sorted(set(required_categories) - verified)
    if missing:
        raise HTTPException(409, f"{message}: {', '.join(missing)}")


def validate_product_fields(configuration, submitted, require_required=False):
    definitions = {field["key"]: field for field in (configuration or {}).get("fields", [])
                   if isinstance(field, dict) and field.get("key")}
    unknown = set(submitted) - set(definitions)
    if unknown:
        raise HTTPException(422, "Unknown product fields: " + ", ".join(sorted(unknown)))
    for key, definition in definitions.items():
        value = submitted.get(key)
        empty = value is None or not str(value).strip()
        if empty:
            if require_required and definition.get("required"):
                raise HTTPException(422, f"{definition.get('label', key)} is required")
            continue
        kind = definition.get("type", "text")
        if kind == "number":
            try:
                number = Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError):
                raise HTTPException(422, f"{definition.get('label', key)} must be a number")
            if not number.is_finite():
                raise HTTPException(422, f"{definition.get('label', key)} must be a finite number")
            if definition.get("min") is not None and number < Decimal(str(definition["min"])):
                raise HTTPException(422, f"{definition.get('label', key)} is below the allowed minimum")
            if definition.get("max") is not None and number > Decimal(str(definition["max"])):
                raise HTTPException(422, f"{definition.get('label', key)} exceeds the allowed maximum")
        elif kind == "select" and value not in definition.get("options", []):
            raise HTTPException(422, f"Choose a valid option for {definition.get('label', key)}")
        elif kind not in {"text", "textarea", "date", "tel", "email"}:
            raise HTTPException(422, f"Product field {key} has an unsupported type")
        if kind in {"text", "textarea", "date", "tel", "email"} and definition.get("max_length") is not None:
            if len(str(value)) > int(definition["max_length"]):
                raise HTTPException(422, f"{definition.get('label', key)} is too long")


def require_complete_sections(application_id, required_codes):
    if not required_codes:
        return
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        saved = {row["section_code"] for row in connection.execute(select(
            sections.c.section_code
        ).where(sections.c.application_id == application_id,
                sections.c.section_code.in_(required_codes),
                sections.c.completion_status == "COMPLETE")).mappings().all()}
    missing = [code for code in required_codes if code not in saved]
    if missing:
        raise HTTPException(409, "Complete these product-required application sections first: " + ", ".join(missing))


def require_approved_product_policy(record):
    configuration = record.get("configuration") or {}
    if configuration.get("policy_limits_pending") is not False:
        raise HTTPException(409, "Super Admin must publish business-approved product limits before workflow progression")
    if configuration.get("workflow_requirements_pending_business_approval") is not False:
        raise HTTPException(409, "Super Admin must publish business-approved document and section rules before workflow progression")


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
        versions = connection.execute(select(products).where(products.c.published_at.is_not(None),
            products.c.approval_status == "APPROVED")).mappings().all()
    latest = {}
    for version in versions:
        configuration = version["configuration"] or {}
        if configuration.get("policy_limits_pending") is not False or configuration.get("workflow_requirements_pending_business_approval") is not False:
            continue
        key = (version["product_code"], version["sub_product_code"])
        if key not in latest or version["version"] > latest[key]["version"]:
            latest[key] = version
    available = [row for row in latest.values() if row["is_active"]]
    return {"products": available}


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
                products.c.id == data.product_version_id, products.c.published_at.is_not(None),
                products.c.is_active.is_(True), products.c.approval_status == "APPROVED"
            )).mappings().one_or_none()
            if product is None:
                raise HTTPException(422, "Product version is unavailable")
            configuration = product["configuration"] or {}
            if configuration.get("policy_limits_pending") is not False or configuration.get("workflow_requirements_pending_business_approval") is not False:
                raise HTTPException(409, "This product is not open for application intake until its policy and workflow rules are approved")
            current_version = connection.scalar(select(func.max(products.c.version)).where(
                products.c.product_code == product["product_code"],
                products.c.sub_product_code == product["sub_product_code"],
                products.c.published_at.is_not(None),
            ))
            if product["version"] != current_version:
                raise HTTPException(409, "Select the latest published product version")
            limits = product["configuration"] or {}
            if not Decimal(str(limits.get("min_amount", 0))) <= data.amount <= Decimal(str(limits.get("max_amount", data.amount))):
                raise HTTPException(422, "Amount is outside product limits")
            if data.tenure_months > limits.get("max_tenure_months", data.tenure_months):
                raise HTTPException(422, "Tenure is outside product limits")
            validate_product_fields(limits, data.product_fields)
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
                application_id=key, stage="Sales", sub_stage=workflow_substage("Sales"),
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

SECTION_REQUIRED_FIELDS = {
    "borrower": ("full_name",), "loan_details": ("requested_amount", "tenure_months"),
    "guarantor": ("full_name", "mobile"),
    "psr_business": ("business_name", "business_address"),
    "psr_residence": ("residence_address",), "psr_address": ("address", "city", "pincode"),
    "deviation": ("deviation_type", "justification", "policy_reference", "decision"),
    "agreement": ("sanction_terms_verified", "kfs_verified", "consent_recorded", "esign_reference"),
    "disbursement": ("beneficiary_name", "bank_account_last_four", "ifsc", "payment_mode"),
    "qc": ("identity_verified", "loan_documents_verified", "disbursement_verified", "review_remarks"),
}
SECTION_WORKFLOW_STATES = {
    "borrower": {("Sales", "Draft")}, "loan_details": {("Sales", "Draft")},
    "product_details": {("Sales", "Draft"), ("Credit", "Pending Review")},
    "guarantor": {("Sales", "Draft"), ("Pre-Ops", "Submitted")},
    "psr_business": {("Sales", "Draft"), ("Pre-Ops", "Submitted")},
    "psr_residence": {("Sales", "Draft"), ("Pre-Ops", "Submitted")},
    "psr_address": {("Sales", "Draft"), ("Pre-Ops", "Submitted")},
    "bank_summary": {("Credit", "Pending Review"), ("Pre-Sanction", "Recommended")},
    "bureau": {("Credit", "Pending Review"), ("Pre-Sanction", "Recommended")},
    "deviation": {("Credit", "Pending Review"), ("Pre-Sanction", "Recommended")},
    "agreement": {("Post-Ops", "Approved"), ("Post-Ops", "Rework Required")},
    "disbursement": {("Disbursement", "Ready for Disbursement")},
    "qc": {("QC", "Disbursed")},
}


def require_section_role(user, branch, section_code):
    allowed = SECTION_ROLES.get(section_code)
    if allowed is None:
        raise HTTPException(404, "Unknown application section")
    return branch_access(user, branch, allowed)


def deviation_decision(application_id):
    sections = table("los", "application_sections")
    with database("los").connect() as connection:
        deviation = connection.execute(select(sections.c.payload, sections.c.completion_status).where(
            sections.c.application_id == application_id, sections.c.section_code == "deviation"
        )).mappings().one_or_none()
    if not deviation:
        return None
    payload = deviation["payload"] or {}
    if not str(payload.get("requested_exception", "")).strip():
        return None
    if deviation["completion_status"] != "COMPLETE" or payload.get("decision", "Pending") == "Pending":
        return "Pending"
    return payload.get("decision")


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
    custom_field = custom_application_field(record, section_code) if section_code.startswith("custom_") else None
    if section_code.startswith("custom_"):
        if custom_field is None:
            raise HTTPException(404, "Custom workflow section is not assigned to this stage")
        custom_roles = {"Sales": {"SM", "BM"}, "Pre-Ops": {"PREOPS"}, "Credit": {"CREDIT"},
                        "Pre-Sanction": {"PRESANCTION"}, "Sanction": {"SANCTION"},
                        "Post-Ops": {"POSTOPS"}, "Disbursement": {"DISBURSEMENT"}, "QC": {"QC"}}
        assignment = branch_access(user, branch, custom_roles[record["stage"]] | {"SUPER_ADMIN"})
        if record["status"] in {"Completed", "Declined"}:
            raise HTTPException(409, "Completed or declined applications are read-only")
        if not re.fullmatch(r"custom_[a-z0-9_]{1,41}", section_code):
            raise HTTPException(422, "Custom section code is invalid")
    else:
        assignment = require_section_role(user, branch, section_code)
    if not section_code.startswith("custom_") and (record["stage"], record["status"]) not in SECTION_WORKFLOW_STATES[section_code]:
        raise HTTPException(409, f"{section_code.replace('_', ' ').title()} cannot be edited at this workflow stage")
    if len(json.dumps(data.payload, ensure_ascii=False)) > 200_000:
        raise HTTPException(413, "Application section data exceeds 200 KB")
    payload = dict(data.payload)
    if data.completion_status == "COMPLETE":
        required = ([field["key"] for field in custom_field[1].get("fields", []) if field.get("required")]
                    if custom_field else SECTION_REQUIRED_FIELDS.get(section_code, ()))
        missing = [key for key in required if payload.get(key) is None or not str(payload[key]).strip()]
        if missing:
            raise HTTPException(422, "Complete these required fields: " + ", ".join(missing))
        if section_code == "deviation" and payload.get("decision") == "Declined" and not str(payload.get("decision_remarks", "")).strip():
            raise HTTPException(422, "Enter remarks when declining a deviation")
        if section_code == "agreement" and any(payload.get(key) != "Yes" for key in (
            "sanction_terms_verified", "kfs_verified", "consent_recorded"
        )):
            raise HTTPException(422, "Confirm sanction terms, KFS and customer consent before completing this section")
        if section_code == "qc" and any(payload.get(key) != "Yes" for key in (
            "identity_verified", "loan_documents_verified", "disbursement_verified"
        )):
            raise HTTPException(422, "All QC verification checks must be Yes")
    loan_update = None
    if section_code == "borrower":
        name = str(payload.get("full_name", record["customer_name"])).strip()
        if len(name) < 2:
            raise HTTPException(422, "Borrower full name is required")
        customer_type = str(payload.get("customer_type", record.get("customer_type") or "INDIVIDUAL"))
        if customer_type not in {"INDIVIDUAL", "BUSINESS"}:
            raise HTTPException(422, "Customer type must be INDIVIDUAL or BUSINESS")
        payload.update({"full_name": name, "customer_type": customer_type})
        borrower_update = {
            "full_name": name,
            "mobile": str(payload.get("mobile", record.get("customer_mobile") or "")).strip() or None,
            "email": str(payload.get("email", record.get("customer_email") or "")).strip().lower() or None,
            "customer_type": customer_type,
        }
    else:
        borrower_update = None
    if section_code == "deviation":
        if record["stage"] not in {"Credit", "Pre-Sanction"}:
            raise HTTPException(409, "Deviation changes are available only during Credit and Pre-Sanction")
        if record["stage"] == "Credit" and assignment["code"] != "CREDIT":
            raise HTTPException(403, "Only Credit can record the deviation request during Credit review")
        if record["stage"] == "Pre-Sanction" and assignment["code"] != "PRESANCTION":
            raise HTTPException(403, "Only Pre-Sanction can record the deviation decision")
        if payload.get("decision") in {"Approved", "Declined"} and assignment["code"] != "PRESANCTION":
            raise HTTPException(403, "Deviation approval or decline requires Pre-Sanction access")
    if section_code == "product_details":
        validate_product_fields(record.get("configuration") or {}, payload,
                                require_required=data.completion_status == "COMPLETE")
    elif section_code == "loan_details":
        requirements = table("los", "loan_requirement")
        configuration = record.get("configuration") or {}
        try:
            amount = Decimal(str(payload.get("requested_amount", record["requested_amount"])))
            tenure = int(payload.get("tenure_months", record["tenure_months"]))
        except (InvalidOperation, TypeError, ValueError):
            raise HTTPException(422, "Enter a valid requested amount and tenure")
        if not amount.is_finite() or amount <= 0 or amount < Decimal(str(configuration.get("min_amount", 0))) or amount > Decimal(str(configuration.get("max_amount", amount))):
            raise HTTPException(422, "Requested amount is outside configured product limits")
        if tenure <= 0 or tenure > int(configuration.get("max_tenure_months", tenure)):
            raise HTTPException(422, "Tenure is outside configured product limits")
        payload.update({"requested_amount": str(amount), "tenure_months": tenure})
        loan_update = (requirements, {"requested_amount": amount, "tenure_months": tenure,
                                     "purpose": str(payload.get("purpose", "")).strip() or None})
    if borrower_update:
        customers = table("customer", "customers")
        try:
            with database("customer").begin() as connection:
                connection.execute(customers.update().where(customers.c.id == record["customer_id"]).values(**borrower_update))
        except IntegrityError as failure:
            raise HTTPException(409, "Borrower mobile or email is already assigned to another customer") from failure

    sections = table("los", "application_sections")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("los").begin() as connection:
        if loan_update:
            requirement_table, values = loan_update
            connection.execute(requirement_table.update().where(
                requirement_table.c.application_id == record["id"]
            ).values(**values))
        elif section_code == "product_details":
            requirements = table("los", "loan_requirement")
            existing = connection.execute(select(requirements.c.product_fields).where(
                requirements.c.application_id == record["id"]
            )).scalar_one() or {}
            connection.execute(requirements.update().where(
                requirements.c.application_id == record["id"]
            ).values(product_fields={**existing, **payload}))
        current = connection.execute(select(sections).where(
            sections.c.application_id == record["id"], sections.c.section_code == section_code
        )).mappings().one_or_none()
        values = {"payload": payload, "completion_status": data.completion_status,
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
    return saved


MAX_DOCUMENT_BYTES = 15 * 1024 * 1024
ALLOWED_DOCUMENT_TYPES = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
DOCUMENT_SUBSTAGES = {"PSR": {"PSR Business", "PSR Residence", "PSR Address"}, "Guarantor": {"Guarantor"}}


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
    if stage in DOCUMENT_SUBSTAGES and sub_stage not in DOCUMENT_SUBSTAGES[stage]:
        raise HTTPException(422, "Sub-stage does not belong to the selected stage")
    if stage not in DOCUMENT_SUBSTAGES and sub_stage not in workflow_stage_config(stage)["sub_stages"]:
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
    validate_product_fields(record.get("configuration") or {}, record.get("product_fields") or {}, require_required=True)
    require_approved_product_policy(record)
    require_complete_sections(record["id"], (record.get("configuration") or {}).get("required_sections", []))
    require_no_open_queries(record["id"], "Sales submission")
    move_case(record, user, "Sales", "Draft", "Pre-Ops", workflow_substage("Pre-Ops"), "Submitted", "")
    return {"stage": "Pre-Ops"}


def move_case(record, user, from_stage, from_status, to_stage, sub_stage, status, remarks, write_extra=None):
    summary, history = (table("los", name) for name in ("los_summary", "stage_history"))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    entered = record["stage_entered_at"]
    with database("los").begin() as connection:
        if write_extra is not None:
            write_extra(connection)
        result = connection.execute(summary.update().where(
            summary.c.application_id == record["id"], summary.c.stage == from_stage,
            summary.c.status == from_status, summary.c.stage_entered_at == entered,
        ).values(stage=to_stage, sub_stage=sub_stage, status=status,
                 stage_entered_at=now, assignee_user_id=None))
        if result.rowcount != 1:
            raise HTTPException(409, "Case has already moved")
        connection.execute(history.insert().values(
            application_id=record["id"], actor_id=user, from_stage=from_stage, to_stage=to_stage,
            from_sub_stage=record["sub_stage"], to_sub_stage=sub_stage,
            from_status=from_status, to_status=status,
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
    require_approved_product_policy(record)
    if record["stage"] != "Pre-Ops" or record["status"] != "Submitted":
        raise HTTPException(409, "Application is not awaiting Pre-Ops review")
    require_no_open_queries(record["id"], "Pre-Ops clearance")
    required_documents = (record.get("configuration") or {}).get("required_documents", [])
    require_verified_documents(record["id"], required_documents, "Verify the required KYC documents")
    move_case(record, user, "Pre-Ops", "Submitted", "Credit", workflow_substage("Credit"), "Pending Review", remarks)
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
    "credit-recommendation": ("CREDIT", "Credit", "Pending Review", "Pre-Sanction", "Recommended"),
    "conditions-review": ("PRESANCTION", "Pre-Sanction", "Recommended", "Sanction", "Awaiting Decision"),
}


@app.post("/api/branches/{branch}/cases/{number}/reviews/{step}")
def record_review(branch: int, number: str, step: str, data: ReviewInput, user: Actor):
    transition = REVIEW_STEPS.get(step)
    if transition is None:
        raise HTTPException(404, "Unknown review")
    role, stage, status, destination, next_status = transition
    branch_access(user, branch, {role})
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter review remarks")
    record = case_detail(branch, number, user)
    require_approved_product_policy(record)
    if record["stage"] != stage or record["status"] != status:
        raise HTTPException(409, "Application is not at the expected review stage")
    require_no_open_queries(record["id"], stage + " review")
    if step == "conditions-review" and deviation_decision(record["id"]) == "Pending":
        raise HTTPException(409, "Resolve the application deviation before sending it to Sanction")
    move_case(record, user, stage, status, destination, workflow_substage(destination), next_status, remarks)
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
    require_approved_product_policy(record)
    if record["stage"] != "Sanction" or record["status"] != "Awaiting Decision":
        raise HTTPException(409, "Application is not awaiting a sanction decision")
    remarks = data.remarks.strip()
    if not remarks:
        raise HTTPException(422, "Enter decision remarks")
    require_no_open_queries(record["id"], "sanction decision")
    deviation_status = deviation_decision(record["id"])
    if data.decision == "APPROVE" and deviation_status == "Declined":
        raise HTTPException(409, "A declined deviation cannot be sanctioned")
    if data.decision == "APPROVE" and deviation_status == "Pending":
        raise HTTPException(409, "Resolve the application deviation before sanction approval")
    requirement = table("los", "loan_requirement")
    if data.decision == "APPROVE":
        if None in (data.sanctioned_amount, data.annual_interest_rate, data.tenure_months):
            raise HTTPException(422, "Enter sanctioned amount, annual interest rate and tenure")
        if data.sanctioned_amount > record["requested_amount"]:
            raise HTTPException(422, "Sanctioned amount cannot exceed the requested amount")
        def save_sanction_terms(connection):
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
                  workflow_substage("Post-Ops"), "Approved", remarks, write_extra=save_sanction_terms)
    else:
        move_case(record, user, "Sanction", "Awaiting Decision", "Sanction",
                  workflow_substage("Sanction", "declined"), "Declined", remarks)
    return {"decision": data.decision}


@app.post("/api/branches/{branch}/cases/{number}/workflow-action")
def application_workflow_action(branch: int, number: str, data: WorkflowActionInput,
                                action: str, user: Actor):
    record = case_detail(branch, number, user)
    require_approved_product_policy(record)
    roles = {"postops_complete": "POSTOPS", "disburse": "DISBURSEMENT",
             "qc_complete": "QC", "qc_rework": "QC"}
    role = roles.get(action)
    if role is None:
        raise HTTPException(422, "Unknown workflow action")
    branch_access(user, branch, {role})
    remarks = data.remarks.strip()
    if len(remarks) < 2:
        raise HTTPException(422, "Enter action remarks")
    if action in {"disburse", "qc_complete", "qc_rework"}:
        require_no_open_queries(record["id"], action.replace("_", " "))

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
        if record["stage"] != "Post-Ops" or record["status"] not in {"Approved", "Rework Required"}:
            raise HTTPException(409, "Application is not ready for Post-Ops clearance")
        require_no_open_queries(record["id"], "Post-Ops clearance")
        agreement = saved_sections.get("agreement")
        if not agreement or agreement["completion_status"] != "COMPLETE":
            raise HTTPException(409, "Complete the agreement and KFS checklist first")
        if not {"agreement", "kfs", "consent"}.issubset(set(verified_documents)):
            raise HTTPException(409, "Upload and verify the agreement, KFS and consent documents")
        if not data.confirmed:
            raise HTTPException(409, "Confirm that customer eSign or the approved manual signing evidence is verified")
        move_case(record, user, "Post-Ops", record["status"], "Disbursement", workflow_substage("Disbursement"),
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
        disbursement_payload = disbursement.get("payload", {})
        required_disbursement_fields = ("beneficiary_name", "bank_account_last_four", "ifsc", "payment_mode")
        if disbursement.get("completion_status") != "COMPLETE" or any(
            not str(disbursement_payload.get(key, "")).strip() for key in required_disbursement_fields
        ):
            raise HTTPException(409, "Complete and save beneficiary and bank details before disbursement")
        payload = dict(disbursement.get("payload", {}))
        payload.update({"amount": str(data.amount), "reference": data.reference.strip(), "remarks": remarks,
                        "recorded_by": user, "recorded_at": datetime.now(timezone.utc).isoformat()})
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        def save_disbursement(connection):
            current = saved_sections.get("disbursement")
            values = {"payload": payload, "completion_status": "COMPLETE", "updated_by": user, "updated_at": now}
            if current:
                connection.execute(sections.update().where(sections.c.id == current["id"]).values(**values))
            else:
                connection.execute(sections.insert().values(application_id=record["id"],
                    section_code="disbursement", **values))
        move_case(record, user, "Disbursement", "Ready for Disbursement", "QC", workflow_substage("QC"),
                  "Disbursed", remarks, write_extra=save_disbursement)
        return {"stage": "QC", "status": "Disbursed"}

    if action == "qc_complete":
        if record["stage"] != "QC" or record["status"] != "Disbursed":
            raise HTTPException(409, "Only a disbursed application can pass QC")
        if not {"agreement", "kfs", "consent", "disbursement_proof"}.issubset(set(verified_documents)):
            raise HTTPException(409, "Agreement, KFS, consent and disbursement proof must be verified before QC")
        qc = saved_sections.get("qc")
        if not qc or qc["completion_status"] != "COMPLETE":
            raise HTTPException(409, "Complete the QC checklist before passing the application")
        move_case(record, user, "QC", "Disbursed", "QC", workflow_substage("QC", "completed"), "Completed", remarks)
        return {"stage": "QC", "status": "Completed"}

    if record["stage"] != "QC" or record["status"] != "Disbursed":
        raise HTTPException(409, "Only a disbursed application can be returned from QC")
    move_case(record, user, "QC", "Disbursed", "Post-Ops", workflow_substage("Post-Ops", "rework"),
              "Rework Required", remarks)
    return {"stage": "Post-Ops", "status": "Rework Required"}

# Phase 1 configurable policy and organization APIs.
from ayodhya.org import create_org_router
from ayodhya.policy_master import create_policy_router
from ayodhya.product_masters import create_product_master_router

app.include_router(create_org_router(database, table, actor, identify, password_hash))
app.include_router(create_policy_router(database, table, actor, identify))
app.include_router(create_product_master_router(database, table, actor, identify))
