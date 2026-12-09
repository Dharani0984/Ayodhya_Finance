"""Authentication routes; public URLs remain compatible with the legacy app."""
from fastapi import APIRouter, HTTPException, Response

from app.modules.identity_org.schemas.auth import Login
from app.modules.identity_org.services.identity_service import authenticate, identify, issue_session_token
import os

router = APIRouter(tags=["Identity"])


@router.post("/api/login")
def login(data: Login, response: Response):
    user = authenticate(data.identifier, data.password)
    response.set_cookie(
        "ay_session", issue_session_token(user["id"]), httponly=True, samesite="strict", max_age=7200,
        secure=os.environ.get("SESSION_COOKIE_SECURE") == "1",
    )
    access = identify(user["id"])
    return {
        "employee_code": user["employee_code"],
        "full_name": user["full_name"],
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


@router.post("/api/logout")
def logout(response: Response):
    response.delete_cookie("ay_session")
    return {"signed_out": True}
