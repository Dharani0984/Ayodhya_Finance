"""Persistence operations used by identity services."""
from sqlalchemy import select

from app.shared.db import database, table


def find_login_user(identifier: str):
    users = table("identity", "users")
    key = identifier.strip()
    with database("identity").connect() as connection:
        return connection.execute(select(users).where(
            (users.c.employee_code == key.upper()) |
            (users.c.email == key.lower()) |
            (users.c.mobile == key)
        )).mappings().one_or_none()


def deactivate_user(user_id: int) -> None:
    users = table("identity", "users")
    with database("identity").begin() as connection:
        connection.execute(users.update().where(users.c.id == user_id).values(status="inactive"))
