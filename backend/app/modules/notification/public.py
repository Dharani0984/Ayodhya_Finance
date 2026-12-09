"""Supported notification template and event-consumer interface."""


def create_router(actor_dependency):
    from app.modules.notification.api.router import create_router as build_router
    return build_router(actor_dependency)


def consume_notification_requested(event):
    from app.modules.notification.services.template_service import consume_notification_requested as consume
    return consume(event)


__all__ = ["consume_notification_requested", "create_router"]
