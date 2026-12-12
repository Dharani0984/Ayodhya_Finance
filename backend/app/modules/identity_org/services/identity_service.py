"""Authentication and authorization operations exposed by identity_org.public."""
from datetime import datetime
from zoneinfo import ZoneInfo

import hmac
import jwt
from fastapi import Cookie, HTTPException
from sqlalchemy import select

from app.shared.db import database, table
from app.shared.security import password_hash, session_secret
from app.modules.identity_org.repositories.identity_repository import deactivate_user


def identify(user_id: int, branch_id: int | None = None):
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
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


def role_codes(user_id: int, branch_id: int | None = None) -> set[str]:
    return {row["code"] for row in identify(user_id, branch_id)}


def permission_codes(user_id: int) -> list[str]:
    """Return the union of active, granted RBAC permissions for this employee."""
    access = identify(user_id)
    if any(row["code"] == "SUPER_ADMIN" for row in access):
        return ["*"]
    role_ids = sorted({row["role_id"] for row in access})
    if not role_ids:
        return []
    permissions = table("identity", "role_permission")
    with database("identity").connect() as connection:
        return sorted(set(connection.execute(select(permissions.c.permission_code).where(
            permissions.c.role_id.in_(role_ids), permissions.c.is_allowed.is_(True)
        )).scalars().all()))


def has_role(user_id: int, allowed: set[str], branch_id: int | None = None) -> bool:
    return bool(role_codes(user_id, branch_id).intersection(allowed))


def authenticate(identifier: str, password: str):
    users = table("identity", "users")
    key = identifier.strip()
    with database("identity").connect() as connection:
        user = connection.execute(select(users).where(
            (users.c.employee_code == key.upper()) | (users.c.email == key.lower()) | (users.c.mobile == key)
        )).mappings().one_or_none()
    if user and user.get("exit_date") and user["exit_date"] <= datetime.now(ZoneInfo("Asia/Kolkata")).date():
        deactivate_user(user["id"])
        raise HTTPException(401, "Employee exit date has passed; login is deactivated")
    stored = user["password_hash"] if user else password_hash("invalid", "00" * 16)
    valid = hmac.compare_digest(stored, password_hash(password, stored.split(":")[0]))
    if not user or not valid or user["status"] != "active":
        raise HTTPException(401, "Invalid credentials")
    return user


def issue_session_token(user_id: int) -> str:
    from datetime import timedelta, timezone
    expires = datetime.now(timezone.utc) + timedelta(hours=2)
    return jwt.encode({"sub": str(user_id), "exp": expires}, session_secret(), algorithm="HS256")


def current_actor(ay_session: str | None = Cookie(default=None)) -> int:
    if not ay_session:
        raise HTTPException(401, "Sign in required")
    try:
        user_id = int(jwt.decode(ay_session, session_secret(), algorithms=["HS256"], options={
            "require": ["exp", "sub"]
        })["sub"])
        users = table("identity", "users")
        with database("identity").begin() as connection:
            user = connection.execute(select(users.c.status, users.c.exit_date).where(
                users.c.id == user_id
            )).mappings().one_or_none()
            if not user or user["status"] != "active":
                raise HTTPException(401, "Employee account is inactive")
            if user["exit_date"] and user["exit_date"] <= datetime.now(ZoneInfo("Asia/Kolkata")).date():
                connection.execute(users.update().where(users.c.id == user_id).values(status="inactive"))
                raise HTTPException(401, "Employee exit date has passed; login is deactivated")
        return user_id
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(401, "Session invalid")


def branch_access(user_id: int, branch_id: int, allowed: set[str] | None = None):
    branches = table("identity", "branches")
    with database("identity").connect() as connection:
        branch = connection.execute(select(branches).where(branches.c.id == branch_id)).mappings().one_or_none()
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    if (branch is None or branch["status"] != "active" or branch["deleted_at"] is not None
        or (branch["effective_from"] and branch["effective_from"] > today)
        or (branch["effective_to"] and branch["effective_to"] < today)):
        raise HTTPException(403, "Branch is inactive or outside its effective dates")
    global_super_admin = next(
        (assignment for assignment in identify(user_id) if assignment["code"] == "SUPER_ADMIN"), None
    )
    if global_super_admin and (allowed is None or "SUPER_ADMIN" in allowed):
        return global_super_admin
    for assignment in identify(user_id, branch_id):
        if allowed is None or assignment["code"] in allowed:
            return assignment
    raise HTTPException(403, "Branch or action access denied")


def require_super_admin(user_id: int):
    if not has_role(user_id, {"SUPER_ADMIN"}):
        raise HTTPException(403, "Super Admin access required")


def require_master_role(user_id: int, allowed: set[str]):
    if not has_role(user_id, allowed):
        raise HTTPException(403, "Product master access denied")
