"""Authentication routes; public URLs remain compatible with the legacy app."""
from fastapi import APIRouter, Cookie, HTTPException, Request, Response

from app.modules.identity_org.schemas.auth import Login
from app.modules.identity_org.services.identity_service import authenticate, identify, issue_session_token, permission_codes
from app.modules.audit.public import make_event, publish_event
from datetime import datetime, timezone
import uuid
import os

router = APIRouter(tags=["Identity"])


@router.post("/api/login")
def login(data: Login, response: Response, request: Request):
    try:
        user = authenticate(data.identifier, data.password)
    except HTTPException:
        publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=None, actor_name="Unknown",
            actor_role="UNKNOWN", branch_id=None, occurred_at=datetime.now(timezone.utc).isoformat(),
            module="identity_org", entity="authentication", entity_id=None, action="LOGIN_FAILED",
            new_value={"identifier": data.identifier[:3] + "***" if data.identifier else ""},
            ip_address=request.client.host if request.client else None,
            request_id=request.headers.get("x-request-id")))
        raise
    response.set_cookie(
        "ay_session", issue_session_token(user["id"]), httponly=True, samesite="strict", max_age=7200,
        secure=os.environ.get("SESSION_COOKIE_SECURE") == "1",
    )
    access = identify(user["id"])
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=user["id"], actor_name=user.get("full_name") or user.get("employee_code") or f"Employee {user['id']}",
        actor_role=",".join(sorted({row["code"] for row in access})),
        branch_id=next(iter({row["branch_id"] for row in access}), None),
        occurred_at=datetime.now(timezone.utc).isoformat(), module="identity_org", entity="authentication",
        entity_id=str(user["id"]), action="LOGIN", ip_address=request.client.host if request.client else None,
        request_id=request.headers.get("x-request-id")))
    return {
        "employee_id": user["id"],
        "employee_code": user["employee_code"],
        "full_name": user.get("full_name") or user.get("employee_code") or f"Employee {user['id']}",
        "role_codes": sorted({row["code"] for row in access}),
        "permissions": permission_codes(user["id"]),
        "policy_admin": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER", "POLICY_APPROVER"} for row in access),
        "can_check_approvals": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER", "CREDIT", "QC", "ACCOUNTS"} for row in access),
        "can_edit_policy": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_MAKER"} for row in access),
        "can_approve_policy": any(row["code"] in {"SUPER_ADMIN", "ADMIN", "POLICY_APPROVER"} for row in access),
        "stage_roles": [[row["branch_id"], row["code"]] for row in access],
        "review_roles": [[row["branch_id"], row["code"]] for row in access if row["code"] in {"CREDIT", "PRESANCTION", "SANCTION"}],
        "branches": sorted({row["branch_id"] for row in access}),
        "access_admin": any(row["code"] in {"SUPER_ADMIN", "ADMIN"} for row in access),
        "entry_branches": sorted({row["branch_id"] for row in access if row["code"] in {"SM", "BM"}}),
        "preops_branches": sorted({row["branch_id"] for row in access if row["code"] == "PREOPS"}),
    }


@router.post("/api/logout")
def logout(response: Response, request: Request, ay_session: str | None = Cookie(default=None)):
    actor_id = None
    if ay_session:
        try:
            import jwt
            from app.shared.security import session_secret
            actor_id = int(jwt.decode(ay_session, session_secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]})["sub"])
        except Exception:
            actor_id = None
    publish_event(make_event(event_id=str(uuid.uuid4()), actor_id=actor_id,
        actor_name=f"Employee {actor_id}" if actor_id is not None else "Unknown", actor_role="UNKNOWN",
        occurred_at=datetime.now(timezone.utc).isoformat(), module="identity_org", entity="authentication",
        entity_id=str(actor_id) if actor_id is not None else None, action="LOGOUT",
        ip_address=request.client.host if request.client else None, request_id=request.headers.get("x-request-id")))
    response.delete_cookie("ay_session")
    return {"signed_out": True}
