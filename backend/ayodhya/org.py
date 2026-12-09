"""Branch and branch-scoped source employee administration."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select


def create_org_router(database, table, actor_dependency, identify, password_hash):
    router = APIRouter(prefix="/api/org", tags=["Organization"])

    def roles_for(user_id, branch_id=None):
        rows = identify(user_id, branch_id)
        return {row["code"] for row in rows}

    def require_admin(user_id):
        if "SUPER_ADMIN" not in roles_for(user_id):
            raise HTTPException(403, "Super Admin access required")

    @router.get("/branches")
    def branches(user: int = Depends(actor_dependency)):
        allowed = {row["branch_id"] for row in identify(user)}
        branches_table = table("identity", "branches")
        query = select(branches_table).where(branches_table.c.status == "active").order_by(branches_table.c.name)
        if "SUPER_ADMIN" not in roles_for(user):
            query = query.where(branches_table.c.id.in_(allowed))
        with database("identity").connect() as connection:
            return {"items": [dict(row) for row in connection.execute(query).mappings()]}

    @router.get("/branches/{branch_id}/source-users")
    def source_users(branch_id: int, user: int = Depends(actor_dependency)):
        if "SUPER_ADMIN" not in roles_for(user) and not roles_for(user, branch_id):
            raise HTTPException(403, "Branch access denied")
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        query = select(users.c.id, users.c.employee_code, users.c.full_name, users.c.email,
                       roles.c.code.label("role_code")).select_from(
            assignments.join(users, assignments.c.user_id == users.c.id).join(roles, assignments.c.role_id == roles.c.id)
        ).where(assignments.c.branch_id == branch_id, users.c.status == "active", roles.c.code.in_(("SM", "BM")))
        with database("identity").connect() as connection:
            rows = connection.execute(query.order_by(roles.c.code, users.c.full_name)).mappings().all()
        return {"branch_id": branch_id, "items": [dict(row) for row in rows]}

    class BranchInput(BaseModel):
        branch_code: str = Field(min_length=2, max_length=32, pattern="^[A-Z0-9_-]+$")
        name: str = Field(min_length=2, max_length=120)

    @router.post("/branches", status_code=201)
    def create_branch(data: BranchInput, user: int = Depends(actor_dependency)):
        require_admin(user)
        target = table("identity", "branches")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            with database("identity").begin() as connection:
                result = connection.execute(target.insert().values(branch_code=data.branch_code, name=data.name,
                    status="active", created_at=now, updated_at=now))
                row = connection.execute(select(target).where(target.c.id == result.inserted_primary_key[0])).mappings().one()
        except Exception as exc:
            if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                raise HTTPException(409, "Branch code already exists")
            raise
        return dict(row)

    class EmployeeInput(BaseModel):
        employee_code: str = Field(min_length=2, max_length=40, pattern="^[A-Za-z0-9_-]+$")
        full_name: str = Field(min_length=2, max_length=160)
        email: str | None = Field(default=None, max_length=254)
        mobile: str | None = Field(default=None, max_length=24)
        password: str = Field(min_length=12, max_length=128)
        branch_ids: list[int] = Field(min_length=1)
        role_code: str = Field(pattern="^(SM|BM)$")

    @router.post("/users", status_code=201)
    def create_source_user(data: EmployeeInput, user: int = Depends(actor_dependency)):
        require_admin(user)
        users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
        branches_table = table("identity", "branches")
        with database("identity").begin() as connection:
            available = set(connection.execute(select(branches_table.c.id).where(
                branches_table.c.id.in_(set(data.branch_ids)), branches_table.c.status == "active")).scalars())
            if available != set(data.branch_ids):
                raise HTTPException(422, "One or more branches are inactive or unknown")
            role = connection.execute(select(roles).where(roles.c.code == data.role_code)).mappings().one_or_none()
            if role is None:
                raise HTTPException(422, "Source role is not configured")
            try:
                result = connection.execute(users.insert().values(employee_code=data.employee_code.upper(),
                    full_name=data.full_name.strip(), email=data.email.lower() if data.email else None,
                    mobile=data.mobile, password_hash=password_hash(data.password), status="active"))
            except Exception as exc:
                if "unique" in str(exc).lower() or "duplicate" in str(exc).lower():
                    raise HTTPException(409, "Employee code, email or mobile already exists")
                raise
            user_id = result.inserted_primary_key[0]
            for branch_id in set(data.branch_ids):
                connection.execute(assignments.insert().values(user_id=user_id, branch_id=branch_id, role_id=role["id"]))
        return {"id": user_id, "employee_code": data.employee_code.upper(), "full_name": data.full_name.strip(),
                "role_code": data.role_code, "branch_ids": sorted(set(data.branch_ids))}

    return router
