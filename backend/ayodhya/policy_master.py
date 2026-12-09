"""Policy-master API and versioned maker-checker service."""

from datetime import date, datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from app.modules.audit.public import make_event, publish_event
from app.modules.product_policy.public import publish_snapshot


DRAFT = "DRAFT_PENDING_APPROVAL"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
SUPERSEDED = "SUPERSEDED"
MAKER_ROLES = {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"}
APPROVER_ROLES = {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"}


class PolicyDraftInput(BaseModel):
    product_code: str = Field(min_length=2, max_length=40, pattern="^[A-Z][A-Z0-9_]*$")
    policy_key: str = Field(min_length=2, max_length=80, pattern="^[a-z][a-z0-9_]*$")
    policy_value: object
    description: str = Field(min_length=2, max_length=255)
    effective_from: date
    effective_to: date | None = None
    change_reason: str = Field(min_length=5, max_length=500)


class PolicyUpdateInput(BaseModel):
    policy_value: object
    description: str = Field(min_length=2, max_length=255)
    effective_from: date
    effective_to: date | None = None
    change_reason: str = Field(min_length=5, max_length=500)


class PolicyDecisionInput(BaseModel):
    remarks: str = Field(default="", max_length=500)
    effective_from: date | None = None
    effective_to: date | None = None


def create_policy_router(database, table, actor_dependency, identify):
    router = APIRouter(prefix="/api/policies", tags=["Policy Master"])

    def require_role(user_id, allowed):
        roles = identify(user_id)
        codes = {row["code"] for row in roles}
        if not codes.intersection(allowed):
            raise HTTPException(403, "Policy Master access denied")
        return roles

    def policy_table():
        return table("los", "policy_master")

    def policy_dict(row):
        return {key: row[key] for key in row.keys()}

    def audit_policy(user_id, policy_id, action, row):
        publish_snapshot("policy", row)
        roles = ",".join(sorted({item["code"] for item in identify(user_id)})) or "UNKNOWN"
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user_id, actor_name=f"Employee {user_id}",
            actor_role=roles, occurred_at=datetime.now(timezone.utc).isoformat(), module="product_policy",
            entity="policy", entity_id=str(policy_id), action=action, new_value=jsonable_encoder(row)))

    @router.get("")
    def list_policies(user: int = Depends(actor_dependency), product_code: str | None = None,
                      status: str | None = None):
        require_role(user, MAKER_ROLES | APPROVER_ROLES)
        policies = policy_table()
        query = select(policies).order_by(policies.c.product_code, policies.c.policy_key, policies.c.version.desc())
        if product_code:
            query = query.where(policies.c.product_code == product_code)
        if status:
            query = query.where(policies.c.status == status)
        with database("los").connect() as connection:
            rows = connection.execute(query).mappings().all()
        return {"items": [policy_dict(row) for row in rows],
                "can_edit": bool(require_role(user, MAKER_ROLES)),
                "can_approve": bool(require_role(user, APPROVER_ROLES))}

    @router.get("/{product_code}/{policy_key}/history")
    def policy_history(product_code: str, policy_key: str, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES | APPROVER_ROLES)
        policies = policy_table()
        with database("los").connect() as connection:
            rows = connection.execute(select(policies).where(
                policies.c.product_code == product_code, policies.c.policy_key == policy_key
            ).order_by(policies.c.version.desc())).mappings().all()
        return {"items": [policy_dict(row) for row in rows]}

    @router.get("/effective/{product_code}")
    def get_effective_policies(product_code: str, as_of: date = Query(default_factory=date.today),
                               user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES | APPROVER_ROLES | {"SM", "BM", "PREOPS", "CREDIT", "PRESANCTION", "SANCTION", "POSTOPS", "DISBURSEMENT", "QC"})
        policies = policy_table()
        query = select(policies).where(
            policies.c.product_code.in_((product_code, "GLOBAL_DEFAULT")),
            policies.c.status == APPROVED,
            policies.c.effective_from <= as_of,
            (policies.c.effective_to.is_(None) | (policies.c.effective_to >= as_of)),
        ).order_by(case((policies.c.product_code == product_code, 0), else_=1),
                   policies.c.policy_key, policies.c.version.desc())
        with database("los").connect() as connection:
            rows = connection.execute(query).mappings().all()
        values = {}
        for row in rows:
            if row["policy_value"] is not None:
                values.setdefault(row["policy_key"], row["policy_value"])
        return {"product_code": product_code, "as_of": as_of, "policies": values}

    @router.post("", status_code=201)
    def create_policy_draft(data: PolicyDraftInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES)
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "Effective-to date must be on or after effective-from date")
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            version = connection.scalar(select(func.max(policies.c.version)).where(
                policies.c.product_code == data.product_code, policies.c.policy_key == data.policy_key
            )) or 0
            result = connection.execute(policies.insert().values(
                product_code=data.product_code, policy_key=data.policy_key, version=version + 1,
                policy_value=data.policy_value, description=data.description, status=DRAFT,
                effective_from=data.effective_from, effective_to=data.effective_to,
                change_reason=data.change_reason, created_by=user, created_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_policy(user, row["id"], "CREATE", policy_dict(row))
        return policy_dict(row)

    @router.post("/{policy_id}/draft", status_code=201)
    def start_policy_draft(policy_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES)
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            version = connection.scalar(select(func.max(policies.c.version)).where(
                policies.c.product_code == current["product_code"], policies.c.policy_key == current["policy_key"]
            )) or current["version"]
            result = connection.execute(policies.insert().values(
                product_code=current["product_code"], policy_key=current["policy_key"], version=version + 1,
                policy_value=current["policy_value"], description=current["description"], status=DRAFT,
                effective_from=current["effective_from"], effective_to=current["effective_to"],
                change_reason=f"Draft from version {current['version']}", created_by=user, created_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_policy(user, row["id"], "CREATE_DRAFT", policy_dict(row))
        return policy_dict(row)

    @router.put("/{policy_id}", status_code=201)
    def update_policy_draft(policy_id: int, data: PolicyUpdateInput, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES)
        if data.effective_to and data.effective_to < data.effective_from:
            raise HTTPException(422, "Effective-to date must be on or after effective-from date")
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            if current["status"] != DRAFT:
                raise HTTPException(409, "Only a pending policy draft can be edited")
            version = connection.scalar(select(func.max(policies.c.version)).where(
                policies.c.product_code == current["product_code"], policies.c.policy_key == current["policy_key"]
            ))
            connection.execute(policies.update().where(policies.c.id == policy_id).values(status=SUPERSEDED))
            result = connection.execute(policies.insert().values(
                product_code=current["product_code"], policy_key=current["policy_key"], version=version + 1,
                policy_value=data.policy_value, description=data.description, status=DRAFT,
                effective_from=data.effective_from, effective_to=data.effective_to,
                change_reason=data.change_reason, created_by=user, created_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == result.inserted_primary_key[0])).mappings().one()
        audit_policy(user, row["id"], "UPDATE_DRAFT", policy_dict(row))
        return policy_dict(row)

    @router.post("/{policy_id}/approve")
    def approve_policy(policy_id: int, data: PolicyDecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, APPROVER_ROLES)
        policies = policy_table()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            if current["status"] != DRAFT:
                raise HTTPException(409, "Only a pending policy draft can be approved")
            if current["created_by"] is not None and current["created_by"] == user:
                raise HTTPException(409, "Maker and approver must be different employees")
            effective_from = data.effective_from or current["effective_from"]
            effective_to = data.effective_to if data.effective_to is not None else current["effective_to"]
            if effective_to and effective_to < effective_from:
                raise HTTPException(422, "Effective-to date must be on or after effective-from date")
            approved = connection.execute(select(policies).where(
                policies.c.product_code == current["product_code"],
                policies.c.policy_key == current["policy_key"], policies.c.status == APPROVED,
            )).mappings().all()
            for active in approved:
                active_end = active["effective_to"] or date.max
                proposed_end = effective_to or date.max
                if effective_from <= active_end and active["effective_from"] <= proposed_end:
                    raise HTTPException(409, "Effective dates overlap an already approved policy version")
            connection.execute(policies.update().where(policies.c.id == policy_id).values(
                status=APPROVED, effective_from=effective_from, effective_to=effective_to,
                approved_by=user, approved_at=now,
            ))
            row = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one()
        audit_policy(user, policy_id, "APPROVE", policy_dict(row))
        return policy_dict(row)

    @router.post("/{policy_id}/reject")
    def reject_policy(policy_id: int, data: PolicyDecisionInput, user: int = Depends(actor_dependency)):
        require_role(user, APPROVER_ROLES)
        policies = policy_table()
        with database("los").begin() as connection:
            current = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one_or_none()
            if current is None:
                raise HTTPException(404, "Policy version not found")
            if current["status"] != DRAFT:
                raise HTTPException(409, "Only a pending policy draft can be rejected")
            if current["created_by"] is not None and current["created_by"] == user:
                raise HTTPException(409, "Maker and approver must be different employees")
            connection.execute(policies.update().where(policies.c.id == policy_id).values(
                status=REJECTED, approved_by=user, approved_at=datetime.now(timezone.utc).replace(tzinfo=None),
                change_reason=(current["change_reason"] or "") + (" | Rejection: " + data.remarks if data.remarks else ""),
            ))
            row = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one()
        audit_policy(user, policy_id, "REJECT", policy_dict(row))
        return policy_dict(row)

    @router.delete("/{policy_id}")
    def deactivate_policy_version(policy_id: int, user: int = Depends(actor_dependency)):
        require_role(user, MAKER_ROLES)
        policies = policy_table()
        with database("los").begin() as connection:
            result = connection.execute(policies.update().where(
                policies.c.id == policy_id, policies.c.status != "INACTIVE"
            ).values(status="INACTIVE"))
            if result.rowcount != 1:
                raise HTTPException(404, "Policy version not found or already inactive")
            row = connection.execute(select(policies).where(policies.c.id == policy_id)).mappings().one()
        audit_policy(user, policy_id, "DELETE", policy_dict(row))
        return policy_dict(row)

    return router
