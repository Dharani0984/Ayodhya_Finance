"""Apply approved role, permission and employee-access changes in Identity."""
from datetime import datetime, timezone

from sqlalchemy import select

from app.shared.db import database, table


def apply_identity_change(change, checker_id, reason):
    data = change["request_data"] or {}
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with database("identity").begin() as connection:
        if change["entity"] == "employee_access":
            users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
            role = connection.scalar(select(roles.c.code).where(roles.c.id == data["role_id"]))
            if role == "SUPER_ADMIN":
                raise ValueError("Super Admin access cannot be changed through branch assignments")
            if not connection.scalar(select(users.c.id).where(users.c.id == data["employee_id"])) or not role:
                raise ValueError("Employee or role is no longer available")
            values = {"user_id": data["employee_id"], "branch_id": data["branch_id"], "role_id": data["role_id"]}
            if data["grant"]:
                if not connection.execute(select(assignments).filter_by(**values)).first():
                    connection.execute(assignments.insert().values(**values))
            else:
                connection.execute(assignments.delete().filter_by(**values))
        elif change["entity"] == "role_permissions":
            roles, matrix = table("identity", "roles"), table("identity", "role_permission")
            role = connection.execute(select(roles).where(roles.c.id == data["role_id"])).mappings().one_or_none()
            if not role:
                raise ValueError("Role no longer exists")
            for code, allowed in data["permissions"].items():
                current = connection.execute(select(matrix).where(matrix.c.role_id == role["id"],
                    matrix.c.permission_code == code)).mappings().one_or_none()
                values = {"is_allowed": bool(allowed), "updated_by": checker_id, "updated_at": now}
                if current:
                    connection.execute(matrix.update().where(matrix.c.role_id == role["id"],
                        matrix.c.permission_code == code).values(**values))
                else:
                    connection.execute(matrix.insert().values(role_id=role["id"], permission_code=code, **values))
        elif change["entity"] == "role":
            roles = table("identity", "roles")
            operation = change["operation"]
            if operation == "CREATE":
                connection.execute(roles.insert().values(**data))
            elif operation == "UPDATE":
                result = connection.execute(roles.update().where(roles.c.id == data["id"]).values(**data["values"]))
                if not result.rowcount:
                    raise ValueError("Role no longer exists")
            elif operation == "DEACTIVATE":
                result = connection.execute(roles.update().where(roles.c.id == data["id"]).values(status="inactive"))
                if not result.rowcount:
                    raise ValueError("Role no longer exists")
        else:
            raise ValueError(f"Unsupported identity approval entity: {change['entity']}")
