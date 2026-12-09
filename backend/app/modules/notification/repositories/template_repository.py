"""Notification template persistence helpers."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import func, or_, select

from app.shared.db import database, table
from app.shared.events.bus import event_bus
from app.shared.events.contracts import (
    AuditEventV1, AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION,
    MasterAuditRecordedV1, NOTIFICATION_AUDIT_RECORDED, NOTIFICATION_AUDIT_RECORDED_VERSION,
)


def record_audit(connection, template_id, action, actor_id, payload):
    event_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    connection.execute(table("notification", "audit_events").insert().values(
        event_id=event_id, template_id=template_id, action=action, actor_id=actor_id,
        payload=payload, occurred_at=now,
    ))
    return MasterAuditRecordedV1(event_id=event_id, entity="notification_template", entity_id=template_id,
                                 action=action, actor_id=actor_id, occurred_at=now.isoformat(), new_value=payload)


def publish_audit(event):
    event_bus.publish(NOTIFICATION_AUDIT_RECORDED, NOTIFICATION_AUDIT_RECORDED_VERSION, event)
    event_bus.publish(AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION, AuditEventV1(
        event_id=event.event_id, actor_id=event.actor_id, actor_name=f"Employee {event.actor_id}",
        actor_role=event.actor_role, branch_id=event.branch_id,
        occurred_at=event.occurred_at, module="notification", entity=event.entity,
        entity_id=str(event.entity_id), action=event.action, old_value=event.old_value,
        new_value=event.new_value, request_id=event.request_id, reason=event.reason))


def list_templates(search, channel, event_name, page, page_size):
    target = table("notification", "templates")
    query = select(target).where(target.c.deleted_at.is_(None))
    if search:
        query = query.where(or_(target.c.template_code.ilike(f"%{search}%"), target.c.event_name.ilike(f"%{search}%")))
    if channel:
        query = query.where(target.c.channel == channel.upper())
    if event_name:
        query = query.where(target.c.event_name == event_name)
    with database("notification").connect() as connection:
        total = connection.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = connection.execute(query.order_by(target.c.template_code, target.c.version.desc())
                                  .offset((page - 1) * page_size).limit(page_size)).mappings().all()
    return {"items": [dict(row) for row in rows], "total": total, "page": page, "page_size": page_size}
