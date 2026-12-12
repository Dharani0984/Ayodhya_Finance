"""Application-stage routes for Personal and Employee loan origination."""
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, text

from app.modules.identity_org.public import (
    accessible_branches, branch_snapshot, branch_sourcing_employees,
    employee_snapshot, has_role, branch_access, identify,
)
from app.modules.product_policy.public import (
    calculate_application_fees, get_application_product,
    get_document_checklist, list_application_products,
)
from app.modules.masters.public import get_reason_code, list_reason_codes, get_city_by_pincode, add_working_hours
from app.modules.audit.public import make_event, publish_event
from app.shared.db import database, table
from app.shared.events.bus import event_bus
from app.shared.events.contracts import NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION, NotificationRequestedV1
from app.modules.los.schemas.application_stage import LeadInput
from app.modules.los.services.application_rules import active_product_pan_matches, age_in_years, matches_step_owner, product_limit_failures, valid_mobile



def _receipt_pdf(lines):
    def escape(value):
        return str(value).encode("ascii", "replace").decode("ascii").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    commands = ["BT", "/F1 12 Tf", "50 760 Td"]
    for index, line in enumerate(lines):
        if index:
            commands.append("0 -22 Td")
        commands.append("({}) Tj".format(escape(line)))
    commands.append("ET")
    stream = "\\n".join(commands).encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\\nstream\\n" % len(stream) + stream + b"\\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(("%d 0 obj\\n" % number).encode("ascii") + body + b"\\nendobj\\n")
    xref = len(output)
    output.extend(("xref\\n0 %d\\n0000000000 65535 f \\n" % (len(objects)+1)).encode("ascii"))
    for offset in offsets[1:]:
        output.extend(("%010d 00000 n \\n" % offset).encode("ascii"))
    output.extend(("trailer\\n<< /Size %d /Root 1 0 R >>\\nstartxref\\n%d\\n%%%%EOF" %
                   (len(objects)+1, xref)).encode("ascii"))
    return bytes(output)
def create_application_stage_router(actor_dependency):
    router = APIRouter(prefix="/api/los/application", tags=["Application Stage"])
    stages = table("los", "application_stage_cases")
    sections = table("los", "application_stage_sections")
    docs = table("los", "application_stage_documents")
    fees = table("los", "application_stage_login_fees")
    history = table("los", "application_stage_history")
    psr_photos = table("los", "application_stage_psr_photos")

    def now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def application_workflow(product_code):
        master = table("los", "workflow_master")
        with database("los").connect() as connection:
            row = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none()
        if not row:
            raise HTTPException(503, "Application workflow configuration is unavailable")
        product_config = (row.get("products") or {}).get(product_code)
        if not product_config:
            raise HTTPException(422, "Product has no approved Application workflow configuration")
        stages_config = product_config.get("stages") or row.get("stages") or []
        by_label = {item.get("label"): item for item in stages_config}
        application_stage = by_label.get("Application")
        pre_ops_stage = by_label.get("Pre-Ops")
        if not application_stage or not pre_ops_stage:
            raise HTTPException(503, "Application and Pre-Ops workflow steps are not configured")
        return application_stage, pre_ops_stage, product_config


    def workflow_step(product_code, step_code):
        app_stage, pre_ops_stage, _ = application_workflow(product_code)
        for stage_config in (app_stage, pre_ops_stage):
            for item in stage_config.get("steps") or []:
                if item.get("code") == step_code:
                    return item
        return None

    def actor_role(user_id, branch_id):
        roles = {row["code"] for row in identify(user_id, branch_id)}
        return roles

    def ensure_branch(user_id, branch_id, write=False):
        branch = branch_snapshot(user_id, branch_id)
        if not branch:
            raise HTTPException(404, "Branch is unavailable")
        roles = actor_role(user_id, branch_id)
        if write and not roles.intersection({"SM", "BM", "ADMIN", "SUPER_ADMIN"}):
            raise HTTPException(403, "Only SM, BM or Admin can edit the Application stage")
        return branch

    def visible_case_scope(user_id, permitted, requested_branch=None):
        if not permitted:
            raise HTTPException(403, "No branch access is configured for this employee")
        if requested_branch and requested_branch not in permitted:
            raise HTTPException(403, "Branch access denied")
        branches_to_check = [requested_branch] if requested_branch else sorted(permitted)
        workflow_table = table("los", "workflow_master")
        with database("los").connect() as connection:
            config = connection.execute(select(workflow_table.c.configuration).where(
                workflow_table.c.id == 1)).scalar_one_or_none() or {}
        branch_wide_sm = bool((config.get("application_stage_access") or {}).get("sm_branch_wide_access", False))
        scopes = []
        for branch_id in branches_to_check:
            roles = actor_role(user_id, branch_id)
            if roles.intersection({"ADMIN", "SUPER_ADMIN", "BM"}):
                scopes.append(stages.c.branch_id == branch_id)
            elif "SM" in roles:
                scopes.append(stages.c.branch_id == branch_id if branch_wide_sm else
                              (stages.c.branch_id == branch_id) & (stages.c.sourcing_employee_id == user_id))
        if not scopes:
            raise HTTPException(403, "No Application-stage access is configured for this employee")
        return or_(*scopes)

    def get_case(case_id, user_id, write=False):
        with database("los").connect() as connection:
            row = connection.execute(select(stages).where(stages.c.id == case_id,
                stages.c.deleted_at.is_(None))).mappings().one_or_none()
        if row is None:
            raise HTTPException(404, "Lead or application not found")
        ensure_branch(user_id, row["branch_id"], write)
        roles = actor_role(user_id, row["branch_id"])
        if write:
            configured_step = workflow_step(row["product_code"], row["step"])
            owner = configured_step.get("owner_role") if configured_step else None
            if owner and not (roles.intersection({"ADMIN", "SUPER_ADMIN"}) or matches_step_owner(owner, roles)):
                raise HTTPException(403, "Only the configured step owner or Admin can act on this step")
        if write and "SM" in roles and not roles.intersection({"BM", "ADMIN", "SUPER_ADMIN"}) and row["sourcing_employee_id"] != user_id:
            raise HTTPException(403, "SM can edit only cases sourced by them")
        return dict(row)

    def publish_change(user_id, entity, entity_id, action, branch_id, old_value=None,
                       new_value=None, reason=None, request=None):
        values = dict(event_id=str(uuid.uuid4()), actor_id=user_id, actor_name=f"Employee {user_id}",
            actor_role=",".join(sorted(actor_role(user_id, branch_id))) or "UNKNOWN",
            branch_id=branch_id, occurred_at=now().isoformat(), module="los",
            entity=entity, entity_id=str(entity_id), action=action,
            old_value=old_value, new_value=new_value, reason=reason)
        if request is not None:
            values["ip_address"] = request.client.host if request.client else None
            values["request_id"] = request.headers.get("X-Request-ID")
        publish_event(make_event(**values))

    def history_entry(connection, case_id, user_id, action, old_step, new_step,
                      old_status, new_status, details=None, reason=None):
        connection.execute(history.insert().values(
            case_id=case_id, actor_id=user_id, action=action, from_step=old_step,
            to_step=new_step, from_status=old_status, to_status=new_status,
            reason=reason, details=details or {}, created_at=now(),
        ))

    def ensure_customer(row):
        """Create or reuse the canonical customer record used by legacy LOS screens."""
        customers = table("customer", "customers")
        stamp = now()
        with database("customer").begin() as connection:
            existing = connection.execute(select(customers).where(
                customers.c.mobile == row["mobile"]
            )).mappings().one_or_none()
            if existing:
                return existing["id"]
            result = connection.execute(customers.insert().values(
                customer_code="CUS-" + uuid.uuid4().hex[:12].upper(),
                full_name=row["customer_name"], mobile=row["mobile"],
                email=(row["email"].strip().lower() if row["email"] else None),
                customer_type="INDIVIDUAL", created_at=stamp,
            ))
            return result.inserted_primary_key[0]

    def ensure_canonical_case(connection, row, application_number, user_id, customer_id, stamp):
        """Create the standard LOS records without cross-module SQL or joins."""
        if row.get("legacy_application_id"):
            return row["legacy_application_id"]
        canonical_cases = table("los", "application_details")
        canonical_requirements = table("los", "loan_requirement")
        canonical_summary = table("los", "los_summary")
        canonical_history = table("los", "stage_history")
        existing = connection.execute(select(canonical_cases.c.id).where(
            canonical_cases.c.application_number == application_number
        )).scalar_one_or_none()
        if existing:
            connection.execute(stages.update().where(stages.c.id == row["id"]).values(
                legacy_application_id=existing, updated_at=stamp
            ))
            return existing

        assignments = identify(user_id, row["branch_id"])
        actor_assignment = next((item for role_code in ("BM", "SM", "ADMIN", "SUPER_ADMIN")
                                 for item in assignments if item["code"] == role_code), None)
        if actor_assignment is None:
            raise HTTPException(403, "An active branch role is required to create the LOS case")
        product = get_application_product(row["product_code"], row["sub_product_code"])
        product_version_id = product.get("legacy_product_version_id") or product["id"]
        inserted = connection.execute(canonical_cases.insert().values(
            application_number=application_number,
            customer_id=customer_id,
            user_id=user_id,
            sourced_by_user_id=row["sourcing_employee_id"],
            branch_id=row["branch_id"],
            role_id=actor_assignment["role_id"],
            created_at=stamp,
        ))
        application_id = inserted.inserted_primary_key[0]
        connection.execute(canonical_requirements.insert().values(
            application_id=application_id,
            product_version_id=product_version_id,
            requested_amount=row["requested_amount"],
            tenure_months=row["tenure_months"],
            purpose=row["loan_purpose"],
            product_fields={},
        ))
        initial_stage = row.get("stage") or "Application"
        initial_step = row.get("step") or "Application Entry"
        initial_status = "Submitted" if row.get("sales_locked") else "Draft"
        connection.execute(canonical_summary.insert().values(
            application_id=application_id, stage=initial_stage, sub_stage=initial_step,
            status=initial_status, assignee_user_id=None if row.get("sales_locked") else user_id,
            stage_entered_at=stamp,
        ))
        connection.execute(canonical_history.insert().values(
            application_id=application_id, actor_id=user_id, from_stage="Application",
            to_stage=initial_stage,
            remarks=("Application case linked from Application-stage intake"
                     if initial_stage == "Application" else "Previously submitted application linked to canonical LOS"),
            elapsed_seconds=0, created_at=stamp,
        ))
        connection.execute(stages.update().where(stages.c.id == row["id"]).values(
            legacy_application_id=application_id, updated_at=stamp
        ))
        return application_id

    @router.get("/options")
    def options(branch_id: int | None = None, user: int = Depends(actor_dependency)):
        branches = accessible_branches(user)
        employees = branch_sourcing_employees(user, branch_id) if branch_id else []
        master = table("los", "workflow_master")
        with database("los").connect() as connection:
            workflow = connection.execute(select(master.c.configuration).where(master.c.id == 1)).scalar_one_or_none() or {}
        configured = (workflow.get("products") or {})
        products = []
        for item in list_application_products():
            flow = configured.get(item["product_code"])
            if not flow or not any(stage.get("label") == "Application" for stage in flow.get("stages") or []):
                continue
            item = dict(item)
            item["configuration"] = {**(item.get("configuration") or {}),
                "application_stage": flow.get("application_stage") or {}}
            products.append(item)
        return {"branches": branches, "employees": employees, "products": products,
            "duplicate_override_reasons": list_reason_codes("DUPLICATE_OVERRIDE", "Application")}

    @router.get("/branches/{branch_id}/sourcing-employees")
    def source_employees(branch_id: int, user: int = Depends(actor_dependency)):
        return {"branch_id": branch_id, "items": branch_sourcing_employees(user, branch_id)}

    @router.get("/pincodes/{pincode}")
    def pincode(pincode: str, user: int = Depends(actor_dependency)):
        if not re.fullmatch(r"[0-9]{6}", pincode):
            raise HTTPException(422, "Enter a valid 6-digit pincode")
        result = get_city_by_pincode(pincode)
        if result is None:
            raise HTTPException(404, "Pincode not found")
        return result

    @router.post("/leads", status_code=201)
    def create_lead(data: LeadInput, request: Request, user: int = Depends(actor_dependency)):
        branch = ensure_branch(user, data.branch_id, write=True)
        employee = employee_snapshot(user, data.branch_id, data.sourcing_employee_id)
        if employee is None:
            raise HTTPException(422, "Choose an active SM or BM assigned to this branch")
        if data.email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data.email):
            raise HTTPException(422, "Enter a valid email address")
        product = get_application_product(data.product_code, data.sub_product_code)
        _, _, configured_product = application_workflow(data.product_code)
        product_rules = configured_product.get("application_stage") or {}
        source_options = product_rules.get("sources") or []
        if not source_options:
            raise HTTPException(409, "Lead source options are not configured for the approved product")
        if data.source not in source_options:
            raise HTTPException(422, "Choose a lead source configured for the approved product")
        if data.date_of_birth >= date.today():
            raise HTTPException(422, "Date of birth must be earlier than today")
        failures = product_limit_failures(product, data.requested_amount, data.tenure_months)
        policy_values = product.get("policies", {})
        today = date.today()
        age = age_in_years(data.date_of_birth, today)
        def policy_number(key):
            value = policy_values.get(key, {})
            return value.get("value") if isinstance(value, dict) else value
        age_min = policy_number("age_min_at_application_years")
        age_max = policy_number("age_max_at_application_years")
        maturity_max = policy_number("age_max_at_maturity_years")
        if age_min is None or age_max is None or maturity_max is None:
            raise HTTPException(409, "Approved minimum and maximum age policies are required before lead registration")
        if age_min is not None and age < int(age_min):
            failures.append({"rule_code": "AGE_MIN", "actual": age, "threshold": age_min})
        if age_max is not None and age > int(age_max):
            failures.append({"rule_code": "AGE_MAX_AT_APPLICATION", "actual": age, "threshold": age_max})
        month_index = today.year * 12 + today.month - 1 + data.tenure_months
        maturity_year, maturity_month = month_index // 12, month_index % 12 + 1
        import calendar
        maturity_date = date(maturity_year, maturity_month, min(today.day, calendar.monthrange(maturity_year, maturity_month)[1]))
        maturity_age = maturity_date.year - data.date_of_birth.year - ((maturity_date.month, maturity_date.day) < (data.date_of_birth.month, data.date_of_birth.day))
        if maturity_age > int(maturity_max):
            failures.append({"rule_code": "AGE_MAX_AT_MATURITY", "actual": maturity_age, "threshold": maturity_max})
        if failures:
            raise HTTPException(422, {"message": "Lead does not meet approved product limits or age policy",
                                      "failed_rules": failures})
        matches = []
        with database("los").connect() as connection:
            query = select(stages.c.id, stages.c.application_number, stages.c.lead_number,
                stages.c.customer_name, stages.c.product_code, stages.c.status, stages.c.stage,
                stages.c.mobile, stages.c.pan).where(stages.c.deleted_at.is_(None))
            query = query.where((stages.c.mobile == data.mobile) |
                (stages.c.pan == data.pan if data.pan else stages.c.id == -1))
            matches = [dict(row) for row in connection.execute(query.order_by(stages.c.created_at.desc()).limit(30)).mappings()]
        active_same = active_product_pan_matches(matches, data.product_code, data.pan)
        override = bool(matches)
        if active_same and not has_role(user, {"ADMIN", "SUPER_ADMIN"}, data.branch_id):
            raise HTTPException(409, {"message": "An active application already exists for this PAN and product",
                                      "matches": matches, "admin_override_required": True})
        if matches:
            if not data.duplicate_override_reason_code:
                raise HTTPException(409, {"message": "Possible duplicate applications found. Select a reason to proceed.",
                                          "matches": matches})
            reason = get_reason_code(data.duplicate_override_reason_code, "DUPLICATE_OVERRIDE", "Application")
            if reason is None:
                raise HTTPException(422, "Select an active duplicate override reason code")
            if active_same and not has_role(user, {"ADMIN", "SUPER_ADMIN"}, data.branch_id):
                raise HTTPException(403, "Only Admin can override an active same-product PAN match")
        code = uuid.uuid4().hex[:10].upper()
        payload = {"product_version_id": product["id"], "application_stage": "Application"}
        application_stage, _, _ = application_workflow(data.product_code)
        configured_steps = application_stage.get("steps") or []
        if not configured_steps:
            raise HTTPException(422, "Application steps are not configured for this product")
        steps = {item["label"]: "Pending" for item in configured_steps}
        first_step = next((item for item in configured_steps if item.get("code") == "lead_registration"),
                          configured_steps[0])
        steps[first_step["label"]] = "Completed"
        entry_step = next((item["label"] for item in configured_steps
                           if item.get("sort_order", 0) > first_step.get("sort_order", 0)),
                          application_stage.get("entry_substage"))
        stamp = now()
        values = {
            "lead_number": f"LD-{stamp:%Y%m%d}-{code}", "application_number": None,
            "branch_id": branch["id"], "branch_name_snapshot": branch["name"],
            "sourcing_employee_id": employee["id"], "sourcing_employee_name_snapshot": employee["full_name"],
            "sourcing_employee_code_snapshot": employee["employee_code"],
            "sourcing_employee_role_snapshot": employee["role_code"],
            "product_code": data.product_code, "sub_product_code": data.sub_product_code,
            "customer_name": data.customer_name.strip(), "mobile": data.mobile,
            "pan": data.pan.upper() if data.pan else None, "email": data.email,
            "date_of_birth": data.date_of_birth, "requested_amount": data.requested_amount,
            "tenure_months": data.tenure_months, "loan_purpose": data.loan_purpose,
            "source": data.source, "source_name_code": data.source_name_code,
            "remarks": data.remarks, "duplicate_override": override,
            "duplicate_override_reason_code": data.duplicate_override_reason_code,
            "duplicate_override_reason": data.duplicate_override_reason,
            "stage": "Application", "step": entry_step, "status": "Lead",
            "step_state": steps, "payload": payload, "sales_locked": False,
            "created_by": user, "created_at": stamp, "updated_at": stamp,
        }
        with database("los").begin() as connection:
            result = connection.execute(stages.insert().values(**values))
            case_id = result.inserted_primary_key[0]
            history_entry(connection, case_id, user, "LEAD_REGISTERED", None, "Lead Registration",
                          None, "Lead", {"duplicates": matches, "policy_version": product["version"]})
        publish_change(user, "application_lead", case_id, "CREATE", branch["id"], new_value=values, request=request)
        return {"id": case_id, **values, "possible_duplicates": matches}

    @router.get("/dedupe")
    def dedupe(mobile: str, product_code: str, pan: str | None = None,
               branch_id: int | None = None, user: int = Depends(actor_dependency)):
        if branch_id:
            ensure_branch(user, branch_id)
        query = select(stages).where(stages.c.deleted_at.is_(None),
            (stages.c.mobile == mobile) | (stages.c.pan == pan if pan else stages.c.id == -1))
        if branch_id:
            query = query.where(stages.c.branch_id == branch_id)
        with database("los").connect() as connection:
            matches = [dict(row) for row in connection.execute(query.order_by(
                stages.c.created_at.desc()).limit(50)).mappings()]
        active = [row for row in matches if row["product_code"] == product_code
                  and pan and row["pan"] == pan
                  and row["status"] not in {"Rejected", "Cancelled", "Closed"}]
        return {"matches": matches, "active_same_product_pan": active,
                "admin_override_required": bool(active)}

    class SourcingChangeInput(BaseModel):
        employee_id: int = Field(gt=0)
        reason: str = Field(min_length=3, max_length=500)

    @router.put("/cases/{case_id}/sourcing")
    def change_sourcing(case_id: int, data: SourcingChangeInput,
                        request: Request, user: int = Depends(actor_dependency)):
        employee_id, reason = data.employee_id, data.reason
        row = get_case(case_id, user, write=True)
        if not reason.strip():
            raise HTTPException(422, "Enter a reason to change the sourcing employee")
        employee = employee_snapshot(user, row["branch_id"], employee_id)
        if not employee:
            raise HTTPException(422, "Choose an active SM or BM in the same branch")
        old = {"employee_id": row["sourcing_employee_id"], "name": row["sourcing_employee_name_snapshot"],
               "employee_code": row["sourcing_employee_code_snapshot"], "role": row["sourcing_employee_role_snapshot"]}
        new = {"employee_id": employee["id"], "name": employee["full_name"],
               "employee_code": employee["employee_code"], "role": employee["role_code"]}
        with database("los").begin() as connection:
            connection.execute(stages.update().where(stages.c.id == case_id).values(
                sourcing_employee_id=employee["id"], sourcing_employee_name_snapshot=employee["full_name"],
                sourcing_employee_code_snapshot=employee["employee_code"],
                sourcing_employee_role_snapshot=employee["role_code"], updated_at=now()))
            history_entry(connection, case_id, user, "SOURCING_EMPLOYEE_CHANGED", row["step"], row["step"],
                row["status"], row["status"], {"old": old, "new": new}, reason.strip())
        publish_change(user, "application_sourcing", case_id, "UPDATE", row["branch_id"],
            old_value=old, new_value=new, reason=reason.strip(), request=request)
        return {"id": case_id, "sourcing_employee": new}

    @router.get("/leads/export.csv")
    def export_leads(branch_id: int | None = None, user: int = Depends(actor_dependency)):
        permitted = {item["id"] for item in accessible_branches(user)}
        roles = {item["code"] for item in identify(user)}
        if "SM" in roles and not roles.intersection({"BM", "ADMIN", "SUPER_ADMIN"}):
            workflow_master = table("los", "workflow_master")
            with database("los").connect() as connection:
                workflow_config = connection.scalar(select(workflow_master.c.configuration).where(workflow_master.c.id == 1)) or {}
            branch_wide = bool((workflow_config.get("application_stage_access") or {}).get("sm_branch_wide_access"))
            if not branch_wide:
                query = select(stages).where(stages.c.deleted_at.is_(None), stages.c.sourcing_employee_id == user)
            else:
                query = select(stages).where(stages.c.deleted_at.is_(None))
        else:
            query = select(stages).where(stages.c.deleted_at.is_(None))
        if branch_id:
            if branch_id not in permitted:
                raise HTTPException(403, "Branch access denied")
            query = query.where(stages.c.branch_id == branch_id)
        elif permitted:
            query = query.where(stages.c.branch_id.in_(permitted))
        with database("los").connect() as connection:
            rows = connection.execute(query.order_by(stages.c.created_at.desc())).mappings().all()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Lead", "Application", "Customer", "Mobile", "PAN", "Branch", "SM/BM",
            "Employee Code", "Role", "Product", "Amount", "Tenure", "Stage", "Step", "Status", "Created"])
        for row in rows:
            writer.writerow([row["lead_number"], row["application_number"], row["customer_name"],
                row["mobile"], row["pan"], row["branch_name_snapshot"], row["sourcing_employee_name_snapshot"],
                row["sourcing_employee_code_snapshot"], row["sourcing_employee_role_snapshot"],
                row["product_code"], row["requested_amount"], row["tenure_months"], row["stage"],
                row["step"], row["status"], row["created_at"]])
        return Response(content=output.getvalue(), media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=application_leads.csv"})

    @router.get("/leads")
    def list_leads(branch_id: int | None = None, sourcing_employee_id: int | None = None,
                   status: str | None = None, product_code: str | None = None,
                   source: str | None = None, search: str | None = None,
                   from_date: date | None = None, to_date: date | None = None,
                   page: int = 1, page_size: int = 25, user: int = Depends(actor_dependency)):
        permitted = {item["id"] for item in accessible_branches(user)}
        query = select(stages).where(stages.c.deleted_at.is_(None),
            visible_case_scope(user, permitted, branch_id))
        if sourcing_employee_id: query = query.where(stages.c.sourcing_employee_id == sourcing_employee_id)
        if status: query = query.where(stages.c.status == status)
        if product_code: query = query.where(stages.c.product_code == product_code)
        if source: query = query.where(stages.c.source == source)
        if from_date: query = query.where(stages.c.created_at >= datetime.combine(from_date, datetime.min.time()))
        if to_date: query = query.where(stages.c.created_at < datetime.combine(to_date, datetime.max.time()))
        if search:
            needle = f"%{search.strip()}%"
            query = query.where((stages.c.customer_name.like(needle)) | (stages.c.mobile.like(needle)) |
                (stages.c.pan.like(needle)) | (stages.c.application_number.like(needle)) | (stages.c.lead_number.like(needle)))
        page = max(1, page); page_size = min(100, max(1, page_size))
        with database("los").connect() as connection:
            total = connection.scalar(select(__import__("sqlalchemy").func.count()).select_from(query.subquery())) or 0
            rows = connection.execute(query.order_by(stages.c.created_at.desc())
                .offset((page-1)*page_size).limit(page_size)).mappings().all()
        return {"items": [dict(row) for row in rows], "page": page, "page_size": page_size, "total": total}

    @router.post("/leads/{case_id}/convert")
    def convert_lead(case_id: int, request: Request, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["application_number"] and row.get("legacy_application_id"):
            return {"id": case_id, "application_number": row["application_number"], "status": row["status"]}
        year = date.today().year
        counters = table("los", "application_number_counters")
        customer_id = ensure_customer(row)
        legacy_application_id = None
        with database("los").begin() as connection:
            current = connection.execute(select(stages).where(stages.c.id == case_id).with_for_update()).mappings().one()
            if current["application_number"]:
                number = current["application_number"]
            else:
                connection.execute(text("INSERT INTO application_number_counters (branch_id, product_code, `year`, `last_value`) VALUES (:branch, :product, :year, 0) ON DUPLICATE KEY UPDATE `last_value`=`last_value`"),
                    {"branch": current["branch_id"], "product": current["product_code"], "year": year})
                counter = connection.execute(select(counters).where(counters.c.branch_id == current["branch_id"],
                    counters.c.product_code == current["product_code"], counters.c.year == year).with_for_update()).mappings().one()
                next_value = counter["last_value"] + 1
                connection.execute(counters.update().where(counters.c.branch_id == current["branch_id"],
                    counters.c.product_code == current["product_code"], counters.c.year == year)
                    .values(last_value=next_value))
                branch_code = re.sub(r"[^A-Z0-9]", "", current["branch_name_snapshot"].upper())[:8] or str(current["branch_id"])
                product_code = re.sub(r"[^A-Z0-9]", "", current["product_code"].upper())[:8]
                number = f"{branch_code}-{product_code}-{year}-{next_value:06d}"
                old_step, old_status = current["step"], current["status"]
                step_state = dict(current["step_state"] or {})
                application_stage, _, _ = application_workflow(current["product_code"])
                configured_steps = application_stage.get("steps") or []
                lead_index = next((i for i, item in enumerate(configured_steps)
                                   if item.get("code") == "lead_registration"), 0)
                entry_step = configured_steps[min(lead_index + 1, len(configured_steps)-1)]["label"]
                step_state[entry_step] = "In Progress"
                connection.execute(stages.update().where(stages.c.id == case_id).values(
                    application_number=number, step=entry_step, status="Draft",
                    step_state=step_state, updated_at=now()))
                history_entry(connection, case_id, user, "LEAD_CONVERTED", old_step, "Application Entry",
                              old_status, "Draft", {"application_number": number})
            legacy_application_id = ensure_canonical_case(
                connection, dict(current), number, user, customer_id, now()
            )
        if not row["application_number"]:
            publish_change(user, "application", case_id, "CONVERT", current["branch_id"],
                           old_value={"status": current["status"]},
                           new_value={"application_number": number, "status": "Draft",
                                      "legacy_application_id": legacy_application_id}, request=request)
        return {"id": case_id, "application_number": number, "status": "Draft",
                "legacy_application_id": legacy_application_id}

    @router.get("/cases/{case_id}")
    def detail(case_id: int, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user)
        with database("los").connect() as connection:
            sections_rows = connection.execute(select(sections).where(sections.c.case_id == case_id)).mappings().all()
            documents = connection.execute(select(docs).where(docs.c.case_id == case_id)
                .order_by(docs.c.uploaded_at.desc())).mappings().all()
            receipts = connection.execute(select(fees).where(fees.c.case_id == case_id)
                .order_by(fees.c.created_at.desc())).mappings().all()
            timeline = connection.execute(select(history).where(history.c.case_id == case_id)
                .order_by(history.c.created_at.desc())).mappings().all()
            psr_rows = connection.execute(select(psr_photos).where(psr_photos.c.case_id == case_id)
                .order_by(psr_photos.c.uploaded_at.desc())).mappings().all()
        product_master = get_application_product(row["product_code"], row["sub_product_code"])
        workflow_stages = (application_workflow(row["product_code"])[2].get("stages") or [])
        branch_master = branch_snapshot(user, row["branch_id"])
        return {**row, "product_configuration": product_master.get("configuration") or {},
            "branch_name": branch_master.get("name") if branch_master else None,
            "product_name": product_master.get("product_name"),
            "workflow_stages": workflow_stages,
            "document_checklist": product_master.get("document_checklist") or [],
            "sections": [dict(x) for x in sections_rows],
            "documents": [dict(x) for x in documents], "login_fee_receipts": [dict(x) for x in receipts],
            "timeline": [dict(x) for x in timeline], "psr_photos": [{key: value for key, value in dict(x).items() if key != "storage_key"} for x in psr_rows]}

    @router.put("/cases/{case_id}/sections/{section_code}")
    def save_section(case_id: int, section_code: str, data: dict, request: Request,
                     user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["sales_locked"]:
            raise HTTPException(423, "Application stage is locked after Sales Submission")
        payload = data.get("payload", data)
        code = section_code.lower()
        product_master = get_application_product(row["product_code"], row["sub_product_code"])
        app_rules = (product_master.get("configuration") or {}).get("application_stage") or {}
        section_rules = app_rules.get("sections") or {}
        rule = section_rules.get(code)
        if rule is None:
            raise HTTPException(422, "This section is not configured for the approved product")
        payload = data.get("payload", data)
        if payload.get("mobile") and not valid_mobile(str(payload["mobile"])):
            raise HTTPException(422, "Enter a valid 10-digit mobile number")
        for key in rule.get("pincode_fields", []):
            if payload.get(key):
                lookup = get_city_by_pincode(str(payload[key]))
                if not lookup:
                    raise HTTPException(422, "{} is not a valid serviceable pincode".format(key))
        completion_status = data.get("completion_status", "DRAFT")
        if completion_status not in {"DRAFT", "COMPLETE"}:
            raise HTTPException(422, "Completion status must be DRAFT or COMPLETE")
        if completion_status == "COMPLETE":
            missing = [key for key in rule.get("mandatory_fields", [])
                       if payload.get(key) is None or str(payload.get(key)).strip() == ""]
            for key in rule.get("must_be_true_fields", []):
                value = payload.get(key)
                if value not in (True, 1, "1") and str(value).lower() != "true":
                    missing.append(key)
            if not rule.get("mandatory_fields"):
                raise HTTPException(409, "Mandatory fields are not configured for this product section")
            if missing:
                raise HTTPException(422, {"message": "Complete the mandatory fields before saving this tab",
                                          "missing_fields": missing})
        existing = None
        with database("los").begin() as connection:
            existing = connection.execute(select(sections).where(sections.c.case_id == case_id,
                sections.c.section_code == code).with_for_update()).mappings().one_or_none()
            values = {"payload": payload, "completion_status": completion_status,
                      "updated_by": user, "updated_at": now()}
            if existing:
                connection.execute(sections.update().where(sections.c.id == existing["id"]).values(**values))
            else:
                connection.execute(sections.insert().values(case_id=case_id, section_code=code, **values))
            old_step = row["step"]
            app_stage, _, _ = application_workflow(row["product_code"])
            configured_steps = app_stage.get("steps") or []
            entry_step = next((item["label"] for item in configured_steps
                               if item.get("code") == "application_entry"), None)
            lead_step = next((item["label"] for item in configured_steps
                              if item.get("code") == "lead_registration"), None)
            if not entry_step or not lead_step:
                raise HTTPException(503, "Application workflow steps are incomplete")
            psr_step = workflow_step(row["product_code"], "psr_upload") if code == "psr" else None
            step = psr_step["label"] if psr_step else (entry_step if row["application_number"] else lead_step)
            state = dict(row["step_state"] or {})
            required_sections = app_rules.get("mandatory_sections") or []
            completed_sections = {item["section_code"] for item in connection.execute(
                select(sections.c.section_code).where(sections.c.case_id == case_id,
                    sections.c.completion_status == "COMPLETE")).mappings()}
            entry_complete = required_sections and set(required_sections).issubset(completed_sections)
            if psr_step:
                state[psr_step["label"]] = "Completed" if completion_status == "COMPLETE" else "In Progress"
            else:
                state[entry_step if row["application_number"] else lead_step] = "Completed" if entry_complete else "In Progress"
            connection.execute(stages.update().where(stages.c.id == case_id).values(
                step_state=state, updated_at=now()))
            if row.get("legacy_application_id"):
                canonical_sections = table("los", "application_sections")
                legacy_section = connection.execute(select(canonical_sections).where(
                    canonical_sections.c.application_id == row["legacy_application_id"],
                    canonical_sections.c.section_code == code,
                ).with_for_update()).mappings().one_or_none()
                legacy_values = {"payload": payload, "completion_status": completion_status,
                                 "updated_by": user, "updated_at": now()}
                if legacy_section:
                    connection.execute(canonical_sections.update().where(
                        canonical_sections.c.id == legacy_section["id"]
                    ).values(**legacy_values))
                else:
                    connection.execute(canonical_sections.insert().values(
                        application_id=row["legacy_application_id"], section_code=code,
                        **legacy_values))
        publish_change(user, "application_section", case_id, "UPDATE", row["branch_id"],
                       old_value=dict(existing) if existing else None, new_value={code: payload}, request=request)
        return {"case_id": case_id, "section_code": code, "completion_status": values["completion_status"]}

    @router.post("/cases/{case_id}/documents", status_code=201)
    async def upload_document(case_id: int, file: UploadFile = File(...),
        document_code: str = Form(...), password_protected: bool = Form(False),
        received_physically: bool = Form(False), request: Request = None,
        user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["sales_locked"]:
            raise HTTPException(423, "Application stage is locked after Sales Submission")
        checklist = get_document_checklist(row["product_code"], row["sub_product_code"])
        specification = next((item for item in checklist if item.get("document_code") == document_code
            or item.get("code") == document_code), None)
        if not specification:
            raise HTTPException(422, "Document is not in this product's approved checklist")
        content = await file.read()
        max_size_mb = specification.get("max_size_mb")
        formats = {str(value).lower().lstrip(".") for value in (specification.get("allowed_formats") or [])}
        if max_size_mb is None or Decimal(str(max_size_mb)) <= 0 or not formats:
            raise HTTPException(409, "Document format and size limits are missing from the approved checklist")
        limit = int(Decimal(str(max_size_mb)) * 1024 * 1024)
        extension = (file.filename or "").rsplit(".", 1)[-1].lower()
        if extension not in formats or len(content) > limit:
            raise HTTPException(422, "File format or size is outside the approved checklist")
        digest = hashlib.sha256(content).hexdigest()
        from app.modules.los.services.document_storage import put_private_object
        safe_filename = (file.filename or "upload")[-160:]
        storage_key = put_private_object(f"application/{case_id}/{uuid.uuid4().hex}_{safe_filename}", content,
                                         file.content_type or "application/octet-stream")
        stamp = now()
        with database("los").begin() as connection:
            result = connection.execute(docs.insert().values(case_id=case_id, document_code=document_code,
                file_name=file.filename or "upload", mime_type=file.content_type or "application/octet-stream",
                size_bytes=len(content), sha256=digest, storage_key=storage_key,
                password_protected=password_protected, received_physically=received_physically,
                review_status="PENDING", uploaded_by=user, uploaded_at=stamp))
            doc_id = result.inserted_primary_key[0]
            if row.get("legacy_application_id"):
                canonical_documents = table("los", "application_documents")
                connection.execute(canonical_documents.insert().values(
                    application_id=row["legacy_application_id"], stage="Application",
                    sub_stage="Documents Upload", category=document_code,
                    file_name=file.filename or "upload", storage_key=storage_key,
                    mime_type=file.content_type or "application/octet-stream",
                    size_bytes=len(content), sha256=digest, review_status="PENDING",
                    uploaded_by=user, uploaded_at=stamp,
                ))
            state = dict(row["step_state"] or {})
            state["Documents Upload"] = "In Progress"
            connection.execute(stages.update().where(stages.c.id == case_id).values(step_state=state, updated_at=stamp))
            history_entry(connection, case_id, user, "DOCUMENT_UPLOADED", row["step"], row["step"],
                          row["status"], row["status"], {"document_id": doc_id, "document_code": document_code})
        publish_change(user, "application_document", doc_id, "UPLOAD", row["branch_id"],
                       new_value={"document_code": document_code, "sha256": digest, "size_bytes": len(content)}, request=request)
        event_bus.publish("los.document.scan.requested", 1, __import__(
            "app.modules.los.events.contracts", fromlist=["DocumentScanRequestedV1"]
        ).DocumentScanRequestedV1(document_id=doc_id, storage_key=storage_key, sha256=digest))
        return {"id": doc_id, "document_code": document_code, "sha256": digest, "uploaded_at": stamp.isoformat()}

    @router.post("/cases/{case_id}/psr/photos", status_code=201)
    async def upload_psr_photos(case_id: int, files: list[UploadFile] = File(...),
        latitude: Decimal = Form(...), longitude: Decimal = Form(...),
        captured_at: datetime = Form(...), request: Request = None,
        user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if row["sales_locked"]:
            raise HTTPException(423, "Application stage is locked after Sales Submission")
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise HTTPException(422, "Geo coordinates are outside valid ranges")
        config = get_application_product(row["product_code"], row["sub_product_code"]).get("configuration") or {}
        app_config = config.get("application_stage") or {}
        allowed = {str(value).lower().lstrip(".") for value in app_config.get("psr_photo_allowed_formats", [])}
        max_bytes = int(app_config.get("psr_photo_max_size_mb", 0)) * 1024 * 1024
        if not allowed or not max_bytes:
            raise HTTPException(409, "PSR photo formats and size limit are not configured")
        from app.modules.los.services.document_storage import put_private_object
        saved = []
        for file in files:
            content = await file.read()
            ext = (file.filename or "").rsplit(".", 1)[-1].lower()
            if ext not in allowed or len(content) > max_bytes:
                raise HTTPException(422, "A PSR photo format or size is outside the approved product configuration")
            signature_ok = (file.content_type == "image/jpeg" and content.startswith(bytes([255, 216, 255]))) or (
                file.content_type == "image/png" and content.startswith(bytes([137, 80, 78, 71, 13, 10, 26, 10]))) or (
                file.content_type == "image/webp" and content.startswith(b"RIFF") and content[8:12] == b"WEBP")
            if not signature_ok:
                raise HTTPException(415, "PSR file content is not a supported image")
            digest = hashlib.sha256(content).hexdigest()
            key = put_private_object("application/{}/psr/{}_{}".format(case_id, uuid.uuid4().hex,
                file.filename or "visit-photo"), content, file.content_type or "application/octet-stream")
            stamp = now()
            with database("los").begin() as connection:
                result = connection.execute(psr_photos.insert().values(case_id=case_id,
                    file_name=file.filename or "visit-photo", mime_type=file.content_type,
                    size_bytes=len(content), sha256=digest, storage_key=key, latitude=latitude,
                    longitude=longitude, captured_at=captured_at.replace(tzinfo=None),
                    uploaded_by=user, uploaded_at=stamp))
                photo_id = result.inserted_primary_key[0]
                history_entry(connection, case_id, user, "PSR_PHOTO_UPLOADED", row["step"], row["step"],
                    row["status"], row["status"], {"photo_id": photo_id, "sha256": digest,
                    "latitude": str(latitude), "longitude": str(longitude), "captured_at": captured_at.isoformat()})
            publish_change(user, "psr_photo", photo_id, "UPLOAD", row["branch_id"],
                new_value={"sha256": digest, "latitude": str(latitude), "longitude": str(longitude),
                           "captured_at": captured_at.isoformat()}, request=request)
            from app.modules.los.events.contracts import DocumentScanRequestedV1
            event_bus.publish("los.document.scan.requested", 1, DocumentScanRequestedV1(
                document_id=photo_id, storage_key=key, sha256=digest))
            saved.append({"id": photo_id, "file_name": file.filename, "sha256": digest,
                          "captured_at": captured_at.isoformat(), "latitude": str(latitude),
                          "longitude": str(longitude), "uploaded_at": stamp.isoformat()})
        return {"items": saved}

    @router.get("/cases/{case_id}/psr/photos/{photo_id}")
    def download_psr_photo(case_id: int, photo_id: int, user: int = Depends(actor_dependency)):
        get_case(case_id, user)
        with database("los").connect() as connection:
            photo = connection.execute(select(psr_photos).where(
                psr_photos.c.id == photo_id, psr_photos.c.case_id == case_id
            )).mappings().one_or_none()
        if photo is None:
            raise HTTPException(404, "PSR photo not found")
        from app.modules.los.services.document_storage import get_private_object
        try:
            content, content_type = get_private_object(photo["storage_key"])
        except FileNotFoundError as exc:
            raise HTTPException(404, "Private PSR photo object not found") from exc
        return Response(content=content, media_type=content_type,
            headers={"Content-Disposition": 'inline; filename="{}"'.format(photo["file_name"])})

    @router.post("/cases/{case_id}/login-fee", status_code=201)
    def post_login_fee(case_id: int, payment_mode: str, payment_date: date,
        reference_number: str | None = None, request: Request = None, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if payment_mode not in {"CASH", "UPI", "CHEQUE", "BANK_TRANSFER"}:
            raise HTTPException(422, "Unsupported payment mode")
        fee_data = calculate_application_fees({"application_id": case_id, "product_code": row["product_code"],
            "sub_product_code": row["sub_product_code"], "requested_amount": str(row["requested_amount"])}, actor_id=user)
        login_charges = [item for item in fee_data.get("charges", []) if item.get("stage") == "LOGIN"]
        if not login_charges:
            raise HTTPException(409, "No approved LOGIN-stage charge is configured for this product")
        amount = sum((Decimal(item["base"]) for item in login_charges), Decimal("0"))
        gst = sum((Decimal(item["gst"]) for item in login_charges), Decimal("0"))
        total = (amount + gst).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        stamp = now()
        receipt_counters = table("los", "application_stage_receipt_counters")
        receipt_year = payment_date.year
        with database("los").begin() as connection:
            connection.execute(text("INSERT INTO application_stage_receipt_counters (branch_id, `year`, `last_value`) VALUES (:branch, :year, 0) ON DUPLICATE KEY UPDATE `last_value`=`last_value`"),
                {"branch": row["branch_id"], "year": receipt_year})
            counter = connection.execute(select(receipt_counters).where(
                receipt_counters.c.branch_id == row["branch_id"],
                receipt_counters.c.year == receipt_year).with_for_update()).mappings().one()
            receipt_sequence = counter["last_value"] + 1
            connection.execute(receipt_counters.update().where(
                receipt_counters.c.branch_id == row["branch_id"],
                receipt_counters.c.year == receipt_year).values(last_value=receipt_sequence))
            receipt_number = "LF-{}-{}-{:08d}".format(row["branch_id"], receipt_year, receipt_sequence)
            result = connection.execute(fees.insert().values(case_id=case_id, receipt_number=receipt_number,
                amount=amount, gst_amount=gst, total_amount=total, payment_mode=payment_mode,
                reference_number=reference_number, payment_date=payment_date, collected_by=user,
                status="POSTED", created_at=stamp))
            fee_id = result.inserted_primary_key[0]
            state = dict(row["step_state"] or {})
            fee_step = workflow_step(row["product_code"], "login_fee")
            if fee_step:
                state[fee_step["label"]] = "Completed"
            connection.execute(stages.update().where(stages.c.id == case_id).values(step_state=state, updated_at=stamp))
            history_entry(connection, case_id, user, "LOGIN_FEE_POSTED", row["step"], row["step"],
                          row["status"], row["status"], {"receipt_number": receipt_number, "total_amount": str(total)})
        publish_change(user, "login_fee", fee_id, "CREATE", row["branch_id"],
                       new_value={"receipt_number": receipt_number, "total_amount": str(total)}, request=request)
        event_bus.publish("los.login_fee.received", 1, __import__(
            "app.modules.los.events.contracts", fromlist=["LoginFeeReceivedV1"]
        ).LoginFeeReceivedV1(case_id=case_id, application_number=row["application_number"] or row["lead_number"],
            receipt_number=receipt_number, amount=str(total), payment_mode=payment_mode,
            collected_by=user, occurred_at=stamp.isoformat()))
        return {"id": fee_id, "receipt_number": receipt_number, "amount": str(amount),
                "gst_amount": str(gst), "total_amount": str(total), "status": "POSTED"}


    @router.get("/cases/{case_id}/documents/{document_id}/download")
    def download_document(case_id: int, document_id: int, user: int = Depends(actor_dependency)):
        get_case(case_id, user)
        with database("los").connect() as connection:
            item = connection.execute(select(docs).where(docs.c.id == document_id,
                docs.c.case_id == case_id)).mappings().one_or_none()
        if item is None:
            raise HTTPException(404, "Document not found")
        from app.modules.los.services.document_storage import get_private_object
        try:
            content, content_type = get_private_object(item["storage_key"])
        except FileNotFoundError as exc:
            raise HTTPException(404, "Private document object not found") from exc
        return Response(content=content, media_type=content_type,
            headers={"Content-Disposition": 'inline; filename="{}"'.format(item["file_name"])})

    class ReversalRequest(BaseModel):
        reason: str = Field(min_length=3, max_length=500)

    class ReversalDecision(BaseModel):
        approved: bool
        comment: str | None = Field(default=None, max_length=500)

    @router.post("/cases/{case_id}/login-fees/{fee_id}/reversal")
    def request_fee_reversal(case_id: int, fee_id: int, data: ReversalRequest,
                             request: Request, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        with database("los").begin() as connection:
            receipt = connection.execute(select(fees).where(fees.c.id == fee_id,
                fees.c.case_id == case_id).with_for_update()).mappings().one_or_none()
            if receipt is None:
                raise HTTPException(404, "Receipt not found")
            if receipt["status"] != "POSTED":
                raise HTTPException(409, "Only a posted receipt can be submitted for reversal")
            connection.execute(fees.update().where(fees.c.id == fee_id).values(
                status="PENDING_REVERSAL", reversal_reason=data.reason.strip(),
                reversal_maker_id=user))
            history_entry(connection, case_id, user, "LOGIN_FEE_REVERSAL_REQUESTED", row["step"], row["step"],
                row["status"], row["status"], {"receipt_number": receipt["receipt_number"]}, data.reason)
        publish_change(user, "login_fee", fee_id, "REVERSAL_REQUEST", row["branch_id"],
            old_value={"status": "POSTED"}, new_value={"status": "PENDING_REVERSAL"},
            reason=data.reason, request=request)
        return {"receipt_id": fee_id, "status": "PENDING_REVERSAL"}

    @router.post("/cases/{case_id}/login-fees/{fee_id}/reversal/decision")
    def decide_fee_reversal(case_id: int, fee_id: int, data: ReversalDecision,
                             request: Request, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user)
        if not has_role(user, {"BM", "ADMIN", "SUPER_ADMIN"}, row["branch_id"]):
            raise HTTPException(403, "A BM or Admin checker is required")
        with database("los").begin() as connection:
            receipt = connection.execute(select(fees).where(fees.c.id == fee_id,
                fees.c.case_id == case_id).with_for_update()).mappings().one_or_none()
            if receipt is None:
                raise HTTPException(404, "Receipt not found")
            if receipt["status"] != "PENDING_REVERSAL":
                raise HTTPException(409, "Receipt has no pending reversal")
            if receipt["reversal_maker_id"] == user:
                raise HTTPException(409, "Maker and checker must be different employees")
            status = "REVERSED" if data.approved else "REVERSAL_REJECTED"
            connection.execute(fees.update().where(fees.c.id == fee_id).values(
                status=status, reversal_checker_id=user))
            history_entry(connection, case_id, user, "LOGIN_FEE_REVERSAL_DECIDED", row["step"], row["step"],
                row["status"], row["status"], {"receipt_number": receipt["receipt_number"],
                "status": status, "comment": data.comment})
        publish_change(user, "login_fee", fee_id, "REVERSAL_DECISION", row["branch_id"],
            old_value={"status": "PENDING_REVERSAL"}, new_value={"status": status},
            reason=data.comment, request=request)
        return {"receipt_id": fee_id, "status": status}

    @router.get("/cases/{case_id}/login-fees/{fee_id}/receipt.pdf")
    def fee_receipt_pdf(case_id: int, fee_id: int, user: int = Depends(actor_dependency)):
        get_case(case_id, user)
        with database("los").connect() as connection:
            receipt = connection.execute(select(fees).where(fees.c.id == fee_id,
                fees.c.case_id == case_id)).mappings().one_or_none()
        if receipt is None:
            raise HTTPException(404, "Receipt not found")
        lines = ["Ayodhya Finance - Login Fee Receipt",
            "Receipt: " + receipt["receipt_number"],
            "Application: " + str(receipt["case_id"]),
            "Amount: " + str(receipt["amount"]),
            "GST: " + str(receipt["gst_amount"]),
            "Total: " + str(receipt["total_amount"]),
            "Payment mode: " + receipt["payment_mode"],
            "Payment date: " + receipt["payment_date"].isoformat(),
            "Collected by employee ID: " + str(receipt["collected_by"]),
            "Status: " + receipt["status"]]
        pdf = _receipt_pdf(lines)
        return Response(content=pdf, media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="{}.pdf"'.format(receipt["receipt_number"])})

    @router.post("/cases/{case_id}/submit")
    def submit(case_id: int, request: Request, user: int = Depends(actor_dependency)):
        row = get_case(case_id, user, write=True)
        if not row["application_number"]:
            raise HTTPException(409, "Convert the lead to an application first")
        if not row.get("legacy_application_id"):
            customer_id = ensure_customer(row)
            with database("los").begin() as connection:
                current = connection.execute(select(stages).where(
                    stages.c.id == case_id).with_for_update()).mappings().one()
                row["legacy_application_id"] = ensure_canonical_case(
                    connection, dict(current), current["application_number"], user,
                    customer_id, now())
        if row["sales_locked"]:
            raise HTTPException(409, "Application has already been submitted")
        with database("los").connect() as connection:
            saved_sections = {item["section_code"]: item for item in connection.execute(
                select(sections).where(sections.c.case_id == case_id)).mappings()}
            uploaded = connection.execute(select(docs).where(docs.c.case_id == case_id)).mappings().all()
            posted_fee = connection.execute(select(fees.c.id).where(fees.c.case_id == case_id,
                fees.c.status == "POSTED")).first()
        mandatory = [item for item in get_document_checklist(row["product_code"], row["sub_product_code"])
                     if item.get("mandatory")]
        missing_docs = [item.get("document_code") or item.get("code") for item in mandatory
                        if not any(doc["document_code"] == (item.get("document_code") or item.get("code"))
                                   and doc["review_status"] != "REJECTED" for doc in uploaded)]
        product_config = get_application_product(row["product_code"], row["sub_product_code"])
        app_rules = (product_config.get("configuration") or {}).get("application_stage") or {}
        required_sections = app_rules.get("mandatory_sections")
        if not required_sections:
            raise HTTPException(409, "Product Application tab requirements are not configured in the approved product master")
        missing_sections = [code for code in required_sections
                            if code not in saved_sections or saved_sections[code]["completion_status"] != "COMPLETE"]
        application_stage, pre_ops_stage, _ = application_workflow(row["product_code"])
        state = dict(row["step_state"] or {})
        documents_step = workflow_step(row["product_code"], "documents_upload")
        sales_step = workflow_step(row["product_code"], "sales_submission")
        if missing_docs:
            raise HTTPException(409, {"message": "Mandatory documents are incomplete", "missing_documents": missing_docs})
        if documents_step:
            state[documents_step["label"]] = "Completed"
        if not posted_fee:
            raise HTTPException(409, {"message": "Login fee must be posted before Sales Submission"})
        required_steps = [item["label"] for item in application_stage.get("steps", [])
                          if item.get("mandatory") and item.get("code") != "sales_submission"]
        missing_steps = [label for label in required_steps
                         if state.get(label) != "Completed" and label not in {item["label"] for item in application_stage.get("steps", []) if item.get("code") == "documents_upload"}]
        if missing_sections or missing_steps:
            raise HTTPException(409, {"message": "Application stage checklist is incomplete",
                "missing_sections": missing_sections, "missing_steps": missing_steps})
        if not sales_step:
            raise HTTPException(503, "Sales Submission is not configured for this product")
        stamp = now()
        next_stage_step = (pre_ops_stage.get("steps") or [{}])[0].get("label")
        if not next_stage_step:
            raise HTTPException(503, "Pre-Ops entry step is not configured")
        tat_key = (pre_ops_stage.get("steps") or [{}])[0].get("tat_policy_key")
        tat_value = (product_config.get("policies") or {}).get(tat_key, {}).get("value") if tat_key else None
        tat_hours = Decimal(str(tat_value or 0))
        due_at = add_working_hours(stamp, float(tat_hours), row["branch_id"]) if tat_hours else None
        canonical_summary = table("los", "los_summary")
        canonical_history = table("los", "stage_history")
        with database("los").begin() as connection:
            old_step = row["step"]
            state[sales_step["label"]] = "Completed"
            connection.execute(stages.update().where(stages.c.id == case_id).values(
                step=next_stage_step, stage="Pre-Ops", status="Submitted", step_state=state,
                sales_locked=True, submitted_at=stamp, updated_at=stamp, pre_ops_due_at=due_at,
                pre_ops_tat_hours=tat_hours if tat_hours else None, pre_ops_tat_policy_key=tat_key))
            history_entry(connection, case_id, user, "SALES_SUBMITTED", old_step, next_stage_step,
                row["status"], "Submitted", {"submitted_at": stamp.isoformat()})
            summary_row = connection.execute(select(canonical_summary).where(
                canonical_summary.c.application_id == row["legacy_application_id"]
            ).with_for_update()).mappings().one_or_none()
            if summary_row is None:
                raise HTTPException(409, "Canonical LOS case summary is unavailable")
            elapsed = max(0, int((stamp - summary_row["stage_entered_at"]).total_seconds()))
            connection.execute(canonical_summary.update().where(
                canonical_summary.c.application_id == row["legacy_application_id"]
            ).values(stage="Pre-Ops", sub_stage=next_stage_step, status="Submitted",
                     assignee_user_id=None, stage_entered_at=stamp))
            connection.execute(canonical_history.insert().values(
                application_id=row["legacy_application_id"], actor_id=user,
                from_stage=summary_row["stage"], to_stage="Pre-Ops",
                remarks="Sales Submission", elapsed_seconds=elapsed, created_at=stamp,
            ))
        publish_change(user, "application", case_id, "SALES_SUBMIT", row["branch_id"],
            old_value={"stage": row["stage"], "status": row["status"]},
            new_value={"stage": "Pre-Ops", "status": "Submitted", "pre_ops_due_at": str(due_at)},
            request=request)
        from app.modules.los.events.contracts import SalesSubmittedV1
        event_bus.publish("los.application.sales_submitted", 1, SalesSubmittedV1(
            case_id=case_id, application_number=row["application_number"], branch_id=row["branch_id"],
            product_code=row["product_code"], submitted_by=user, occurred_at=stamp.isoformat(),
            pre_ops_due_at=due_at.isoformat() if due_at else None))
        assigned = employee_snapshot(user, row["branch_id"], row["sourcing_employee_id"])
        recipient = (assigned or {}).get("email") or (assigned or {}).get("mobile")
        if recipient:
            channel = "EMAIL" if (assigned or {}).get("email") else "SMS"
            event_bus.publish(NOTIFICATION_REQUESTED, NOTIFICATION_REQUESTED_VERSION,
                NotificationRequestedV1(event_id=str(uuid.uuid4()),
                    event_name="los.application.sales_submitted", channel=channel,
                    language="English", recipient=recipient,
                    variables={"application_number": row["application_number"],
                               "branch": row["branch_name_snapshot"], "stage": "Pre-Ops"}))
        return {"id": case_id, "application_number": row["application_number"], "stage": "Pre-Ops",
                "step": next_stage_step, "status": "Submitted", "pre_ops_due_at": due_at.isoformat() if due_at else None}

    @router.get("/tasks")
    def my_tasks(branch_id: int | None = None, user: int = Depends(actor_dependency)):
        allowed = {item["id"] for item in accessible_branches(user)}
        query = select(stages).where(stages.c.deleted_at.is_(None),
            stages.c.sales_locked.is_(False), stages.c.status.in_({"Lead", "Draft"}),
            visible_case_scope(user, allowed, branch_id))
        with database("los").connect() as connection:
            rows = connection.execute(query.order_by(stages.c.created_at)).mappings().all()
        items = []
        for row in rows:
            stage, pre_ops, _ = application_workflow(row["product_code"])
            configured = next((step for group in (stage, pre_ops) for step in group.get("steps", [])
                               if step.get("label") == row["step"]), None)
            roles = actor_role(user, row["branch_id"])
            owner = configured.get("owner_role") if configured else None
            if not roles.intersection({"ADMIN", "SUPER_ADMIN"}) and not matches_step_owner(owner, roles):
                continue
            items.append(dict(row) | {"age_hours": round((now()-row["created_at"]).total_seconds()/3600, 1),
                                      "owner_role": owner})
        return {"items": items}

    return router
