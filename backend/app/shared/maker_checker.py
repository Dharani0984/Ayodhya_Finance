"""Reusable maker-checker persistence backed by the audit module's public interface."""
from typing import Callable

from app.modules.audit.public import (
    create_pending_change, decide_pending_change, get_pending_change, make_event, publish_event,
)
from datetime import datetime, timezone
from uuid import uuid4

_handlers: dict[str, Callable] = {}


def register_approval_handler(resource: str, handler: Callable):
    """Register the owning module's apply function for a pending resource key."""
    _handlers[resource] = handler


def request_change(*, module, entity, entity_id=None, operation, maker_id, maker_name="", maker_role="UNKNOWN",
                   branch_id=None, old_value=None, new_value=None, request_data=None, approval_url=None, reason=None):
    result = create_pending_change(module=module, entity=entity, entity_id=entity_id, operation=operation,
        maker_id=maker_id, maker_name=maker_name, maker_role=maker_role, branch_id=branch_id,
        old_value=old_value, new_value=new_value, request_data=request_data or {},
        approval_url=approval_url, reason=reason)
    publish_event(make_event(event_id=str(uuid4()), actor_id=maker_id, actor_name=maker_name or f"Employee {maker_id}",
        actor_role=maker_role, branch_id=branch_id, occurred_at=datetime.now(timezone.utc).isoformat(),
        module=module, entity=entity, entity_id=str(entity_id) if entity_id is not None else None,
        action="APPROVAL_REQUESTED", old_value=old_value, new_value=new_value, reason=reason,
        request_id=result["request_id"]))
    return result


def apply_pending_change(change_id, checker_id, approved, reason=None, checker_role="CHECKER"):
    change = get_pending_change(change_id)
    if not change:
        raise ValueError("Pending change not found")
    if change["status"] != "PENDING":
        raise ValueError("Pending change has already been decided")
    if change["maker_id"] == checker_id:
        raise PermissionError("Maker and checker must be different employees")
    handler = _handlers.get(change["module"])
    if approved:
        if handler is None:
            raise KeyError(change["module"])
        handler(change, checker_id, reason)
    result = decide_pending_change(change_id, checker_id, checker_role, approved, reason)
    if result is None:
        raise ValueError("Pending change not found")
    publish_event(make_event(event_id=str(uuid4()), actor_id=checker_id, actor_name=f"Employee {checker_id}",
        actor_role=checker_role, branch_id=change.get("branch_id"), occurred_at=datetime.now(timezone.utc).isoformat(),
        module=change["module"], entity=change["entity"], entity_id=change.get("entity_id"),
        action="APPROVAL_APPROVED" if approved else "APPROVAL_REJECTED", old_value=change.get("old_value"),
        new_value=change.get("new_value"), reason=reason, request_id=change["request_id"]))
    return result
