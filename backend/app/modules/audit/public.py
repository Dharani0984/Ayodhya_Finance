"""Stable audit interface for event ingestion, approval records and viewer API."""
from app.shared.events.bus import event_bus
from app.shared.events.contracts import AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION
from app.modules.audit.services.audit_service import consume_audit_event


def publish_event(event):
    event_bus.publish(AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION, event)


def subscribe_audit_consumer():
    event_bus.subscribe(AUDIT_EVENT_RECORDED, AUDIT_EVENT_RECORDED_VERSION, consume_audit_event)


def make_event(**values):
    from app.modules.audit.services.audit_service import make_event as build
    return build(**values)


def create_router(actor_dependency):
    from app.modules.audit.api.router import create_router as build_router
    return build_router(actor_dependency)


def create_pending_change(**values):
    from app.modules.audit.repositories.audit_repository import create_pending_change as create
    return create(**values)


def get_pending_change(change_id):
    from app.modules.audit.repositories.audit_repository import get_pending_change as get
    return get(change_id)


def decide_pending_change(change_id, checker_id, checker_role, approved, reason):
    from app.modules.audit.repositories.audit_repository import decide_pending_change as decide
    return decide(change_id, checker_id, checker_role, approved, reason)


def list_events(filters, page=None, page_size=None):
    from app.modules.audit.repositories.audit_repository import query_events
    return query_events(filters, page, page_size)


__all__ = ["create_pending_change", "create_router", "decide_pending_change", "get_pending_change",
           "list_events", "make_event", "publish_event", "subscribe_audit_consumer"]
