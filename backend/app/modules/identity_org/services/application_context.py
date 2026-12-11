"""Read-only application context helpers owned by identity_org."""
from datetime import date
from sqlalchemy import select

from app.shared.db import database, table


def accessible_branches(user_id: int):
    branches = table("identity", "branches")
    assignments = table("identity", "user_branch_roles")
    roles = table("identity", "roles")
    query = select(branches.c.id, branches.c.name, branches.c.branch_code).select_from(
        branches.join(assignments, assignments.c.branch_id == branches.c.id)
        .join(roles, roles.c.id == assignments.c.role_id)
    ).where(branches.c.status == "active", branches.c.deleted_at.is_(None),
            roles.c.status == "active")
    with database("identity").connect() as connection:
        rows = connection.execute(query.distinct().order_by(branches.c.name)).mappings().all()
        global_admin = connection.scalar(select(roles.c.id).select_from(
            assignments.join(roles, roles.c.id == assignments.c.role_id)
        ).where(assignments.c.user_id == user_id, roles.c.code == "SUPER_ADMIN", roles.c.status == "active"))
    if global_admin:
        with database("identity").connect() as connection:
            rows = connection.execute(select(branches.c.id, branches.c.name, branches.c.branch_code)
                .where(branches.c.status == "active", branches.c.deleted_at.is_(None))
                .order_by(branches.c.name)).mappings().all()
    else:
        assignments = table("identity", "user_branch_roles")
        with database("identity").connect() as connection:
            rows = connection.execute(select(branches.c.id, branches.c.name, branches.c.branch_code)
                .select_from(branches.join(assignments, assignments.c.branch_id == branches.c.id))
                .where(assignments.c.user_id == user_id, branches.c.status == "active",
                       branches.c.deleted_at.is_(None)).distinct().order_by(branches.c.name)).mappings().all()
    return [dict(row) for row in rows]


def branch_sourcing_employees(user_id: int, branch_id: int):
    from app.modules.identity_org.services.identity_service import branch_access
    branch_access(user_id, branch_id)
    users, roles, assignments = (table("identity", name) for name in ("users", "roles", "user_branch_roles"))
    query = select(users.c.id, users.c.employee_code, users.c.full_name, users.c.status, users.c.mobile, users.c.email,
                   roles.c.code.label("role_code"), roles.c.display_name.label("role_name"),
                   assignments.c.branch_id).select_from(
        assignments.join(users, users.c.id == assignments.c.user_id)
        .join(roles, roles.c.id == assignments.c.role_id)
    ).where(assignments.c.branch_id == branch_id, users.c.status == "active",
            roles.c.status == "active", roles.c.code.in_({"SM", "BM"}),
            (users.c.exit_date.is_(None) | (users.c.exit_date >= date.today())))
    with database("identity").connect() as connection:
        rows = connection.execute(query.order_by(roles.c.code, users.c.full_name)).mappings().all()
    return [dict(row) for row in rows]


def branch_snapshot(user_id: int, branch_id: int):
    branches = table("identity", "branches")
    from app.modules.identity_org.services.identity_service import branch_access
    branch_access(user_id, branch_id)
    with database("identity").connect() as connection:
        row = connection.execute(select(branches.c.id, branches.c.name, branches.c.branch_code)
            .where(branches.c.id == branch_id, branches.c.status == "active",
                   branches.c.deleted_at.is_(None))).mappings().one_or_none()
    return dict(row) if row else None


def employee_snapshot(user_id: int, branch_id: int, employee_id: int):
    rows = branch_sourcing_employees(user_id, branch_id)
    return next((row for row in rows if row["id"] == employee_id), None)
