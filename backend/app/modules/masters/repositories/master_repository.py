"""Database access for tables owned by the masters module."""
from sqlalchemy import and_, func, or_, select

from app.shared.db import database, table


def list_records(resource, search, page, page_size):
    target = table("masters", resource)
    predicates = [target.c.deleted_at.is_(None)]
    if search:
        search_columns = [column for column in ("name", "code", "pincode", "ifsc_prefix", "vendor_type", "reason_type", "lender_type", "text", "scope")
                          if column in target.c]
        if search_columns:
            predicates.append(or_(*(target.c[column].ilike(f"%{search}%") for column in search_columns)))
    where = and_(*predicates)
    with database("masters").connect() as connection:
        total = connection.scalar(select(func.count()).select_from(target).where(where)) or 0
        items = connection.execute(select(target).where(where).order_by(target.c.id.desc())
                                   .offset((page - 1) * page_size).limit(page_size)).mappings().all()
    return [dict(row) for row in items], total


def audit(connection, entity, entity_id, action, actor_id, payload, event_id, occurred_at):
    connection.execute(table("masters", "audit_events").insert().values(
        event_id=event_id, entity=entity, entity_id=entity_id, action=action,
        actor_id=actor_id, payload=payload, occurred_at=occurred_at,
    ))
