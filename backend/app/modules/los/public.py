"""Stable LOS interface for event consumers and other modules."""
from app.modules.los.services.branch_reference_service import handle_branch_changed_v1

def create_application_stage_router(actor_dependency):
    from app.modules.los.api.application_stage import create_application_stage_router as build
    return build(actor_dependency)


def create_credit_workflow_router(actor_dependency):
    from app.modules.los.api.credit_workflow import create_credit_workflow_router as build
    return build(actor_dependency)


def create_post_sanction_router(actor_dependency):
    from app.modules.los.api.post_sanction_workflow import create_post_sanction_router as build
    return build(actor_dependency)

__all__ = ["create_application_stage_router", "create_credit_workflow_router",
           "create_post_sanction_router", "handle_branch_changed_v1"]
