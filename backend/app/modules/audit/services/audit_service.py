"""Consumes versioned audit events and exposes approval queue operations."""
from datetime import datetime, timezone
from fastapi.encoders import jsonable_encoder

from app.modules.audit.repositories.audit_repository import record_event
from app.shared.events.contracts import AuditEventV1


def consume_audit_event(event: AuditEventV1):
    return record_event(event)


def make_event(**values):
    values.setdefault("occurred_at", datetime.now(timezone.utc).isoformat())
    for key in ("old_value", "new_value"):
        if values.get(key) is not None:
            values[key] = jsonable_encoder(values[key])
    return AuditEventV1(**values)
